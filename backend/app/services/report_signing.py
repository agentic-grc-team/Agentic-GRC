from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.schemas.gaps import GapList
from app.db.models import Assessment, SignedReport, User
from app.schemas.report import (
    ReportExport,
    ReportSignatureStamp,
    ReportView,
    SignedReportSummary,
)
from app.services.reports.i18n import REPORT_LANGUAGES
from app.services.reports.pdf import render_report_pdf
from app.services.report_certificate_signing import (
    ReportCertificate,
    load_report_certificate,
    sign_report_json,
    sign_report_pdf,
)


@dataclass(frozen=True)
class SigningKey:
    private_key: Ed25519PrivateKey
    public_key_bytes: bytes
    key_id: str


def load_signing_key(value: SecretStr | str | None) -> SigningKey | None:
    if value is None:
        return None
    encoded = value.get_secret_value() if isinstance(value, SecretStr) else value
    try:
        raw = base64.b64decode(encoded.strip(), validate=True)
        private_key = Ed25519PrivateKey.from_private_bytes(raw)
    except (ValueError, TypeError) as exc:
        raise ValueError(
            "REPORT_SIGNING_PRIVATE_KEY must be a base64-encoded raw Ed25519 key."
        ) from exc
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return SigningKey(
        private_key=private_key,
        public_key_bytes=public_bytes,
        key_id=hashlib.sha256(public_bytes).hexdigest()[:16],
    )


def certificate_signing_enabled(settings: Settings) -> bool:
    return (
        settings.report_certificate_signing_required
        or settings.report_certificate_path is not None
        or settings.report_certificate_password is not None
    )


def configured_certificate(settings: Settings) -> ReportCertificate | None:
    if not certificate_signing_enabled(settings):
        return None
    if settings.report_certificate_path is None or settings.report_certificate_password is None:
        raise ValueError("Report certificate signing is not fully configured.")
    return load_report_certificate(
        settings.report_certificate_path,
        settings.report_certificate_password.get_secret_value().encode("utf-8"),
    )


def canonical_snapshot(
    view: ReportView, gap_list: GapList | None = None, language: str = "en"
) -> tuple[dict, bytes, str]:
    snapshot = ReportExport(
        report=view, gap_list=gap_list.model_dump(mode="json") if gap_list else None
    ).model_dump(mode="json")
    # AGRC-275: a report signed in another language records it, and its digest differs from the
    # same content signed in English. English adds nothing, so reports signed before keep their digest.
    if language != "en":
        snapshot["language"] = language
    content_snapshot = json.loads(json.dumps(snapshot))
    content_snapshot["report"].pop("generated_at", None)
    if content_snapshot["gap_list"] is not None:
        content_snapshot["gap_list"].pop("generated_at", None)
    canonical = json.dumps(
        content_snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return snapshot, canonical, hashlib.sha256(canonical).hexdigest()


def pdf_sha256(pdf_bytes: bytes) -> str:
    return hashlib.sha256(pdf_bytes).hexdigest()


def sign_pdf_digest(pdf_bytes: bytes, key: SigningKey) -> tuple[str, bytes]:
    digest = pdf_sha256(pdf_bytes)
    return digest, key.private_key.sign(bytes.fromhex(digest))


def verify_pdf_signature(
    pdf_bytes: bytes, signature: bytes, public_key_bytes: bytes
) -> tuple[bool, str]:
    digest = pdf_sha256(pdf_bytes)
    try:
        Ed25519PublicKey.from_public_bytes(public_key_bytes).verify(
            signature, bytes.fromhex(digest)
        )
    except (InvalidSignature, ValueError):
        return False, digest
    return True, digest


def format_fingerprint(value: str) -> str:
    return " ".join(
        value[index : index + 4].upper() for index in range(0, len(value), 4)
    )


def signed_report_summary(report: SignedReport) -> SignedReportSummary:
    return SignedReportSummary(
        report_id=report.id,
        assessment_id=report.assessment_id,
        version_no=report.version_no,
        status=report.status,
        finalized_by=report.finalized_by_email,
        signed_at=report.signed_at,
        key_id=report.key_id,
        pdf_sha256=report.pdf_sha256,
        fingerprint=format_fingerprint(report.pdf_sha256),
        verification_url=report.verification_url,
        revoked_at=report.revoked_at,
        revocation_reason=report.revocation_reason,
        language=signed_language(report),
        certificate_sha256=report.certificate_sha256,
    )


def signed_language(report: SignedReport) -> str:
    """The language a report was signed in (AGRC-275); reports signed before it are English."""
    return (getattr(report, "report_snapshot", None) or {}).get("language", "en")


def _signed_reports(
    db: Session,
    organization_id: UUID,
    assessment_id: UUID,
    *,
    active_only: bool,
    language: str | None,
) -> SignedReport | None:
    statement = select(SignedReport).where(
        SignedReport.organization_id == organization_id,
        SignedReport.assessment_id == assessment_id,
    )
    if active_only:
        statement = statement.where(SignedReport.status == "active")
    statement = statement.order_by(SignedReport.version_no.desc())
    if language is None:
        return db.scalar(statement.limit(1))
    # The language lives in the snapshot (absent means English), and an assessment has only a
    # few signed versions, so they are filtered here rather than in SQL.
    for report in db.scalars(statement):
        if signed_language(report) == language:
            return report
    return None


def latest_signed_report(
    db: Session, organization_id: UUID, assessment_id: UUID, language: str | None = None
) -> SignedReport | None:
    """The newest signed version, active or revoked; with `language`, the newest in it."""
    return _signed_reports(
        db, organization_id, assessment_id, active_only=False, language=language
    )


def latest_active_signed_report(
    db: Session, organization_id: UUID, assessment_id: UUID, language: str | None = None
) -> SignedReport | None:
    """The newest active signed version; with `language`, the newest active one in it.

    Signing in one language does not revoke the other (AGRC-275), so a Spanish and an English
    signed PDF can both stay active and downloadable.
    """
    return _signed_reports(
        db, organization_id, assessment_id, active_only=True, language=language
    )


def active_signed_languages(
    db: Session, organization_id: UUID, assessment_id: UUID
) -> list[str]:
    """The languages that have an active signed PDF, in REPORT_LANGUAGES order."""
    found = {
        signed_language(report)
        for report in db.scalars(
            select(SignedReport).where(
                SignedReport.organization_id == organization_id,
                SignedReport.assessment_id == assessment_id,
                SignedReport.status == "active",
            )
        )
    }
    return [language for language in REPORT_LANGUAGES if language in found]


def finalize_signed_report(
    db: Session,
    view: ReportView,
    user: User,
    settings: Settings,
    gap_list: GapList | None = None,
    language: str = "en",
    approval_name: str | None = None,
) -> SignedReport:
    certificate = configured_certificate(settings)
    if certificate is not None and not approval_name:
        raise ValueError("The approving consultant's name is required.")
    key = load_signing_key(settings.report_signing_private_key)
    if key is None:
        raise ValueError("Report signing is not configured.")
    assessment = db.scalar(
        select(Assessment)
        .where(
            Assessment.id == view.assessment.id,
            Assessment.organization_id == view.organization.id,
        )
        .with_for_update()
    )
    if assessment is None:
        raise LookupError("Assessment not found.")
    if assessment.status != "completed":
        raise ValueError("Only completed assessments can be finalized and signed.")

    version_no = (
        db.scalar(
            select(func.max(SignedReport.version_no)).where(
                SignedReport.assessment_id == assessment.id
            )
        )
        or 0
    ) + 1
    report_id = uuid4()
    signed_at = datetime.now(timezone.utc)
    verification_url = f"{settings.app_base_url.rstrip('/')}/verify-report/{report_id}"
    stamp = ReportSignatureStamp(
        report_id=report_id,
        version_no=version_no,
        finalized_by=user.email,
        signed_at=signed_at,
        key_id=key.key_id,
        verification_url=verification_url,
        approval_name=approval_name if certificate is not None else None,
    )
    snapshot, _, snapshot_digest = canonical_snapshot(view, gap_list, language)
    # Compared with the newest version in the language being signed: the digests of two languages
    # never match, so the newest version in the other language would let the same content be
    # signed again (review of #160).
    previous = latest_signed_report(db, view.organization.id, view.assessment.id, language)
    if (
        previous is not None
        and previous.status == "active"
        and previous.snapshot_sha256 == snapshot_digest
        and (certificate is None or previous.certificate_sha256 is not None)
    ):
        raise ValueError(
            "The report content already matches the latest signed version."
        )
    pdf_bytes = render_report_pdf(view, signature_stamp=stamp, gap_list=gap_list, language=language)
    signed_json = None
    json_signature = None
    if certificate is not None:
        # Approval metadata is signed, but is excluded from the content-change digest.
        snapshot["approval"] = {
            "consultant_name": approval_name,
            "consultant_email": user.email,
            "approved_at": signed_at.isoformat(),
            "report_id": str(report_id),
            "version_no": version_no,
            "signer": "Aligo",
            "certificate_sha256": certificate.fingerprint,
        }
        signed_json = json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")
        pdf_bytes = sign_report_pdf(pdf_bytes, certificate)
        json_signature = sign_report_json(signed_json, certificate)
    pdf_digest, signature = sign_pdf_digest(pdf_bytes, key)
    record = SignedReport(
        id=report_id,
        organization_id=view.organization.id,
        assessment_id=view.assessment.id,
        version_no=version_no,
        status="active",
        finalized_by_user_id=user.id,
        finalized_by_email=user.email,
        report_snapshot=snapshot,
        snapshot_sha256=snapshot_digest,
        pdf_bytes=pdf_bytes,
        signed_json_bytes=signed_json,
        json_cms_signature=json_signature,
        certificate_sha256=certificate.fingerprint if certificate is not None else None,
        pdf_sha256=pdf_digest,
        signature=signature,
        public_key=key.public_key_bytes,
        key_id=key.key_id,
        verification_url=verification_url,
        signed_at=signed_at,
    )
    db.add(record)
    db.flush()
    return record
