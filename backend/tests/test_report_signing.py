import base64
from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import UUID

import pdfplumber
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import SecretStr

from app.schemas.report import (
    AssessmentInfo,
    ControlInScope,
    OrganizationInfo,
    ReportInput,
    ReportSignatureStamp,
    ResultReview,
    ResultVersion,
)
from app.services.report_signing import (
    canonical_snapshot,
    format_fingerprint,
    load_signing_key,
    sign_pdf_digest,
    verify_pdf_signature,
)
from app.services.reports.builder import build_report_view
from app.services.reports.pdf import render_report_pdf


FIXED_DT = datetime(2026, 11, 27, 20, 0, tzinfo=timezone.utc)
ORG_ID = UUID("11111111-1111-4111-8111-111111111111")
ASSESSMENT_ID = UUID("22222222-2222-4222-8222-222222222222")
REPORT_ID = UUID("33333333-3333-4333-8333-333333333333")


def _encoded_private_key() -> str:
    raw = Ed25519PrivateKey.generate().private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return base64.b64encode(raw).decode("ascii")


def _report_view(generated_at: datetime = FIXED_DT):
    report_input = ReportInput(
        organization=OrganizationInfo(
            id=ORG_ID,
            name="Acme Corp",
            sector="Financial services",
            size="51-250 employees",
        ),
        assessment=AssessmentInfo(
            id=ASSESSMENT_ID,
            title="Identity assessment",
            kb_version="kb-1.0",
            status="completed",
            started_at=FIXED_DT - timedelta(days=2),
            completed_at=FIXED_DT - timedelta(hours=1),
        ),
        controls=[
            ControlInScope(
                code="PR.AA-01",
                title="Identities and credentials",
                versions=[
                    ResultVersion(
                        version_no=1,
                        author_actor="agent",
                        control_status="implemented",
                        explanation="Central identity management is in place.",
                        created_at=FIXED_DT - timedelta(hours=2),
                        review=ResultReview(
                            outcome="accepted",
                            reviewer_name="Consultant Alice",
                            reviewed_at=FIXED_DT - timedelta(hours=1),
                        ),
                    )
                ],
            )
        ],
    )
    return build_report_view(report_input, generated_at)


def _pdf_text(pdf_bytes: bytes) -> str:
    with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
        return " ".join((page.extract_text() or "") for page in pdf.pages)


def test_ed25519_signature_accepts_exact_pdf_and_rejects_modified_bytes():
    key = load_signing_key(SecretStr(_encoded_private_key()))
    assert key is not None
    pdf_bytes = b"%PDF-1.4 exact signed content"

    digest, signature = sign_pdf_digest(pdf_bytes, key)

    assert len(digest) == 64
    assert verify_pdf_signature(pdf_bytes, signature, key.public_key_bytes) == (
        True,
        digest,
    )
    modified_valid, modified_digest = verify_pdf_signature(
        pdf_bytes + b" changed", signature, key.public_key_bytes
    )
    assert modified_valid is False
    assert modified_digest != digest


def test_signing_key_rejects_invalid_configuration():
    with pytest.raises(ValueError, match="base64-encoded raw Ed25519 key"):
        load_signing_key("not-a-valid-key")


def test_content_snapshot_is_stable_when_only_generation_time_changes():
    _, first_canonical, first_digest = canonical_snapshot(_report_view(FIXED_DT))
    _, second_canonical, second_digest = canonical_snapshot(
        _report_view(FIXED_DT + timedelta(minutes=5))
    )

    assert first_canonical == second_canonical
    assert first_digest == second_digest


def test_signed_pdf_contains_visible_verification_block_and_qr():
    stamp = ReportSignatureStamp(
        report_id=REPORT_ID,
        version_no=1,
        finalized_by="consultant@example.com",
        signed_at=FIXED_DT,
        key_id="0123456789abcdef",
        verification_url=f"http://127.0.0.1:4178/verify-report/{REPORT_ID}",
    )

    pdf_bytes = render_report_pdf(_report_view(), signature_stamp=stamp)
    text = " ".join(_pdf_text(pdf_bytes).split())

    assert pdf_bytes.startswith(b"%PDF")
    assert "Digitally signed by Agentic GRC" in text
    assert "Finalized by: consultant@example.com" in text
    assert f"Verification ID: {REPORT_ID}" in text
    assert "Any modification made after signing invalidates this signature." in text
    assert "Verify this report" in text

    with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
        links = [link for page in pdf.pages for link in page.hyperlinks]
    assert any(link["uri"] == stamp.verification_url for link in links)

    key = load_signing_key(SecretStr(_encoded_private_key()))
    assert key is not None
    digest, signature = sign_pdf_digest(pdf_bytes, key)
    assert verify_pdf_signature(pdf_bytes, signature, key.public_key_bytes) == (
        True,
        digest,
    )


def test_fingerprint_is_grouped_for_human_comparison():
    assert format_fingerprint("0123456789abcdef") == "0123 4567 89AB CDEF"
