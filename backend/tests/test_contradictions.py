"""HU-14 / AGRC-189: contradictions between interview answers, documents and Microsoft 365 checks."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.db.models import (
    ControlResult,
    DecisionTraceRecord,
    DecisionTraceSourceRecord,
    EvidenceAnswerProposal,
    EvidenceFile,
    InterviewTurn,
    TenantConfigurationSnapshot,
)
from app.schemas.decision_trace import DecisionTrace
from app.schemas.evidence_items import EvidenceItem
from app.services.contradictions import (
    _control_consistency,
    detect_contradictions,
    is_negated,
)
from app.services.evidence_links import link_evidence_to_control
from app.services.m365.snapshots import collect_snapshot
from app.services.review_evidence import get_review_evidence
from tests.test_answer_proposals import (  # noqa: F401 (PostgreSQL fixture)
    MFA_POLICY,
    db,
    document,
)
from tests.test_assessments_db import make_assessment, make_control, make_user
from tests.test_evidence_items import (  # noqa: F401 (API fixture)
    api,
    make_setup,
    proposal,
)
from tests.test_expert_review_db import make_result
from tests.test_review_evidence_db import add_turn

NEGATED_POLICY = (
    "Cover page.\f1. Access Control\n"
    "Administrator accounts are not required to use multi-factor authentication with an authenticator app."
)
START = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def setup(db):
    return make_setup(db)


def answer(db, setup, content, status, *, minutes=0, organization=None, assessment=None):
    """A participant answer and the agent's status decision about PR.AA-03 that cites it.

    The decision time is set explicitly: inside one test transaction now() never changes.
    """
    organization = organization or setup.organization
    assessment = assessment or setup.assessment
    turn = add_turn(db, organization, assessment, content)
    trace = DecisionTrace(
        organization_id=organization.id,
        assessment_id=assessment.id,
        decision_type="status_assessed",
        control_ids=["PR.AA-03"],
        sources=[{"type": "interview_turn", "ref": f"interview_turn:{turn.id}"}],
        actor_type="agent",
        prompt_id="rule:close-on-answer",
        prompt_version="0.1.0",
        kb_version="demo-0.2",
        output={"status": status},
        rationale="Concluded from the participant's answer.",
        confidence=0.8,
    )
    record = DecisionTraceRecord(**trace.model_dump(), created_at=START + timedelta(minutes=minutes))
    db.add(record)
    db.flush()
    db.add(
        DecisionTraceSourceRecord(
            organization_id=organization.id,
            trace_id=record.id,
            source_type="interview_turn",
            interview_turn_id=turn.id,
        )
    )
    db.commit()
    return turn


def sample_snapshot(db, setup):
    """The sample tenant: its MFA check (PR.AA-03) fails."""
    return collect_snapshot(
        db, Settings(_env_file=None, ms365_data_mode="sample"), setup.organization.id, setup.assessment.id, None
    )


def mfa(db, setup):
    [control] = detect_contradictions(db, setup.organization.id, setup.assessment.id, control_code="PR.AA-03").controls
    return control


# --- Conflicting evidence ----------------------------------------------------------------------


def test_a_no_against_a_document_that_requires_the_control_is_a_contradiction(db, setup):
    turn = answer(db, setup, "We don't use MFA for administrators.", "not_implemented")
    evidence = document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)

    control = mfa(db, setup)

    assert control.verdict == "contradiction"
    assert control.assessment_control_id == setup.mfa.id
    [flag] = control.contradictions
    assert flag.kind == "answer_vs_document"
    assert flag.control_code == "PR.AA-03"
    assert flag.first.reference == f"interview_turn:{turn.id}"
    assert flag.first.stance == "not_in_place"
    assert flag.first.outcome == "not_implemented"
    assert flag.first.content == "We don't use MFA for administrators."
    assert flag.second.reference == f"document_span:{evidence.id}#page=2"
    assert flag.second.stance == "in_place"
    assert flag.second.source_type == "document_passage"
    assert "multi-factor authentication" in flag.second.content


def test_a_yes_against_a_failing_tenant_check_is_a_contradiction(db, setup):
    answer(db, setup, "Yes, every administrator uses MFA.", "implemented")
    snapshot = sample_snapshot(db, setup)

    control = mfa(db, setup)

    assert control.verdict == "contradiction"
    # Both failing PR.AA-03 checks of the sample tenant (MFA not required, an admin with no method).
    flags = control.contradictions
    assert len(flags) == 2
    for flag in flags:
        assert flag.kind == "answer_vs_configuration"
        assert flag.first.stance == "in_place"
        assert flag.second.source_type == "tenant_check"
        assert flag.second.outcome == "fail"
        assert flag.second.reference == f"tenant_configuration:{snapshot.id}/"


def test_a_document_against_a_failing_tenant_check_is_a_contradiction(db, setup):
    document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)
    sample_snapshot(db, setup)

    control = mfa(db, setup)

    assert control.verdict == "contradiction"
    assert [flag.kind for flag in control.contradictions] == ["document_vs_configuration"] * 2


def test_each_document_is_flagged_once_through_its_strongest_item(db, setup):
    answer(db, setup, "No MFA here.", "not_implemented")
    first = document(db, setup.organization, MFA_POLICY, name="policy-a.pdf", assessment_id=setup.assessment.id)
    document(db, setup.organization, MFA_POLICY + "\nVersion 2.", name="policy-b.pdf", assessment_id=setup.assessment.id)
    accepted = proposal(db, setup, first, "confirmed", user=setup.representative)

    flags = mfa(db, setup).contradictions

    assert len(flags) == 2
    by_reference = {flag.second.reference.split("#")[0]: flag.second for flag in flags}
    assert by_reference[f"document_span:{first.id}"].item_id == f"document_answer:{accepted.id}"
    assert len({flag.contradiction_id for flag in flags}) == 2


# --- Consistent and insufficient evidence ------------------------------------------------------


def test_a_yes_and_a_document_that_requires_the_control_are_consistent(db, setup):
    answer(db, setup, "Yes, MFA is enforced.", "implemented")
    document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)

    control = mfa(db, setup)

    assert control.verdict == "consistent"
    assert control.contradictions == []
    assert control.compared_sources == ["interview_answer", "document_passage"]


def test_a_no_and_a_failing_tenant_check_are_consistent(db, setup):
    answer(db, setup, "We don't enforce MFA.", "not_implemented")
    sample_snapshot(db, setup)

    assert mfa(db, setup).verdict == "consistent"


def test_no_evidence_is_insufficient_not_contradictory(db, setup):
    control = mfa(db, setup)

    assert control.verdict == "insufficient_evidence"
    assert control.note == "No evidence about this control yet."


def test_a_single_kind_of_source_is_insufficient(db, setup):
    answer(db, setup, "We don't enforce MFA.", "not_implemented")

    control = mfa(db, setup)

    assert control.verdict == "insufficient_evidence"
    assert control.note == "Only the interview gives comparable evidence about this control."


def test_a_partial_answer_never_contradicts(db, setup):
    answer(db, setup, "Only some admins use MFA.", "partially_implemented")
    document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)
    sample_snapshot(db, setup)

    control = mfa(db, setup)

    assert [flag.kind for flag in control.contradictions] == ["document_vs_configuration"] * 2
    assert "interview_answer" not in control.compared_sources


def test_a_linked_file_alone_is_not_compared(db, setup):
    answer(db, setup, "We don't enforce MFA.", "not_implemented")
    attachment = document(db, setup.organization, "Screenshot of the console.", name="console-export.pdf")
    link_evidence_to_control(db, setup.organization.id, attachment.id, setup.mfa.id, setup.consultant.id)
    db.commit()

    assert mfa(db, setup).verdict == "insufficient_evidence"


# --- False positives ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, negated",
    [
        ("Administrators must use multi-factor authentication.", False),
        ("Administrators are not required to use MFA.", True),
        ("MFA isn't enforced for service accounts.", True),
        ("MFA is optional for contractors.", True),
        ("Los administradores deben usar autenticación multifactor.", False),
        ("Los administradores no usan autenticación multifactor.", True),
        ("Acceso remoto sin MFA.", True),
        ("Notification of changes is required.", False),
        # Requirements that only contain a negation word (review of #117).
        ("MFA is required for all administrators without exception.", False),
        ("Access is reviewed no later than every 90 days.", False),
        ("No more than four Global Administrators are allowed.", False),
        ("La autenticación multifactor es obligatoria sin excepción.", False),
        ("Los accesos se revisan no más tarde de 90 días.", False),
        ("MFA is not required, without exception.", True),
    ],
)
def test_negations_in_english_and_spanish(text, negated):
    assert is_negated(text) is negated


def test_a_negated_passage_is_ambiguous_and_never_flagged(db, setup):
    answer(db, setup, "We don't use MFA.", "not_implemented")
    document(db, setup.organization, NEGATED_POLICY, assessment_id=setup.assessment.id)

    control = mfa(db, setup)

    assert control.contradictions == []
    assert "document_passage" not in control.compared_sources


@pytest.mark.parametrize(
    "older, newer, verdict",
    [
        ("not_implemented", "implemented", "consistent"),
        ("implemented", "not_implemented", "contradiction"),
    ],
)
def test_the_newest_decision_about_the_control_is_the_interview_position(db, setup, older, newer, verdict):
    answer(db, setup, "First answer.", older, minutes=0)
    latest = answer(db, setup, "Later answer.", newer, minutes=30)
    document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)

    control = mfa(db, setup)

    assert control.verdict == verdict
    if verdict == "contradiction":
        assert control.contradictions[0].first.reference == f"interview_turn:{latest.id}"


def test_an_out_of_scope_control_is_not_reported(db, setup):
    setup.review.in_scope = False
    setup.review.scope_rationale = "Access reviews are out of scope for this assessment."
    db.commit()

    report = detect_contradictions(db, setup.organization.id, setup.assessment.id)

    assert [control.control_code for control in report.controls] == ["PR.AA-03"]


# --- Isolation, references and no side effects --------------------------------------------------


def test_evidence_of_another_organization_or_assessment_is_never_compared(db, setup):
    answer(db, setup, "We don't use MFA.", "not_implemented")
    other = make_setup(db)
    document(db, other.organization, MFA_POLICY, assessment_id=other.assessment.id)
    collect_snapshot(
        db, Settings(_env_file=None, ms365_data_mode="sample"), other.organization.id, other.assessment.id, None
    )
    sibling = make_assessment(db, setup.organization)
    make_control(db, setup.organization, sibling, control_code="PR.AA-03")
    document(db, setup.organization, MFA_POLICY, assessment_id=sibling.id)

    control = mfa(db, setup)

    assert control.verdict == "insufficient_evidence"
    assert control.contradictions == []
    assert detect_contradictions(db, other.organization.id, setup.assessment.id).controls == []


def test_every_flag_points_to_rows_of_the_same_organization(db, setup):
    answer(db, setup, "Yes, MFA everywhere.", "implemented")
    document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)
    sample_snapshot(db, setup)

    flags = mfa(db, setup).contradictions

    assert {flag.kind for flag in flags} == {"answer_vs_configuration", "document_vs_configuration"}
    models = {
        "interview_turn": InterviewTurn,
        "document_span": EvidenceFile,
        "tenant_configuration": TenantConfigurationSnapshot,
    }
    for flag in flags:
        for side in (flag.first, flag.second):
            kind, _, rest = side.reference.partition(":")
            row = db.get(models[kind], UUID(rest.split("#", 1)[0].split("/", 1)[0]))
            assert row is not None and row.organization_id == setup.organization.id


def test_detection_changes_no_answer_result_or_trace(db, setup):
    answer(db, setup, "We don't use MFA.", "not_implemented")
    evidence = document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)
    proposal(db, setup, evidence, "confirmed", user=setup.representative)
    make_result(db, setup.organization, setup.mfa, control_status="not_implemented")

    def counts():
        return [
            db.scalar(select(func.count()).select_from(model))
            for model in (DecisionTraceRecord, ControlResult, EvidenceAnswerProposal)
        ]

    before = counts()
    assert mfa(db, setup).verdict == "contradiction"
    assert not db.new and not db.dirty
    assert counts() == before
    result = db.scalars(select(ControlResult).where(ControlResult.assessment_control_id == setup.mfa.id)).one()
    assert result.control_status == "not_implemented"


# --- Expert review and API (AGRC-188) ----------------------------------------------------------


def test_the_expert_review_shows_the_contradictions_of_its_control(db, setup):
    answer(db, setup, "We don't use MFA.", "not_implemented")
    document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)
    result = make_result(db, setup.organization, setup.mfa, control_status="not_implemented")

    evidence = get_review_evidence(db, result.id, setup.consultant)

    assert evidence.consistency is not None
    assert evidence.consistency.control_code == "PR.AA-03"
    assert evidence.consistency.verdict == "contradiction"
    assert evidence.consistency.contradictions[0].kind == "answer_vs_document"


def url(setup):
    return f"/api/v1/organizations/{setup.organization.id}/assessments/{setup.assessment.id}/contradictions"


def test_a_consultant_reads_the_contradictions(api, db, setup):
    answer(db, setup, "We don't use MFA.", "not_implemented")
    document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)

    response = api(setup.consultant).get(url(setup))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["detector_version"] == "rule:contradiction-0.1"
    assert body["counts"] == {"contradiction": 1, "consistent": 0, "insufficient_evidence": 1, "contradictions": 1}
    [flagged] = [control for control in body["controls"] if control["verdict"] == "contradiction"]
    assert flagged["contradictions"][0]["first"]["reference"].startswith("interview_turn:")


def test_a_representative_cannot_read_the_contradictions(api, setup):
    assert api(setup.representative).get(url(setup)).status_code == 403


def test_a_non_member_gets_not_found(api, db, setup):
    assert api(make_user(db)).get(url(setup)).status_code == 404


def test_an_unknown_assessment_is_not_found(api, setup):
    path = f"/api/v1/organizations/{setup.organization.id}/assessments/{uuid4()}/contradictions"
    assert api(setup.consultant).get(path).status_code == 404


# --- Rules on built items (no database) ---------------------------------------------------------


def item(source_type, assurance, *, file="doc-1", content="Administrators must use MFA.", **changes):
    fields = dict(
        item_id=f"{source_type}:{uuid4()}",
        source_type=source_type,
        assurance=assurance,
        origin="system",
        organization_id=uuid4(),
        assessment_id=uuid4(),
        assessment_control_id=uuid4(),
        control_code="PR.AA-03",
        reference=f"document_span:{file}",
        content=content,
        details={"evidence_file_id": file},
    )
    fields.update(changes)
    return EvidenceItem(**fields)


def consistency(*items):
    return _control_consistency(SimpleNamespace(control_code="PR.AA-03", id=uuid4()), list(items))


def test_a_document_and_a_passing_check_agree():
    result = consistency(
        item("document_passage", "proposed", confidence=0.8),
        item("tenant_check", "observed", outcome="pass", reference="tenant_configuration:s/"),
    )

    assert result.verdict == "consistent"
    assert result.contradictions == []


def test_a_document_and_a_failing_check_disagree():
    result = consistency(
        item("document_passage", "proposed", confidence=0.8),
        item("tenant_check", "observed", outcome="fail", reference="tenant_configuration:s/"),
    )

    [flag] = result.contradictions
    assert flag.kind == "document_vs_configuration"
    assert "unconfirmed match" in flag.summary


@pytest.mark.parametrize(
    "present, expected",
    [
        (("passage", "proposed_answer", "accepted_answer"), "accepted_answer"),
        (("passage", "proposed_answer"), "proposed_answer"),
        (("passage",), "passage"),
    ],
)
def test_each_document_is_represented_by_its_strongest_item(present, expected):
    candidates = {
        "passage": item("document_passage", "proposed", confidence=0.95, item_id="passage"),
        "proposed_answer": item("document_answer", "proposed", confidence=0.6, item_id="proposed_answer"),
        "accepted_answer": item("document_answer", "stated", confidence=0.5, item_id="accepted_answer"),
    }
    answer_item = item(
        "interview_answer", "stated", outcome="not_implemented", reference="interview_turn:t", content="No MFA."
    )

    result = consistency(answer_item, *(candidates[name] for name in present))

    [flag] = result.contradictions
    assert flag.second.item_id == expected
    if expected == "accepted_answer":
        assert "confirmed document answer" in flag.summary
    else:
        assert "unconfirmed match" in flag.summary


def test_a_document_answer_is_checked_on_the_passage_it_quotes():
    answer_item = item(
        "interview_answer", "stated", outcome="not_implemented", reference="interview_turn:t", content="No MFA."
    )
    # The representative's wording has a negation, but the quoted passage requires MFA: it counts.
    quoted_positive = item(
        "document_answer",
        "stated",
        content="We don't allow any exception: admins use MFA.",
        details={"evidence_file_id": "doc-1", "excerpt": "Administrators must use MFA."},
    )
    # The wording reads as a requirement, but the quoted passage is negated: it is left out.
    quoted_negated = item(
        "document_answer",
        "stated",
        file="doc-2",
        content="Our policy covers MFA.",
        details={"evidence_file_id": "doc-2", "excerpt": "MFA is not required for administrators."},
    )

    result = consistency(answer_item, quoted_positive, quoted_negated)

    assert [flag.second.item_id for flag in result.contradictions] == [quoted_positive.item_id]
