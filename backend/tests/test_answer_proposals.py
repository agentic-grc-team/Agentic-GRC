"""Answers proposed from uploaded documents (HU-13, AGRC-129), through the API and PostgreSQL.

They follow the "Done when" list in section 10 of the HU-13 design.
"""

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.knowledge import load_kb
from app.api.v1.dependencies import get_db_session
from app.db.models import (
    AssessmentSession,
    ControlResult,
    DecisionTraceRecord,
    EvidenceAnswerProposal,
    EvidenceControlLink,
    InterviewTurn,
    OrganizationMembership,
)
from app.db.session import get_engine
from app.main import app
from app.security.auth import get_current_user
from app.services import answer_proposals
from app.services.answer_proposals import proposal_text
from app.services.knowledge_bases import InvalidKnowledgeBase, load_knowledge_base
from tests.agent.helpers import KB_PATH
from tests.test_assessments_db import make_assessment, make_control, make_organization, make_user
from tests.test_evidence_db import store
from tests.test_expert_review_db import make_result

MFA = "All administrator accounts must use multi-factor authentication with an authenticator app."
MFA_POLICY = f"Cover page.\f1. Access Control\n{MFA}"
# A core term on its own scores 0.55, under the 0.65 a proposal needs.
WEAK_MFA = "The bank supports MFA."
QUESTIONS = {
    mapping.node_code: question.text
    for question in load_kb(KB_PATH).questions
    for mapping in question.mappings
}


@pytest.fixture
def db():
    """A session inside a transaction that is rolled back after each test, so nothing is left behind."""
    try:
        engine = get_engine()
        connection = engine.connect()
    except (OSError, SQLAlchemyError, RuntimeError):
        pytest.skip("PostgreSQL is unavailable for integration tests.")
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    transaction.rollback()
    connection.close()


def member(db, organization, role, status="active"):
    user = make_user(db)
    db.add(OrganizationMembership(organization_id=organization.id, user_id=user.id, role=role, status=status))
    db.commit()
    return user


def document(db, organization, text, name="mfa-policy.pdf", **changes):
    return store(db, organization, content=text.encode(), original_filename=name, **changes)


def ask(db, setup, text, question_id=None):
    """The agent asks a question in a new interview session of the assessment."""
    session = AssessmentSession(
        organization_id=setup.organization.id,
        assessment_id=setup.assessment.id,
        session_type="kickoff",
    )
    db.add(session)
    db.flush()
    db.add(
        InterviewTurn(
            organization_id=setup.organization.id,
            session_id=session.id,
            sequence_no=1,
            speaker="agent",
            turn_type="question",
            question_id=question_id,
            content=text,
        )
    )
    db.commit()


@pytest.fixture
def setup(db):
    organization = make_organization(db)
    assessment = make_assessment(db, organization)
    mfa = make_control(db, organization, assessment, control_code="PR.AA-03")
    review = make_control(db, organization, assessment, control_code="PR.AA-05", control_title="Access is reviewed")
    return SimpleNamespace(
        organization=organization,
        assessment=assessment,
        mfa=mfa,
        review=review,
        representative=member(db, organization, "representative"),
        consultant=member(db, organization, "consultant"),
        url=f"/api/v1/organizations/{organization.id}/assessments/{assessment.id}/answer-proposals",
    )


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


def generate(api, setup):
    response = api(setup.representative).post(f"{setup.url}:generate")
    assert response.status_code == 200, response.text
    return response.json()


def decide(api, setup, proposal, action, user=None, **body):
    return api(user or setup.representative).post(
        f"{setup.url}/{proposal['id']}/decision", json={"action": action, **body}
    )


# --- Proposals ------------------------------------------------------------------------------


def test_a_relevant_passage_gives_an_unverified_proposal_with_its_source(api, setup, db):
    evidence = document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)

    [proposal] = generate(api, setup)

    assert proposal["control_code"] == "PR.AA-03"
    assert proposal["assessment_control_id"] == str(setup.mfa.id)
    assert proposal["evidence_file_id"] == str(evidence.id)
    assert proposal["reference"] == f"document_span:{evidence.id}#page=2"
    assert proposal["locator"]["page"] == 2
    assert proposal["locator"]["section"] == "1. Access Control"
    start, end = proposal["locator"]["char_start"], proposal["locator"]["char_end"]
    assert MFA_POLICY[start:end] == proposal["excerpt"] == MFA
    assert proposal["proposed_text"] == f'Our mfa-policy.pdf (p. 2) states: "{MFA}"'
    assert proposal["match_confidence"] == 0.75
    assert proposal["evidence_nature"] == "intent"
    assert proposal["verification"] == "not_verified"
    assert proposal["state"] == "proposed"


def test_the_text_leaves_out_an_unknown_page():
    assert proposal_text("policy.docx", None, "We use MFA.") == 'Our policy.docx states: "We use MFA."'


def test_nothing_is_attributed_to_the_representative_before_they_decide(api, setup, db):
    document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)

    [proposal] = generate(api, setup)

    assert proposal["final_text"] is None
    assert proposal["decided_by_user_id"] is None
    assert proposal["decided_at"] is None
    for model in (ControlResult, EvidenceControlLink):
        assert db.query(model).filter_by(assessment_id=setup.assessment.id).count() == 0
    assert db.query(InterviewTurn).filter_by(organization_id=setup.organization.id).count() == 0


def test_a_weak_or_missing_passage_leaves_the_control_unanswered(api, setup, db):
    document(db, setup.organization, WEAK_MFA, name="weak.txt")
    document(db, setup.organization, "The cafeteria opens at eight.", name="cafeteria.txt")

    assert generate(api, setup) == []


def test_generating_again_adds_no_proposal_and_no_trace(api, setup, db):
    document(db, setup.organization, MFA_POLICY)

    first = generate(api, setup)

    assert generate(api, setup) == first
    assert api(setup.consultant).get(setup.url).json() == first
    assert db.query(EvidenceAnswerProposal).filter_by(assessment_id=setup.assessment.id).count() == 1
    assert db.query(DecisionTraceRecord).filter_by(assessment_id=setup.assessment.id).count() == 1


def test_each_proposal_is_traced_to_its_passage(api, setup, db):
    evidence = document(db, setup.organization, MFA_POLICY)

    [proposal] = generate(api, setup)

    trace = db.query(DecisionTraceRecord).filter_by(assessment_id=setup.assessment.id).one()
    assert trace.decision_type == "evidence_extracted"
    assert trace.evidence_nature == "intent"
    assert trace.control_ids == ["PR.AA-03"]
    assert trace.prompt_id == "rule:evidence-answer-proposal"
    assert trace.model_name is None
    assert trace.requires_human_review is True
    assert trace.output["proposal_id"] == proposal["id"]
    assert trace.sources == [
        {"type": "document_span", "ref": f"document_span:{evidence.id}#page=2", "excerpt": MFA}
    ]


def test_other_organizations_and_assessments_are_never_used(api, setup, db):
    other_assessment = make_assessment(db, setup.organization)
    document(db, setup.organization, MFA_POLICY, assessment_id=other_assessment.id)
    document(db, make_organization(db), MFA_POLICY)

    assert generate(api, setup) == []


# --- Only controls nobody has answered ------------------------------------------------------


@pytest.mark.parametrize("prefix", ["", "Thank you. Let's move on to the next question.\n\n"])
def test_a_control_the_interview_has_asked_about_gets_no_proposal(api, setup, db, prefix):
    document(db, setup.organization, MFA_POLICY)
    ask(db, setup, prefix + QUESTIONS["PR.AA-03"])

    assert generate(api, setup) == []


def test_a_question_about_another_control_does_not_block_the_proposal(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    ask(db, setup, QUESTIONS["PR.AA-05"])

    assert [item["control_code"] for item in generate(api, setup)] == ["PR.AA-03"]


UNIDENTIFIED = {
    "detail": "Some interview questions could not be identified, so no proposals were changed."
}


def test_an_unknown_question_is_refused_instead_of_guessed(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    ask(db, setup, "A question that is not in the knowledge base?")

    response = api(setup.representative).post(f"{setup.url}:generate")

    assert (response.status_code, response.json()) == (409, UNIDENTIFIED)
    assert api(setup.representative).get(setup.url).json() == []


def test_questions_are_identified_in_the_knowledge_base_version_of_the_assessment(api, setup, db):
    # PWD-01 is a csf-0.3 question about PR.AA-03 that the demo does not have (AGRC-172).
    password_question = load_knowledge_base("csf-0.3").get("PWD-01").text
    csf = make_assessment(db, setup.organization, kb_version="csf-0.3")
    make_control(db, setup.organization, csf, control_code="PR.AA-03")
    csf_setup = SimpleNamespace(
        organization=setup.organization,
        assessment=csf,
        representative=setup.representative,
        url=f"/api/v1/organizations/{setup.organization.id}/assessments/{csf.id}/answer-proposals",
    )
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, csf_setup)
    ask(db, setup, password_question)
    ask(db, csf_setup, password_question)

    demo_response = api(setup.representative).post(f"{setup.url}:generate")

    assert (demo_response.status_code, demo_response.json()) == (409, UNIDENTIFIED)
    # The csf-0.3 assessment knows the question, so its MFA control is no longer open.
    assert proposal["control_code"] == "PR.AA-03"
    assert [item["state"] for item in generate(api, csf_setup)] == ["superseded"]


def test_an_assessment_of_an_unregistered_version_gets_no_proposals(api, setup, db):
    unknown = make_assessment(db, setup.organization, kb_version="custom-9.9")
    url = f"/api/v1/organizations/{setup.organization.id}/assessments/{unknown.id}/answer-proposals"

    response = api(setup.representative).post(f"{url}:generate")

    assert (response.status_code, response.json()) == (
        409,
        {"detail": "The assessment's knowledge-base version is not configured."},
    )


def test_an_invalid_question_file_gives_no_proposals(api, setup, db, monkeypatch):
    def invalid(kb_version, override_path=None):
        raise InvalidKnowledgeBase("Knowledge base demo-0.2 maps to codes that are not NIST CSF 2.0 subcategories.")

    monkeypatch.setattr(answer_proposals, "load_knowledge_base", invalid)

    response = api(setup.representative).post(f"{setup.url}:generate")

    assert (response.status_code, response.json()) == (
        503,
        {"detail": "The assessment knowledge base is unavailable."},
    )


def test_existing_proposals_survive_an_unknown_question(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    before = generate(api, setup)
    ask(db, setup, "A question that is not in the knowledge base?")
    # A new document would add a proposal if the question were ignored.
    document(db, setup.organization, MFA_POLICY, name="second.pdf")

    generated = api(setup.representative).post(f"{setup.url}:generate")
    confirmed = decide(api, setup, before[0], "confirm")

    # Both give the real reason, and neither changes anything.
    assert (generated.status_code, generated.json()) == (409, UNIDENTIFIED)
    assert (confirmed.status_code, confirmed.json()) == (409, UNIDENTIFIED)
    assert api(setup.representative).get(setup.url).json() == before
    # Rejecting attributes no answer to anyone, so it needs no check and still works.
    assert decide(api, setup, before[0], "reject").status_code == 200


def test_a_control_with_a_result_or_out_of_scope_gets_no_proposal(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    make_result(
        db,
        setup.organization,
        setup.mfa,
        author_actor="aligo_consultant",
        author_user_id=setup.consultant.id,
        control_status="not_implemented",
        explanation="Consultant set it.",
    )
    assert generate(api, setup) == []

    setup.review.in_scope = False
    setup.review.scope_rationale = "Not assessed."
    db.commit()
    document(
        db,
        setup.organization,
        "Each system owner completes a quarterly access review.",
        name="review.txt",
    )
    assert generate(api, setup) == []


def test_an_open_proposal_is_superseded_when_it_no_longer_applies_and_returns_if_it_does(
    api, setup, db, monkeypatch
):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)

    monkeypatch.setattr(answer_proposals, "MIN_PROPOSAL_CONFIDENCE", 0.9)
    [superseded] = generate(api, setup)
    assert (superseded["id"], superseded["state"]) == (proposal["id"], "superseded")
    assert decide(api, setup, proposal, "confirm").status_code == 409

    monkeypatch.undo()
    [returned] = generate(api, setup)
    assert (returned["id"], returned["state"]) == (proposal["id"], "proposed")


# --- The representative's decision ----------------------------------------------------------


def test_confirming_keeps_the_proposed_text_and_records_who_decided(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)

    response = decide(api, setup, proposal, "confirm")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["state"] == "confirmed"
    assert body["final_text"] == proposal["proposed_text"]
    assert body["decided_by_user_id"] == str(setup.representative.id)
    assert body["decided_at"] is not None
    # Accepting it neither verifies the document nor sets a status.
    assert body["verification"] == "not_verified"
    assert db.query(ControlResult).filter_by(assessment_id=setup.assessment.id).count() == 0


def test_correcting_stores_the_representatives_own_words(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)

    body = decide(api, setup, proposal, "correct", text="  Only cloud administrators use MFA.  ").json()

    assert body["state"] == "corrected"
    assert body["final_text"] == "Only cloud administrators use MFA."
    assert body["proposed_text"] == proposal["proposed_text"]


def test_a_rejected_passage_is_not_proposed_again_but_another_one_can_be(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)

    body = decide(api, setup, proposal, "reject").json()
    assert (body["state"], body["final_text"]) == ("rejected", None)
    assert [item["state"] for item in generate(api, setup)] == ["rejected"]

    document(db, setup.organization, MFA_POLICY, name="second.pdf")
    states = {item["file_name"]: item["state"] for item in generate(api, setup)}
    assert states == {"mfa-policy.pdf": "rejected", "second.pdf": "proposed"}


def test_a_control_gets_only_one_accepted_answer(api, setup, db):
    document(db, setup.organization, MFA_POLICY, name="first.pdf")
    document(db, setup.organization, MFA_POLICY, name="second.pdf")
    first, second = generate(api, setup)

    assert decide(api, setup, first, "confirm").status_code == 200

    states = {item["id"]: item["state"] for item in generate(api, setup)}
    assert states == {first["id"]: "confirmed", second["id"]: "superseded"}
    assert decide(api, setup, second, "confirm").status_code == 409


def test_the_same_decision_can_be_retried_but_not_changed(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)
    other = member(db, setup.organization, "representative")
    first = decide(api, setup, proposal, "confirm")

    assert decide(api, setup, proposal, "confirm").json() == first.json()
    assert decide(api, setup, proposal, "reject").status_code == 409
    assert decide(api, setup, proposal, "confirm", user=other).status_code == 409


def test_a_proposal_cannot_be_accepted_after_the_interview_reaches_its_control(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)
    ask(db, setup, QUESTIONS["PR.AA-03"])

    assert decide(api, setup, proposal, "confirm").status_code == 409

    [current] = api(setup.representative).get(setup.url).json()
    assert (current["state"], current["final_text"]) == ("proposed", None)


@pytest.mark.parametrize(
    "body",
    [
        {"action": "correct"},
        {"action": "correct", "text": "   "},
        {"action": "correct", "text": "x" * 2001},
        {"action": "confirm", "text": "Something else."},
        {"action": "approve"},
    ],
)
def test_an_invalid_decision_is_refused(api, setup, db, body):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)

    response = api(setup.representative).post(f"{setup.url}/{proposal['id']}/decision", json=body)

    assert response.status_code == 422


def test_a_completed_assessment_accepts_no_proposals_or_decisions(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)
    setup.assessment.status = "completed"
    setup.assessment.completed_at = datetime.now(timezone.utc)
    db.commit()

    assert api(setup.representative).post(f"{setup.url}:generate").status_code == 409
    assert decide(api, setup, proposal, "confirm").status_code == 409
    assert api(setup.representative).get(setup.url).status_code == 200


# --- Access ---------------------------------------------------------------------------------


def test_only_a_representative_can_decide(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)
    administrator = member(db, setup.organization, "administrator")

    for user in (setup.consultant, administrator):
        assert api(user).get(setup.url).json() == [proposal]
        response = decide(api, setup, proposal, "confirm", user=user)
        assert response.status_code == 403
        assert "representative" in response.json()["detail"]
    assert api(setup.consultant).post(f"{setup.url}:generate").status_code == 200
    assert api(administrator).post(f"{setup.url}:generate").status_code == 403


def test_users_without_an_active_membership_get_404_and_no_content(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)
    outsider = member(db, make_organization(db), "representative")
    suspended = member(db, setup.organization, "representative", status="suspended")
    platform_admin = make_user(db)
    platform_admin.is_platform_admin = True
    db.commit()

    for user in (outsider, suspended, platform_admin):
        for response in (
            api(user).get(setup.url),
            api(user).post(f"{setup.url}:generate"),
            decide(api, setup, proposal, "confirm", user=user),
        ):
            assert response.status_code == 404
            assert response.json() == {"detail": "Assessment not found."}


def test_a_proposal_is_not_found_through_another_organization_or_assessment(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)
    other_organization = make_organization(db)
    foreign = make_assessment(db, other_organization)
    outsider = member(db, other_organization, "representative")
    sibling = make_assessment(db, setup.organization)

    for user, organization, assessment in (
        (outsider, other_organization, foreign),
        (outsider, other_organization, setup.assessment),
        (setup.representative, setup.organization, sibling),
    ):
        base = f"/api/v1/organizations/{organization.id}/assessments/{assessment.id}/answer-proposals"
        response = api(user).post(f"{base}/{proposal['id']}/decision", json={"action": "confirm"})
        assert response.status_code == 404
    unknown = api(setup.representative).post(f"{setup.url}/{uuid4()}/decision", json={"action": "reject"})
    assert unknown.status_code == 404


# --- The database itself --------------------------------------------------------------------


def copy_of(row, **changes):
    values = {
        column.name: getattr(row, column.name)
        for column in EvidenceAnswerProposal.__table__.columns
        if column.name not in ("id", "created_at")
    }
    return EvidenceAnswerProposal(**{**values, **changes})


@pytest.mark.parametrize("change", ["update", "delete"])
def test_the_database_refuses_to_change_or_delete_a_decided_proposal(api, setup, db, change):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)
    assert decide(api, setup, proposal, "reject").status_code == 200
    rows = db.query(EvidenceAnswerProposal).filter_by(assessment_id=setup.assessment.id)

    with pytest.raises(DBAPIError, match="cannot be changed"), db.begin_nested():
        if change == "update":
            rows.update({"excerpt": "Changed."})
        else:
            rows.delete()


def test_the_database_refuses_duplicates_a_second_answer_and_other_tenants(api, setup, db):
    document(db, setup.organization, MFA_POLICY)
    [proposal] = generate(api, setup)
    assert decide(api, setup, proposal, "confirm").status_code == 200
    row = db.query(EvidenceAnswerProposal).filter_by(assessment_id=setup.assessment.id).one()
    foreign_file = document(db, make_organization(db), MFA_POLICY)
    undecided = {"state": "proposed", "final_text": None, "decided_by_user_id": None, "decided_at": None}

    for changes, constraint in (
        (undecided, "control_passage"),
        ({"passage_key": "b" * 64}, "one_accepted"),
        ({**undecided, "passage_key": "b" * 64, "evidence_file_id": foreign_file.id}, "evidence_same_org"),
        ({**undecided, "passage_key": "b" * 64, "final_text": "Not decided."}, "final_text"),
    ):
        with pytest.raises(IntegrityError, match=constraint), db.begin_nested():
            db.add(copy_of(row, **changes))
            db.flush()
