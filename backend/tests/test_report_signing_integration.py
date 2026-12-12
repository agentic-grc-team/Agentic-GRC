"""AGRC-223/224/225: real signing, PostgreSQL persistence and HTTP verification."""

from datetime import datetime, timezone
from io import BytesIO
from uuid import UUID, uuid4

import pytest
import pdfplumber
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError

from app.api.v1.dependencies import get_db_session
from app.core.config import get_settings
from app.db.models import (
    AssessmentControl,
    Organization,
    OrganizationMembership,
    SignedReport,
)
from app.main import app
from app.security.auth import get_current_user
from app.services.report_signing import load_signing_key, verify_pdf_signature
from app.services.reports.source import DbReportSource, get_report_source
from tests.test_report_db_source import db as db
from tests.test_report_db_source import (
    make_assessment,
    make_control,
    make_organization,
    make_result,
    make_user,
)
from tests.test_report_signing import _encoded_private_key
from tests.test_report_certificate_signing import bundle as bundle


@pytest.fixture
def signing_context(db):
    org = make_organization(db)
    user = make_user(db)
    representative = make_user(db)
    outsider = make_user(db)
    assessment = make_assessment(db, org, status="in_progress")
    assessment.completed_at = datetime.now(timezone.utc)
    assessment.status = "completed"
    db.commit()
    make_control(db, org, assessment)
    db.add_all(
        [
            OrganizationMembership(
                organization_id=org.id, user_id=user.id, role="consultant"
            ),
            OrganizationMembership(
                organization_id=org.id, user_id=representative.id, role="representative"
            ),
        ]
    )
    db.commit()
    secret = _encoded_private_key()
    settings = get_settings().model_copy(
        update={"report_signing_private_key": SecretStr(secret)}
    )
    actor = [user]
    saved = dict(app.dependency_overrides)
    app.dependency_overrides.update(
        {
            get_db_session: lambda: db,
            get_current_user: lambda: actor[0],
            get_settings: lambda: settings,
            get_report_source: lambda: DbReportSource(),
        }
    )
    base = f"/api/v1/organizations/{org.id}/assessments/{assessment.id}/report"
    try:
        yield (
            TestClient(app),
            base,
            assessment,
            actor,
            representative,
            outsider,
            settings,
            secret,
        )
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved)


def _verify(client, report_id, pdf):
    return client.post(
        f"/api/v1/reports/verify/{report_id}",
        files={"file": ("report.pdf", pdf, "application/pdf")},
    )


def _finalize(client, base):
    response = client.post(base + "/finalize")
    assert response.status_code == 201, response.text
    return response.json()


def test_signing_round_trip_and_regeneration(db, signing_context):
    client, base, assessment, _, _, _, _, secret = signing_context
    state = client.get(base + "/signature")
    assert state.status_code == 200
    assert state.json()["latest"] is None
    assert state.json()["can_finalize"] is True
    assert client.get(base + ".pdf").content.startswith(b"%PDF")
    first = _finalize(client, base)
    record = db.get(SignedReport, UUID(first["report_id"]))
    assert record is not None
    pdf = client.get(base + ".pdf").content
    assert pdf == record.pdf_bytes
    assert first["version_no"] == 1
    signed_state = client.get(base + "/signature").json()
    assert signed_state["is_outdated"] is False
    assert signed_state["active"]["report_id"] == first["report_id"]
    assert client.post(base + "/finalize").status_code == 409
    valid = _verify(client, first["report_id"], pdf)
    assert valid.status_code == 200
    assert valid.json()["result"] == "valid"
    assert (
        _verify(client, first["report_id"], pdf + b"changed").json()["result"]
        == "modified"
    )
    metadata = client.get(f"/api/v1/reports/verify/{first['report_id']}")
    assert metadata.status_code == 200
    assert metadata.json()["result"] is None
    for response in (state, valid, metadata):
        assert secret not in response.text
        assert (
            not {
                "signature",
                "public_key",
                "pdf_bytes",
                "report_snapshot",
                "finalized_by_email",
            }
            & response.json().keys()
        )
    settings = signing_context[6]
    settings.report_signing_private_key = SecretStr(_encoded_private_key())
    assessment.title = "Updated assessment report"
    db.commit()
    state = client.get(base + "/signature").json()
    assert state["is_outdated"] is True
    assert client.get(base + ".pdf").content == pdf
    second = _finalize(client, base)
    assert second["version_no"] == 2
    assert client.get(base + "/signature").json()["is_outdated"] is False
    assert second["key_id"] != first["key_id"]
    assert second["report_id"] != first["report_id"]
    new_pdf = client.get(base + ".pdf").content
    assert new_pdf != pdf
    assert _verify(client, second["report_id"], new_pdf).json()["result"] == "valid"
    assert _verify(client, first["report_id"], pdf).json()["result"] == "valid"
    assert _verify(client, second["report_id"], pdf).json()["result"] == "modified"
    assert db.get(SignedReport, UUID(first["report_id"])).pdf_bytes == pdf


def test_signed_pdf_contains_reviewed_gaps_and_provisional_notice(db, signing_context):
    client, base, assessment, actor, *_ = signing_context
    control = db.scalar(
        select(AssessmentControl).where(
            AssessmentControl.assessment_id == assessment.id
        )
    )
    make_result(
        db,
        db.get(Organization, assessment.organization_id),
        control,
        author_actor="aligo_consultant",
        author_user_id=actor[0].id,
        control_status="not_implemented",
    )
    signed = _finalize(client, base)
    pdf_bytes = db.get(SignedReport, UUID(signed["report_id"])).pdf_bytes
    with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
        content = " ".join(page.extract_text() or "" for page in pdf.pages)
    assert "Gaps, risks and remediation" in content
    assert "PR.AA-03" in content
    assert (
        "Priorities, risk classifications and remediation templates are provisional"
        in content
    )


def test_signed_pdf_explains_when_no_reviewed_gaps_exist(signing_context):
    client, base, *_ = signing_context
    signed = _finalize(client, base)
    with pdfplumber.open(BytesIO(client.get(base + ".pdf").content)) as pdf:
        content = " ".join(page.extract_text() or "" for page in pdf.pages)
    assert signed["version_no"] == 1
    assert "No reviewed gaps are available." in content


def test_signing_access_and_revocation(db, signing_context):
    client, base, _, actor, representative, outsider, _, _ = signing_context
    consultant = actor[0]
    signed = _finalize(client, base)
    report_id = signed["report_id"]
    pdf = client.get(base + ".pdf").content
    revoke = base + f"/signature/{report_id}/revoke"
    actor[0] = representative
    state = client.get(base + "/signature").json()
    assert state["can_finalize"] is False
    assert state["is_outdated"] is False
    assert state["active"]["report_id"] == report_id
    assert client.get(base + ".pdf").content == pdf
    assert client.post(base + "/finalize").status_code == 403
    assert client.post(revoke, json={"reason": "Test revocation"}).status_code == 403
    actor[0] = outsider
    assert client.get(base + "/signature").status_code == 404
    assert client.get(base + ".pdf").status_code == 404
    assert client.post(base + "/finalize").status_code == 404
    assert client.post(revoke, json={"reason": "Test revocation"}).status_code == 404
    actor[0] = consultant
    assert client.post(revoke, json={"reason": "Test revocation"}).status_code == 200
    public = _verify(client, report_id, pdf)
    assert public.json()["result"] == "revoked"
    assert "Test revocation" not in public.text
    assert (
        "Test revocation" not in client.get(f"/api/v1/reports/verify/{report_id}").text
    )
    assert client.post(revoke, json={"reason": "Again"}).status_code == 409
    state = client.get(base + "/signature").json()
    assert state["latest"]["status"] == "revoked"
    assert state["active"] is None
    assert state["is_outdated"] is False
    unsigned = client.get(base + ".pdf")
    assert unsigned.status_code == 200
    assert unsigned.content.startswith(b"%PDF")
    assert unsigned.content != pdf
    replacement = _finalize(client, base)
    assert replacement["version_no"] == 2
    assert replacement["status"] == "active"
    assert client.get(f"/api/v1/reports/verify/{uuid4()}").status_code == 404
    assert (
        len(
            db.scalars(
                select(SignedReport).where(SignedReport.id == UUID(report_id))
            ).all()
        )
        == 1
    )


def test_missing_key_and_incomplete_assessment(db, signing_context):
    client, base, assessment, _, _, _, settings, _ = signing_context
    original = settings.report_signing_private_key
    settings.report_signing_private_key = None
    assert client.get(base + "/signature").json()["signing_available"] is False
    assert client.post(base + "/finalize").status_code == 409
    settings.report_signing_private_key = SecretStr("invalid-key")
    state = client.get(base + "/signature")
    assert state.status_code == 200
    assert state.json()["signing_available"] is False
    assert state.json()["can_finalize"] is False
    assert client.post(base + "/finalize").status_code == 409
    settings.report_signing_private_key = original
    assessment.status = "in_progress"
    assessment.completed_at = None
    db.commit()
    assert client.post(base + "/finalize").status_code == 409
    assert (
        db.scalar(
            select(SignedReport).where(SignedReport.assessment_id == assessment.id)
        )
        is None
    )


def test_wrong_verification_key_and_invalid_signature():
    from app.services.report_signing import sign_pdf_digest

    key = load_signing_key(_encoded_private_key())
    other = load_signing_key(_encoded_private_key())
    pdf = b"%PDF test artifact"
    digest, signature = sign_pdf_digest(pdf, key)
    assert verify_pdf_signature(pdf, signature, other.public_key_bytes) == (
        False,
        digest,
    )
    assert verify_pdf_signature(pdf, b"invalid", key.public_key_bytes) == (
        False,
        digest,
    )
    assert verify_pdf_signature(pdf, signature, b"invalid") == (False, digest)


def test_public_upload_limit(signing_context, monkeypatch):
    from app.api.v1.endpoints import report_verification

    client, base, *_ = signing_context
    signed = _finalize(client, base)
    monkeypatch.setattr(report_verification, "MAX_REPORT_BYTES", 16)
    assert _verify(client, signed["report_id"], b"x" * 17).status_code == 413


def test_signed_artifact_cannot_be_updated(db, signing_context):
    client, base, *_ = signing_context
    signed = _finalize(client, base)
    report_id = UUID(signed["report_id"])
    with pytest.raises(DBAPIError, match="Signed report content is immutable"):
        with db.begin_nested():
            db.execute(
                update(SignedReport)
                .where(SignedReport.id == report_id)
                .values(pdf_bytes=b"changed")
            )
    assert (
        _verify(client, signed["report_id"], client.get(base + ".pdf").content).json()[
            "result"
        ]
        == "valid"
    )


def test_administrator_can_finalize_and_revoke(db, signing_context):
    client, base, assessment, actor, _, _, _, _ = signing_context
    administrator = make_user(db)
    db.add(
        OrganizationMembership(
            organization_id=assessment.organization_id,
            user_id=administrator.id,
            role="administrator",
        )
    )
    db.commit()
    actor[0] = administrator
    assert client.get(base + "/signature").json()["can_finalize"] is True
    signed = _finalize(client, base)
    revoke = base + f"/signature/{signed['report_id']}/revoke"
    assert (
        client.post(revoke, json={"reason": "Administrator revocation"}).status_code
        == 200
    )


def test_revoked_latest_version_falls_back_to_active_version(db, signing_context):
    client, base, assessment, *_ = signing_context
    first = _finalize(client, base)
    first_pdf = client.get(base + ".pdf").content
    assessment.title = "Updated report"
    db.commit()
    second = _finalize(client, base)
    revoke = base + f"/signature/{second['report_id']}/revoke"
    assert (
        client.post(revoke, json={"reason": "Revoke latest version"}).status_code == 200
    )
    state = client.get(base + "/signature").json()
    assert state["latest"]["report_id"] == second["report_id"]
    assert state["active"]["report_id"] == first["report_id"]
    assert state["is_outdated"] is True
    assert client.get(base + ".pdf").content == first_pdf


def test_signed_reports_has_row_level_security(db):
    from sqlalchemy import text

    enabled = db.scalar(
        text(
            "SELECT relrowsecurity FROM pg_class "
            "WHERE oid = 'public.signed_reports'::regclass"
        )
    )
    assert enabled is True


def test_a_report_signed_in_spanish_records_its_language(db, signing_context):
    # AGRC-275: the language is part of the signed content; signing and verification are unchanged.
    client, base, *_ = signing_context
    response = client.post(base + "/finalize?language=es")
    assert response.status_code == 201, response.text
    signed = response.json()
    assert signed["language"] == "es"

    record = db.get(SignedReport, UUID(signed["report_id"]))
    assert record.report_snapshot["language"] == "es"
    with pdfplumber.open(BytesIO(record.pdf_bytes)) as pdf:
        content = " ".join(page.extract_text() or "" for page in pdf.pages)
    assert "Informe de evaluación NIST CSF 2.0" in content
    assert "Firmado digitalmente por Agentic GRC" in content

    spanish_state = client.get(base + "/signature?language=es").json()
    assert spanish_state["language"] == "es"
    assert spanish_state["active"]["report_id"] == signed["report_id"]
    assert spanish_state["is_outdated"] is False
    # The English PDF has no signature yet, so its state shows none (review of #160).
    english_state = client.get(base + "/signature").json()
    assert english_state["language"] == "en"
    assert english_state["latest"] is None
    assert english_state["active"] is None
    assert english_state["signed_languages"] == ["es"]
    assert client.get(base + ".pdf?language=es").content == record.pdf_bytes
    english_draft = client.get(base + ".pdf").content
    assert english_draft != record.pdf_bytes

    valid = _verify(client, signed["report_id"], record.pdf_bytes)
    assert valid.json()["result"] == "valid"
    assert valid.json()["language"] == "es"
    assert _verify(client, signed["report_id"], record.pdf_bytes + b"x").json()["result"] == "modified"

    # The same content in English is a different signed document, so it can be signed too.
    english = _finalize(client, base)
    assert english["version_no"] == 2
    assert english["language"] == "en"


def test_a_signed_pdf_stays_available_in_each_language(db, signing_context):
    # Review of #160: signing in English after Spanish must not hide the signed Spanish PDF.
    client, base, *_ = signing_context
    spanish = client.post(base + "/finalize?language=es").json()
    english = _finalize(client, base)
    spanish_pdf = db.get(SignedReport, UUID(spanish["report_id"])).pdf_bytes
    english_pdf = db.get(SignedReport, UUID(english["report_id"])).pdf_bytes

    assert client.get(base + ".pdf?language=es").content == spanish_pdf
    assert client.get(base + ".pdf").content == english_pdf

    english_state = client.get(base + "/signature").json()
    assert english_state["active"]["report_id"] == english["report_id"]
    assert english_state["signed_languages"] == ["en", "es"]
    # Review of #160: the same content cannot be signed again in either language, even though the
    # newest version overall is in the other language.
    assert client.post(base + "/finalize?language=es").status_code == 409
    assert client.post(base + "/finalize").status_code == 409
    spanish_state = client.get(base + "/signature?language=es").json()
    assert spanish_state["active"]["report_id"] == spanish["report_id"]
    assert spanish_state["latest"]["report_id"] == spanish["report_id"]

    # Revoking the Spanish signature leaves the English one, and Spanish becomes a draft again.
    revoke = base + f"/signature/{spanish['report_id']}/revoke"
    assert client.post(revoke, json={"reason": "Wrong language"}).status_code == 200
    spanish_state = client.get(base + "/signature?language=es").json()
    assert spanish_state["active"] is None
    assert spanish_state["latest"]["status"] == "revoked"
    assert spanish_state["signed_languages"] == ["en"]
    assert client.get(base + ".pdf?language=es").content != spanish_pdf
    assert client.get(base + ".pdf").content == english_pdf


def test_an_unknown_report_language_is_rejected(signing_context):
    client, base, *_ = signing_context
    assert client.get(base + ".pdf?language=fr").status_code == 422
    assert client.post(base + "/finalize?language=fr").status_code == 422
    assert client.get(base + "/signature?language=fr").status_code == 422

def test_certificate_signed_report_round_trip(db, signing_context, bundle):
    import json
    from zipfile import ZipFile

    from app.services.report_certificate_signing import load_report_certificate
    from tests.test_report_certificate_signing import _json_status, _pdf_status

    client, base, assessment, actor, representative, outsider, settings, _ = signing_context
    legacy = _finalize(client, base)
    legacy_pdf = client.get(base + ".pdf").content
    assert legacy["certificate_sha256"] is None
    settings.report_certificate_signing_required = True
    assert client.get(base + "/signature").json()["signing_available"] is False
    assert client.post(base + "/finalize").status_code == 409
    path, password = bundle
    settings.report_certificate_path = path
    settings.report_certificate_password = SecretStr(password.decode())
    assert client.get(base + "/signature").json()["certificate_signing"] is True
    assert client.post(base + "/finalize").status_code == 409
    response = client.post(base + "/finalize", json={"approval_name": "Consultant Alice"})
    assert response.status_code == 201, response.text
    signed = response.json()
    report_id = signed["report_id"]
    assert signed["version_no"] == 2
    material = load_report_certificate(path, password)
    assert signed["certificate_sha256"] == material.fingerprint
    record = db.get(SignedReport, UUID(report_id))
    pdf = client.get(base + ".pdf").content
    assert pdf == record.pdf_bytes
    assert _pdf_status(pdf, material).bottom_line
    with pdfplumber.open(BytesIO(pdf)) as document:
        content = " ".join(page.extract_text() or "" for page in document.pages)
    assert "Approved by: Consultant Alice" in content
    assert _verify(client, report_id, pdf).json()["result"] == "valid"
    assert _verify(client, legacy["report_id"], legacy_pdf).json()["result"] == "valid"
    bundle_url = base + f"/signature/{report_id}/json.zip"
    response = client.get(bundle_url)
    assert response.status_code == 200, response.text
    with ZipFile(BytesIO(response.content)) as archive:
        names = archive.namelist()
        assert len(names) == 2
        json_bytes = archive.read(next(name for name in names if name.endswith(".json")))
        cms = archive.read(next(name for name in names if name.endswith(".p7s")))
    assert client.get(base + ".json").content == json_bytes == record.signed_json_bytes
    assert cms == record.json_cms_signature
    approval = json.loads(json_bytes)["approval"]
    assert approval["consultant_name"] == "Consultant Alice"
    assert approval["consultant_email"] == actor[0].email
    assert approval["report_id"] == report_id
    assert datetime.fromisoformat(approval["approved_at"]) == record.signed_at
    assert _json_status(json_bytes, cms, material).bottom_line
    changed = json_bytes.replace(b"Consultant Alice", b"Consultant Blice", 1)
    assert changed != json_bytes and len(changed) == len(json_bytes)
    assert not _json_status(changed, cms, material).bottom_line
    with pytest.raises(DBAPIError, match="certificate artifacts are immutable"):
        with db.begin_nested():
            db.execute(update(SignedReport).where(SignedReport.id == UUID(report_id)).values(signed_json_bytes=changed))
    consultant = actor[0]
    actor[0] = representative
    assert client.get(bundle_url).status_code == 200
    assert client.post(base + "/finalize", json={"approval_name": "Representative"}).status_code == 403
    actor[0] = outsider
    assert client.get(bundle_url).status_code == 404
    actor[0] = consultant
    assessment.title = "Later edits"
    db.commit()
    assert client.get(base + ".json").content == json_bytes
    assert client.post(base + f"/signature/{report_id}/revoke", json={"reason": "Test revocation"}).status_code == 200
    assert client.get(bundle_url).status_code == 404


def test_administrator_cannot_finalize_certificate_report(
    db, signing_context, bundle
):
    client, base, assessment, actor, _, _, settings, _ = signing_context
    administrator = make_user(db)
    db.add(
        OrganizationMembership(
            organization_id=assessment.organization_id,
            user_id=administrator.id,
            role="administrator",
        )
    )
    db.commit()

    path, password = bundle
    settings.report_certificate_signing_required = True
    settings.report_certificate_path = path
    settings.report_certificate_password = SecretStr(password.decode())

    actor[0] = administrator

    state = client.get(base + "/signature")
    assert state.status_code == 200
    assert state.json()["certificate_signing"] is True
    assert state.json()["signing_available"] is True
    assert state.json()["can_finalize"] is False

    response = client.post(
        base + "/finalize",
        json={"approval_name": "Administrator"},
    )
    assert response.status_code == 403, response.text

    assert db.scalar(
        select(SignedReport.id).where(
            SignedReport.assessment_id == assessment.id
        )
    ) is None


def test_a_certificate_signed_report_in_spanish(db, signing_context, bundle):
    # AGRC-275 with AGRC-279: the certificate signature applies to the PDF in the chosen language.
    from app.services.report_certificate_signing import load_report_certificate
    from tests.test_report_certificate_signing import _pdf_status

    client, base, _, _, _, _, settings, _ = signing_context
    path, password = bundle
    settings.report_certificate_signing_required = True
    settings.report_certificate_path = path
    settings.report_certificate_password = SecretStr(password.decode())

    response = client.post(base + "/finalize?language=es", json={"approval_name": "Consultora Ana"})
    assert response.status_code == 201, response.text
    signed = response.json()
    assert signed["language"] == "es"
    assert signed["certificate_sha256"] is not None

    pdf = client.get(base + ".pdf?language=es").content
    assert _pdf_status(pdf, load_report_certificate(path, password)).bottom_line
    with pdfplumber.open(BytesIO(pdf)) as document:
        content = " ".join(page.extract_text() or "" for page in document.pages)
    assert "Firmado digitalmente en nombre de Aligo" in content
    assert "Aprobado por: Consultora Ana" in content
    # The English PDF is still an unsigned draft.
    assert client.get(base + "/signature").json()["active"] is None
