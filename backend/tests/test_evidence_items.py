"""AGRC-182 / AGRC-185: every evidence source in one representation, with provenance and isolation."""

import hashlib
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1.dependencies import get_db_session
from app.core.config import Settings
from app.db.models import (
    EvidenceAnswerProposal,
    EvidenceFile,
    InterviewTurn,
    OrganizationMembership,
    TenantConfigurationSnapshot,
)
from app.main import app
from app.schemas.decision_trace import DecisionTrace
from app.security.auth import get_current_user
from app.services.decision_traces import record_interview_trace
from app.services.evidence_items import collect_evidence
from app.services.evidence_links import link_evidence_to_control
from app.services.m365.snapshots import collect_snapshot
from app.services.passage_matching import MATCHER_VERSION
from tests.test_answer_proposals import MFA, MFA_POLICY, db, document
from tests.test_assessments_db import make_assessment, make_control, make_organization, make_user
from tests.test_review_evidence_db import add_turn


def member(db, organization, role):
    user = make_user(db)
    db.add(OrganizationMembership(organization_id=organization.id, user_id=user.id, role=role, status="active"))
    db.commit()
    return user


def make_setup(db):
    organization = make_organization(db)
    assessment = make_assessment(db, organization)
    return SimpleNamespace(
        organization=organization,
        assessment=assessment,
        mfa=make_control(db, organization, assessment, control_code="PR.AA-03"),
        review=make_control(
            db, organization, assessment, control_code="PR.AA-05", control_title="Access is reviewed"
        ),
        consultant=member(db, organization, "consultant"),
        representative=member(db, organization, "representative"),
    )


@pytest.fixture
def setup(db):
    return make_setup(db)


def answer(db, setup, content, control_codes=("PR.AA-03",)):
    """A participant answer that an agent decision about the controls cites."""
    turn = add_turn(db, setup.organization, setup.assessment, content)
    trace = DecisionTrace(
        organization_id=setup.organization.id,
        assessment_id=setup.assessment.id,
        decision_type="status_assessed",
        control_ids=list(control_codes),
        sources=[{"type": "interview_turn", "ref": f"interview_turn:{turn.id}"}],
        actor_type="agent",
        prompt_id="rule:close-on-no",
        prompt_version="0.1.0",
        kb_version="demo-0.2",
        output={"status": "not_implemented"},
        rationale="The participant said MFA is not enforced.",
        confidence=0.8,
    )
    record_interview_trace(db, trace, [turn.id])
    db.commit()
    return turn


def proposal(db, setup, evidence, state, user=None):
    accepted = state in ("confirmed", "corrected")
    decided = state in ("confirmed", "corrected", "rejected")
    row = EvidenceAnswerProposal(
        organization_id=setup.organization.id,
        assessment_id=setup.assessment.id,
        assessment_control_id=setup.mfa.id,
        evidence_file_id=evidence.id,
        locator={"page": 2, "section": "1. Access Control", "char_start": 0, "char_end": len(MFA)},
        excerpt=MFA,
        passage_key=hashlib.sha256(f"{state}-{uuid4()}".encode()).hexdigest(),
        proposed_text=f'Our policy states: "{MFA}"',
        match_confidence=0.75,
        matcher_version="lexical-0.1",
        prompt_id="rule:answer-from-document",
        prompt_version="0.1.0",
        state=state,
        final_text="We require MFA for administrators." if accepted else None,
        decided_by_user_id=user.id if decided else None,
        decided_at=datetime.now(timezone.utc) if decided else None,
    )
    db.add(row)
    db.commit()
    return row


def items_of(collection, source_type):
    return [item for item in collection.items if item.source_type == source_type]


# --- Each source, with its provenance ---------------------------------------------------------


def test_an_answer_cited_by_an_agent_decision_is_stated_evidence(db, setup):
    turn = answer(db, setup, "We don't enforce MFA for admins.")

    [item] = items_of(collect_evidence(db, setup.organization.id, setup.assessment.id), "interview_answer")

    assert item.item_id == f"interview_answer:{turn.id}:PR.AA-03"
    assert item.assurance == "stated"
    assert item.origin == "representative"
    assert item.control_code == "PR.AA-03"
    assert item.assessment_control_id == setup.mfa.id
    assert item.reference == f"interview_turn:{turn.id}"
    assert item.content == "We don't enforce MFA for admins."
    assert item.collected_at == turn.created_at
    assert len(item.details["trace_ids"]) == 1


def test_one_answer_about_two_controls_gives_one_item_per_control(db, setup):
    turn = answer(db, setup, "Neither MFA nor access reviews.", control_codes=("PR.AA-03", "PR.AA-05"))

    items = items_of(collect_evidence(db, setup.organization.id, setup.assessment.id), "interview_answer")

    assert {item.item_id for item in items} == {
        f"interview_answer:{turn.id}:PR.AA-03",
        f"interview_answer:{turn.id}:PR.AA-05",
    }


def test_an_answer_no_decision_cites_is_not_evidence(db, setup):
    add_turn(db, setup.organization, setup.assessment, "Hello, I'm the IT manager.")

    assert items_of(collect_evidence(db, setup.organization.id, setup.assessment.id), "interview_answer") == []


def test_every_matching_document_passage_is_proposed_evidence_with_its_location(db, setup):
    evidence = document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)

    items = items_of(collect_evidence(db, setup.organization.id, setup.assessment.id), "document_passage")
    [item] = [item for item in items if item.control_code == "PR.AA-03"]

    assert {other.assurance for other in items} == {"proposed"}
    assert item.assurance == "proposed"
    assert item.origin == "system"
    assert item.control_code == "PR.AA-03"
    assert item.reference == f"document_span:{evidence.id}#page=2"
    assert item.content == MFA
    assert item.confidence == 0.75
    assert item.collected_at == evidence.created_at
    start, end = item.details["char_start"], item.details["char_end"]
    assert MFA_POLICY[start:end] == MFA
    assert item.details["linked"] is False
    assert item.details["matcher_version"] == MATCHER_VERSION


def test_a_link_is_never_verification_whoever_made_it(db, setup):
    by_consultant = document(db, setup.organization, "Access policy.", name="access.pdf", assessment_id=setup.assessment.id)
    by_representative = document(db, setup.organization, "Review log.", name="review.pdf", assessment_id=setup.assessment.id)
    link_evidence_to_control(db, setup.organization.id, by_consultant.id, setup.mfa.id, setup.consultant.id)
    link_evidence_to_control(db, setup.organization.id, by_representative.id, setup.review.id, setup.representative.id)
    db.commit()

    items = {
        item.details["file_name"]: item
        for item in items_of(collect_evidence(db, setup.organization.id, setup.assessment.id), "document_link")
    }

    assert {item.assurance for item in items.values()} == {"linked"}
    assert items["access.pdf"].origin == "consultant"
    assert items["access.pdf"].details["linked_by_role"] == "consultant"
    assert items["access.pdf"].author_user_id == setup.consultant.id
    assert items["access.pdf"].reference == f"document_span:{by_consultant.id}"
    assert items["review.pdf"].origin == "representative"
    assert items["review.pdf"].control_code == "PR.AA-05"


def test_a_suspended_linker_and_a_platform_administrator_keep_the_same_assurance(db, setup):
    suspended = member(db, setup.organization, "consultant")
    db.scalars(
        select(OrganizationMembership).where(OrganizationMembership.user_id == suspended.id)
    ).one().status = "suspended"
    admin = make_user(db)
    admin.is_platform_admin = True
    db.commit()
    first = document(db, setup.organization, "Access policy.", name="a.pdf", assessment_id=setup.assessment.id)
    second = document(db, setup.organization, "Review log.", name="b.pdf", assessment_id=setup.assessment.id)
    link_evidence_to_control(db, setup.organization.id, first.id, setup.mfa.id, suspended.id)
    link_evidence_to_control(db, setup.organization.id, second.id, setup.mfa.id, admin.id)
    db.commit()

    items = {
        item.details["file_name"]: item
        for item in items_of(collect_evidence(db, setup.organization.id, setup.assessment.id), "document_link")
    }

    assert items["a.pdf"].assurance == items["b.pdf"].assurance == "linked"
    assert (items["a.pdf"].origin, items["a.pdf"].details["linked_by_role"]) == ("representative", None)
    assert (items["b.pdf"].origin, items["b.pdf"].details["linked_by_role"]) == ("consultant", "administrator")


def test_every_source_keeps_only_in_scope_controls(db, setup):
    turn = answer(db, setup, "Neither MFA nor access reviews.", control_codes=("PR.AA-03", "PR.AA-05"))
    evidence = document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)
    link_evidence_to_control(db, setup.organization.id, evidence.id, setup.review.id, setup.consultant.id)
    db.commit()
    collect_snapshot(
        db, Settings(_env_file=None, ms365_data_mode="sample"), setup.organization.id, setup.assessment.id, None
    )
    setup.review.in_scope = False
    setup.review.scope_rationale = "Access reviews are covered by another assessment."
    db.commit()

    items = collect_evidence(db, setup.organization.id, setup.assessment.id).items

    assert {item.control_code for item in items} == {"PR.AA-03"}
    assert all(item.assessment_control_id == setup.mfa.id for item in items)
    assert f"interview_answer:{turn.id}:PR.AA-03" in {item.item_id for item in items}
    # The sample tenant also has checks for PR.AA-01 and PR.AA-05, which are not in scope.
    assert {item.details["check_id"] for item in items if item.source_type == "tenant_check"} == {
        "mfa_required",
        "mfa_registration",
    }


def test_a_newer_snapshot_of_another_assessment_does_not_hide_this_one(db, setup):
    settings = Settings(_env_file=None, ms365_data_mode="sample")
    mine = collect_snapshot(db, settings, setup.organization.id, setup.assessment.id, None)
    sibling = make_assessment(db, setup.organization)
    collect_snapshot(db, settings, setup.organization.id, sibling.id, None)

    items = items_of(collect_evidence(db, setup.organization.id, setup.assessment.id), "tenant_check")

    assert items
    assert {item.details["snapshot_id"] for item in items} == {str(mine.id)}


def test_document_answers_keep_their_state_and_rejected_ones_are_not_evidence(db, setup):
    evidence = document(db, setup.organization, "Unrelated text.", assessment_id=setup.assessment.id)
    proposed = proposal(db, setup, evidence, "proposed")
    confirmed = proposal(db, setup, evidence, "confirmed", user=setup.representative)
    proposal(db, setup, evidence, "rejected", user=setup.representative)

    items = {
        item.item_id: item
        for item in items_of(collect_evidence(db, setup.organization.id, setup.assessment.id), "document_answer")
    }

    assert set(items) == {f"document_answer:{proposed.id}", f"document_answer:{confirmed.id}"}
    assert items[f"document_answer:{proposed.id}"].assurance == "proposed"
    assert items[f"document_answer:{proposed.id}"].content == proposed.proposed_text
    accepted = items[f"document_answer:{confirmed.id}"]
    assert accepted.assurance == "stated"
    assert accepted.origin == "representative"
    assert accepted.outcome == "confirmed"
    assert accepted.content == "We require MFA for administrators."
    assert accepted.author_user_id == setup.representative.id
    assert accepted.reference == f"document_span:{evidence.id}#page=2"


def test_tenant_checks_come_only_from_the_newest_snapshot(db, setup):
    settings = Settings(_env_file=None, ms365_data_mode="sample")
    collect_snapshot(db, settings, setup.organization.id, setup.assessment.id, setup.consultant.id)
    newest = collect_snapshot(db, settings, setup.organization.id, setup.assessment.id, setup.consultant.id)

    items = items_of(collect_evidence(db, setup.organization.id, setup.assessment.id), "tenant_check")

    assert items
    assert {item.details["snapshot_id"] for item in items} == {str(newest.id)}
    assert {item.assurance for item in items} == {"observed"}
    assert {item.reference for item in items} == {f"tenant_configuration:{newest.id}/"}
    assert all(item.outcome in ("pass", "fail", "not_available") for item in items)
    mfa = next(item for item in items if item.control_code == "PR.AA-03")
    assert mfa.assessment_control_id == setup.mfa.id


# --- Isolation, filters, references ------------------------------------------------------------


def fill_every_source(db, setup):
    answer(db, setup, "We don't enforce MFA for admins.")
    evidence = document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)
    link_evidence_to_control(db, setup.organization.id, evidence.id, setup.mfa.id, setup.consultant.id)
    db.commit()
    proposal(db, setup, evidence, "proposed")
    collect_snapshot(
        db, Settings(_env_file=None, ms365_data_mode="sample"), setup.organization.id, setup.assessment.id, None
    )


def test_items_never_come_from_another_organization_or_assessment(db, setup):
    fill_every_source(db, setup)
    other = make_setup(db)
    fill_every_source(db, other)
    sibling = make_assessment(db, setup.organization)

    mine = collect_evidence(db, setup.organization.id, setup.assessment.id)
    theirs = collect_evidence(db, other.organization.id, other.assessment.id)

    assert {item.organization_id for item in mine.items} == {setup.organization.id}
    assert {item.assessment_id for item in mine.items} == {setup.assessment.id}
    assert not {item.item_id for item in mine.items} & {item.item_id for item in theirs.items}
    assert collect_evidence(db, setup.organization.id, sibling.id).items == []
    assert collect_evidence(db, other.organization.id, setup.assessment.id).items == []


def test_item_ids_are_unique_and_every_reference_resolves_to_its_source(db, setup):
    fill_every_source(db, setup)

    collection = collect_evidence(db, setup.organization.id, setup.assessment.id)

    assert {item.source_type for item in collection.items} == {
        "interview_answer",
        "document_passage",
        "document_link",
        "document_answer",
        "tenant_check",
    }
    assert len({item.item_id for item in collection.items}) == len(collection.items)
    for item in collection.items:
        kind, _, rest = item.reference.partition(":")
        identifier = rest.split("#", 1)[0].split("/", 1)[0]
        model = {
            "interview_turn": InterviewTurn,
            "document_span": EvidenceFile,
            "tenant_configuration": TenantConfigurationSnapshot,
        }[kind]
        row = db.get(model, UUID(identifier))
        assert row is not None, item.reference
        assert row.organization_id == setup.organization.id


def test_filtering_by_control_and_counting_per_source(db, setup):
    fill_every_source(db, setup)

    collection = collect_evidence(db, setup.organization.id, setup.assessment.id, control_code="PR.AA-03")

    assert collection.items
    assert {item.control_code for item in collection.items} == {"PR.AA-03"}
    assert sum(collection.counts.values()) == len(collection.items)
    assert set(collection.counts) == {
        "interview_answer",
        "document_passage",
        "document_link",
        "document_answer",
        "tenant_check",
    }


def test_an_assessment_without_evidence_has_no_items(db, setup):
    collection = collect_evidence(db, setup.organization.id, setup.assessment.id)
    assert collection.items == []
    assert set(collection.counts.values()) == {0}


# --- API ---------------------------------------------------------------------------------------


@pytest.fixture
def api(db):
    saved = dict(app.dependency_overrides)
    app.dependency_overrides[get_db_session] = lambda: db
    client = TestClient(app)

    def as_user(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return client

    try:
        yield as_user
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved)


def url(setup):
    return f"/api/v1/organizations/{setup.organization.id}/assessments/{setup.assessment.id}/evidence-items"


def test_a_consultant_reads_the_evidence_items(api, db, setup):
    fill_every_source(db, setup)

    response = api(setup.consultant).get(url(setup), params={"control_code": "PR.AA-03"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["assessment_id"] == str(setup.assessment.id)
    assert body["items"]
    assert {item["control_code"] for item in body["items"]} == {"PR.AA-03"}
    assert body["counts"]["interview_answer"] == 1


def test_a_platform_administrator_reads_the_evidence_items(api, db, setup):
    admin = make_user(db)
    admin.is_platform_admin = True
    db.commit()

    assert api(admin).get(url(setup)).status_code == 200


def test_a_representative_cannot_read_the_evidence_items(api, setup):
    assert api(setup.representative).get(url(setup)).status_code == 403


def test_a_non_member_gets_not_found(api, db, setup):
    outsider = make_user(db)
    assert api(outsider).get(url(setup)).status_code == 404


def test_an_unknown_assessment_is_not_found(api, setup):
    path = f"/api/v1/organizations/{setup.organization.id}/assessments/{uuid4()}/evidence-items"
    assert api(setup.consultant).get(path).status_code == 404
