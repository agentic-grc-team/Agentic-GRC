"""AGRC-269: a consultant verifies a file linked to a control in expert review."""

from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1.dependencies import get_db_session
from app.db.models import DecisionTraceRecord, EvidenceControlLink, OrganizationMembership
from app.main import app
from app.schemas.maturity import MaturityEvidence
from app.security.auth import get_current_user
from app.services.evidence_items import collect_evidence
from app.services.evidence_verification import verify_linked_evidence, withdraw_evidence_verification
from app.services.maturity import maturity_evidence
from app.services.reports.source import _linked_evidence_by_control
from app.services.review_evidence import get_review_evidence
from tests.test_evidence_db import store
from tests.test_expert_review_db import db, make_control, make_review_context, make_user
from tests.test_maturity import VERIFIED, final, one
from tests.test_review_evidence_db import make_evidence_result


def validation_traces(db, assessment):
    return list(
        db.scalars(
            select(DecisionTraceRecord)
            .where(
                DecisionTraceRecord.organization_id == assessment.organization_id,
                DecisionTraceRecord.assessment_id == assessment.id,
                DecisionTraceRecord.decision_type == "evidence_validated",
            )
            .order_by(DecisionTraceRecord.created_at)
        )
    )


def link_of(db, control, document):
    return db.scalar(
        select(EvidenceControlLink).where(
            EvidenceControlLink.assessment_control_id == control.id,
            EvidenceControlLink.evidence_file_id == document.id,
        )
    )


def test_verifying_records_who_when_and_a_trace(db):
    org, user, assessment, control, result, document, linked_only = make_evidence_result(db)

    response = verify_linked_evidence(db, result.id, document.id, "Signed policy, version 2.", user)

    assert response.verification.verified_by_you is True
    assert response.verification.note == "Signed policy, version 2."
    link = link_of(db, control, document)
    assert link.verified_by_user_id == user.id
    assert link.verified_at is not None

    [trace] = validation_traces(db, assessment)
    assert trace.actor_type == "aligo_consultant"
    assert trace.actor_user_id == user.id
    assert trace.control_ids == [control.control_code]
    assert trace.output["verified"] is True
    assert trace.output["evidence_file_id"] == str(document.id)
    assert trace.rationale == "Signed policy, version 2."
    assert trace.sources == [{"type": "document_span", "ref": f"document_span:{document.id}", "excerpt": None}]

    evidence = get_review_evidence(db, result.id, user)
    by_id = {item.id: item for item in evidence.linked_documents}
    assert by_id[document.id].verification.note == "Signed policy, version 2."
    assert by_id[linked_only.id].verification is None


def test_another_reviewer_sees_the_verification_without_a_name(db):
    org, user, assessment, control, result, document, _ = make_evidence_result(db)
    verify_linked_evidence(db, result.id, document.id, None, user)

    colleague = make_user(db)
    db.add(OrganizationMembership(organization_id=org.id, user_id=colleague.id, role="consultant", status="active"))
    db.commit()

    evidence = get_review_evidence(db, result.id, colleague)
    verified = next(item for item in evidence.linked_documents if item.id == document.id)
    assert verified.verification.verified_by_you is False


def test_evidence_items_report_the_verified_link_as_expert_verified(db):
    org, user, assessment, control, result, document, linked_only = make_evidence_result(db)
    verify_linked_evidence(db, result.id, document.id, "Checked.", user)

    links = {
        item.details["evidence_file_id"]: item
        for item in collect_evidence(db, org.id, assessment.id).items
        if item.source_type == "document_link"
    }
    assert links[str(document.id)].assurance == "expert_verified"
    assert links[str(document.id)].details["verification_note"] == "Checked."
    assert links[str(linked_only.id)].assurance == "linked"


def test_a_verified_link_documents_and_verifies_the_practice(db):
    org, user, assessment, control, result, document, _ = make_evidence_result(db)

    before = maturity_evidence(db, org.id, assessment.id).get(control.control_code, MaturityEvidence())
    assert before.verified_practice is False

    verify_linked_evidence(db, result.id, document.id, None, user)
    after = maturity_evidence(db, org.id, assessment.id)[control.control_code]
    assert after.documented is True
    assert after.verified_practice is True
    assert after.consultant_verified is True
    assert f"document_span:{document.id}" in after.verification_references


def test_consultant_verification_reaches_managed_only_without_blockers():
    evidence = VERIFIED.model_copy(update={"consultant_verified": True})

    managed = one(final("PR.AA-03", "implemented"), evidence)
    assert managed.current == 3
    assert any("a consultant verified a linked file" in reason for reason in managed.reasons)

    pending = one(final("PR.AA-03", "implemented", evidence_pending=True), evidence)
    assert pending.current == 2

    contradicted = one(
        final("PR.AA-03", "implemented"),
        evidence.model_copy(update={"contradiction": True, "contradiction_ids": ["c-1"]}),
    )
    assert contradicted.current == 2


def test_withdrawing_clears_the_link_and_keeps_both_traces(db):
    org, user, assessment, control, result, document, _ = make_evidence_result(db)
    verify_linked_evidence(db, result.id, document.id, "Checked.", user)

    with pytest.raises(HTTPException) as error:
        verify_linked_evidence(db, result.id, document.id, None, user)
    assert error.value.status_code == 409

    response = withdraw_evidence_verification(db, result.id, document.id, user)
    assert response.verification is None
    link = link_of(db, control, document)
    assert (link.verified_at, link.verified_by_user_id, link.verification_note) == (None, None, None)
    assert [trace.output["verified"] for trace in validation_traces(db, assessment)] == [True, False]

    with pytest.raises(HTTPException) as error:
        withdraw_evidence_verification(db, result.id, document.id, user)
    assert error.value.status_code == 409


def test_only_a_file_linked_to_this_control_can_be_verified(db):
    org, user, assessment, control, result, _, _ = make_evidence_result(db)
    unlinked = store(db, org, assessment_id=assessment.id, original_filename="loose.txt")

    with pytest.raises(HTTPException) as error:
        verify_linked_evidence(db, result.id, unlinked.id, None, user)
    assert error.value.status_code == 404

    # Linked to another control of the same assessment: not this result's evidence.
    from app.services.evidence_links import link_evidence_to_control

    other = make_control(db, org, assessment, control_code="PR.AA-05", control_title="Access permissions")
    link_evidence_to_control(db, org.id, unlinked.id, other.id, user.id)
    with pytest.raises(HTTPException) as error:
        verify_linked_evidence(db, result.id, unlinked.id, None, user)
    assert error.value.status_code == 404
    assert validation_traces(db, assessment) == []


def test_a_completed_assessment_cannot_be_verified(db):
    org, user, assessment, control, result, document, _ = make_evidence_result(db)
    assessment.status = "completed"
    assessment.completed_at = datetime.now(timezone.utc)
    db.commit()

    with pytest.raises(HTTPException) as error:
        verify_linked_evidence(db, result.id, document.id, None, user)
    assert error.value.status_code == 409


def test_the_report_marks_a_verified_file(db):
    org, user, assessment, control, result, document, linked_only = make_evidence_result(db)
    verify_linked_evidence(db, result.id, document.id, None, user)

    files = {item.id: item for item in _linked_evidence_by_control(db, org.id, assessment.id, [control.id])[control.id]}
    assert files[document.id].verification == "verified"
    assert files[document.id].verification_label == "Verified by Aligo"
    assert files[document.id].verified_at is not None
    assert files[linked_only.id].verification == "not_verified"
    assert files[linked_only.id].verified_at is None


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_db_session, lambda: db)

    def as_user(user):
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
        return TestClient(app)

    return as_user


def test_api_verifies_and_withdraws(db, client):
    org, user, assessment, control, result, document, _ = make_evidence_result(db)
    url = f"/api/v1/expert-reviews/{result.id}/evidence/{document.id}/verification"
    api = client(user)

    response = api.put(url, json={"note": "  Approved policy.  "})
    assert response.status_code == 200
    assert response.json()["verification"]["note"] == "Approved policy."

    evidence = api.get(f"/api/v1/expert-reviews/{result.id}/evidence").json()
    verified = next(item for item in evidence["linked_documents"] if item["id"] == str(document.id))
    assert verified["verification"]["verified_by_you"] is True

    assert api.put(url, json={}).status_code == 409
    assert api.delete(url).status_code == 200
    assert api.put(url, json={"note": "x" * 501}).status_code == 422


@pytest.mark.parametrize("who", ["representative", "other_organization"])
def test_api_denies_other_roles_and_organizations(db, client, who):
    org, user, assessment, control, result, document, _ = make_evidence_result(db)
    if who == "representative":
        outsider = make_user(db)
        db.add(OrganizationMembership(organization_id=org.id, user_id=outsider.id, role="representative", status="active"))
        db.commit()
        expected = 403
    else:
        _, outsider, _, _, _, _ = make_review_context(db)
        expected = 404

    url = f"/api/v1/expert-reviews/{result.id}/evidence/{document.id}/verification"
    assert client(outsider).put(url, json={}).status_code == expected
    assert link_of(db, control, document).verified_at is None
