"""A csf-0.3 assessment through the interview API (AGRC-172), against the testing PostgreSQL database.

The assessment is started the way the API starts it, so it has the 22 controls of the MVP scope. The
interview asks the csf-0.3 questions, one answer drafts a result for every subcategory its question
maps to, and a later answer to the same subcategory is combined with the earlier one.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent import aggregation
from app.agent.llm import FakeLLM
from app.agent.schemas import AnswerCategory, AnswerInterpretation, Intent
from app.api.v1.dependencies import get_db_session
from app.db.models import (
    AssessmentControl,
    ControlResult,
    DecisionTraceRecord,
    Organization,
    OrganizationMembership,
)
from app.db.session import get_engine
from app.main import app
from app.schemas.assessments import AssessmentCreate
from app.security import auth as auth_module
from app.security.supabase import SupabaseIdentity
from app.services.assessment_scope import CSF_SUBCATEGORY_TITLES, KB_SCOPES
from app.services.assessments import start_assessment
from app.services.knowledge_bases import InvalidKnowledgeBase, load_knowledge_base
from app.services.langgraph_checkpointer import (
    initialize_interview_checkpointer,
    open_interview_checkpointer,
)
from tests.test_assessments_db import make_assessment, make_control, make_organization, make_user

AUTH = {"Authorization": "Bearer synthetic-test-token"}
CSF = load_knowledge_base("csf-0.3")


@pytest.fixture
def csf_interview(monkeypatch):
    """A consultant's csf-0.3 assessment in a rolled-back transaction, with a model that hears "no"."""
    try:
        connection = get_engine().connect()
    except (OSError, SQLAlchemyError, RuntimeError):
        pytest.skip("PostgreSQL is unavailable for interview API integration tests.")

    initialize_interview_checkpointer()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    organization = make_organization(db)
    user = make_user(db)
    db.add(
        OrganizationMembership(
            organization_id=organization.id, user_id=user.id, role="consultant", status="active"
        )
    )
    db.commit()
    assessment = start_assessment(
        db, organization.id, user.id, AssessmentCreate(title="MVP scope", kb_version="csf-0.3")
    )

    fake_llm = FakeLLM(
        {
            "interpret_answer": lambda _user: AnswerInterpretation(
                intent=Intent.answer,
                category=AnswerCategory.no,
                summary="The control is not implemented.",
                rationale="The participant says the control is not in place.",
                confidence=0.92,
                key_quote="No, never",
            )
        }
    )
    monkeypatch.setattr("app.agent.llm.OllamaLLM", lambda *_args, **_kwargs: fake_llm)
    monkeypatch.setattr(
        auth_module,
        "get_verified_identity",
        lambda token, _settings: SupabaseIdentity(
            id=user.id, email=user.email, email_verified=(token == "synthetic-test-token")
        ),
    )

    saved_overrides = dict(app.dependency_overrides)
    app.dependency_overrides.pop(auth_module.get_current_user, None)
    app.dependency_overrides[get_db_session] = lambda: db
    thread_ids: list[uuid.UUID] = []
    base = f"/api/v1/organizations/{organization.id}/assessments/{assessment.id}/interview"
    try:
        yield TestClient(app), base, assessment, thread_ids, db
    finally:
        try:
            if thread_ids:
                with open_interview_checkpointer() as checkpointer:
                    for thread_id in thread_ids:
                        checkpointer.delete_thread(str(thread_id))
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(saved_overrides)
            db.close()
            transaction.rollback()
            connection.close()


def answer(client, base, session_id, question_turn, content="No, never"):
    response = client.post(
        f"{base}/turns",
        headers=AUTH,
        json={
            "session_id": session_id,
            "content": content,
            "question_id": question_turn["question_id"],
            "replies_to_turn_id": question_turn["id"],
            "client_request_id": str(uuid.uuid4()),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def next_question(receipt):
    return next(turn for turn in receipt["agent_turns"] if turn["turn_type"] == "question")


def drafts_by_code(receipt):
    return {draft["control_code"]: draft for draft in receipt["draft_results"]}


def test_a_csf_0_3_interview_covers_the_mvp_scope_and_starts_with_its_first_question(csf_interview):
    client, base, assessment, thread_ids, _db = csf_interview

    opened = client.post(base, headers=AUTH, json={"session_type": "kickoff"})

    assert opened.status_code == 201, opened.text
    body = opened.json()
    thread_ids.append(uuid.UUID(body["session"]["id"]))
    assert body["kb_version"] == "csf-0.3"
    assert {control["code"]: control["title"] for control in body["in_scope_controls"]} == {
        code: CSF_SUBCATEGORY_TITLES[code] for code in KB_SCOPES["csf-0.3"]
    }
    assert [turn["turn_type"] for turn in body["turns"]] == ["question"]
    assert body["turns"][0]["content"] == CSF.questions[0].text
    assert body["progress"]["total"] == len(CSF.questions)
    assert body["progress"]["completed"] == 0
    assert body["progress"]["percentage"] == 0
    assert [item["code"] for item in body["progress"]["questions"]] == [
        question.code for question in CSF.questions
    ]


def test_one_answer_drafts_every_subcategory_its_question_maps_to(csf_interview):
    client, base, _assessment, thread_ids, _db = csf_interview
    opened = client.post(base, headers=AUTH, json={"session_type": "kickoff"}).json()
    session_id = opened["session"]["id"]
    thread_ids.append(uuid.UUID(session_id))
    first = CSF.questions[0]

    receipt = answer(client, base, session_id, opened["turns"][0])

    drafts = drafts_by_code(receipt)
    assert set(drafts) == {mapping.node_code for mapping in first.mappings}
    assert {draft["status"] for draft in drafts.values()} == {"not_implemented"}
    # One question closes with one decision, recorded once for all of its subcategories.
    assert len({draft["trace_id"] for draft in drafts.values()}) == 1
    assert next_question(receipt)["content"].endswith(CSF.questions[1].text)
    assert receipt["progress"]["completed"] == 1
    assert receipt["progress"]["remaining"] == len(CSF.questions) - 1
    assert [item["code"] for item in receipt["progress"]["questions"] if item["completed"]] == [first.code]
    restored = client.get(base, headers=AUTH, params={"session_id": session_id})
    assert restored.status_code == 200
    assert restored.json()["progress"] == receipt["progress"]


def test_a_later_answer_to_the_same_subcategory_is_combined_with_the_earlier_one(csf_interview):
    client, base, assessment, thread_ids, db = csf_interview
    opened = client.post(base, headers=AUTH, json={"session_type": "kickoff"}).json()
    session_id = opened["session"]["id"]
    thread_ids.append(uuid.UUID(session_id))
    first, second = CSF.questions[0], CSF.questions[1]
    shared = sorted(
        {mapping.node_code for mapping in first.mappings} & {mapping.node_code for mapping in second.mappings}
    )
    only_first = sorted(
        {mapping.node_code for mapping in first.mappings} - {mapping.node_code for mapping in second.mappings}
    )
    assert shared and only_first  # the scenario needs both kinds of subcategory

    first_receipt = answer(client, base, session_id, opened["turns"][0])
    second_receipt = answer(client, base, session_id, next_question(first_receipt))
    assert first_receipt["progress"]["completed"] == 1
    assert second_receipt["progress"]["completed"] == 2

    before, after = drafts_by_code(first_receipt), drafts_by_code(second_receipt)
    for code in only_first:
        assert after[code]["trace_id"] == before[code]["trace_id"]
    for code in shared:
        combined = after[code]
        assert combined["trace_id"] != before[code]["trace_id"]
        assert combined["status"] == "not_implemented"
        assert combined["requires_human_review"] is False
        assert (
            f"Combined the answers to {first.code} (not implemented) and {second.code} (not implemented). "
            "They agree: not implemented."
        ) in combined["explanation"]

        trace = db.get(DecisionTraceRecord, uuid.UUID(combined["trace_id"]))
        assert trace.prompt_id == aggregation.RULE_ID
        assert trace.kb_version == "csf-0.3"
        assert [item["question_code"] for item in trace.output["combined_from"]] == [first.code, second.code]
        # Both answers are cited: the earlier answer's turn and this one's.
        assert len([source for source in trace.sources if source["type"] == "interview_turn"]) == 2

        control = db.scalar(
            select(AssessmentControl).where(
                AssessmentControl.assessment_id == assessment.id, AssessmentControl.control_code == code
            )
        )
        versions = list(
            db.scalars(
                select(ControlResult)
                .where(ControlResult.assessment_control_id == control.id)
                .order_by(ControlResult.version_no)
            )
        )
        assert [version.version_no for version in versions] == [1, 2]
        assert versions[1].based_on_result_id == versions[0].id
        assert str(versions[1].trace_id) == combined["trace_id"]


def test_an_assessment_of_an_unregistered_version_cannot_start_an_interview(csf_interview):
    client, _base, assessment, _thread_ids, db = csf_interview
    organization = db.get(Organization, assessment.organization_id)
    unknown = make_assessment(db, organization, kb_version="custom-9.9")
    make_control(db, organization, unknown, control_code="PR.AA-03")

    response = client.post(
        f"/api/v1/organizations/{organization.id}/assessments/{unknown.id}/interview",
        headers=AUTH,
        json={"session_type": "kickoff"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "The assessment knowledge-base version is not configured for the interview agent."
    )


def test_an_invalid_question_file_stops_the_interview_with_503(csf_interview, monkeypatch):
    client, base, _assessment, _thread_ids, _db = csf_interview

    def invalid(kb_version, override_path=None):
        raise InvalidKnowledgeBase("Knowledge base csf-0.3 maps to codes that are not NIST CSF 2.0 subcategories.")

    monkeypatch.setattr("app.services.interview_agent.load_knowledge_base", invalid)

    response = client.post(base, headers=AUTH, json={"session_type": "kickoff"})

    assert response.status_code == 503
    assert response.json()["detail"] == "The assessment knowledge base is unavailable."


def test_progress_does_not_count_another_assessment_in_the_same_organization(csf_interview):
    client, base, assessment, thread_ids, db = csf_interview
    other = start_assessment(
        db,
        assessment.organization_id,
        assessment.created_by_user_id,
        AssessmentCreate(title="Second MVP assessment", kb_version="csf-0.3"),
    )
    other_base = (
        f"/api/v1/organizations/{assessment.organization_id}/assessments/{other.id}/interview"
    )
    opened = client.post(other_base, headers=AUTH, json={"session_type": "kickoff"})
    assert opened.status_code == 201, opened.text
    session_id = opened.json()["session"]["id"]
    thread_ids.append(uuid.UUID(session_id))
    receipt = answer(client, other_base, session_id, opened.json()["turns"][0])
    assert receipt["progress"]["completed"] == 1

    original = client.get(base, headers=AUTH)
    assert original.status_code == 200, original.text
    assert original.json()["progress"]["completed"] == 0
    assert original.json()["progress"]["total"] == len(CSF.questions)


@pytest.mark.parametrize("scope", ["both", "one", "none"])
def test_upload_to_multi_control_evidence_request(csf_interview, monkeypatch, tmp_path, scope):
    """ACC-01 requests one file for PR.AA-01 and PR.AA-02, as in the live regression."""
    from app.api.v1.endpoints import evidence as endpoint
    from app.agent.schemas import Specificity
    from app.db.models import EvidenceControlLink, EvidenceFile
    from app.services.evidence_links import resolve_requested_evidence_controls

    client, base, assessment, thread_ids, db = csf_interview
    monkeypatch.setattr(endpoint, "UPLOAD_DIR", str(tmp_path))
    interpretation = AnswerInterpretation(
        intent=Intent.answer, category=AnswerCategory.yes,
        specificity=Specificity.detailed, mentions_scope=True, mentions_evidence=True,
        summary="All employee and contractor accounts require an approved onboarding ticket and HR identity check.",
        key_quote="An approved ticket is available.", rationale="Scope and evidence are described.",
        confidence=0.95,
    )
    model = FakeLLM({"interpret_answer": lambda _user: interpretation})
    monkeypatch.setattr("app.agent.llm.OllamaLLM", lambda *_args, **_kwargs: model)

    opened = client.post(base, headers=AUTH, json={"session_type": "kickoff"}).json()
    session_id = opened["session"]["id"]
    thread_ids.append(uuid.UUID(session_id))
    receipt = answer(
        client, base, session_id, opened["turns"][0],
        "All employee and contractor accounts require manager approval and HR identity confirmation. "
        "An approved onboarding ticket and procedure are available.",
    )
    request = next(turn for turn in receipt["agent_turns"] if turn["turn_type"] == "evidence_request")
    expected = {"PR.AA-01", "PR.AA-02"}
    controls = list(db.scalars(select(AssessmentControl).where(
        AssessmentControl.assessment_id == assessment.id,
        AssessmentControl.control_code.in_(expected),
    )))
    assert len(controls) == 2
    if scope != "both":
        for control in controls:
            if scope == "none" or control.control_code == "PR.AA-02":
                control.in_scope = False
                control.scope_rationale = "Excluded for the synthetic upload scope test."
        db.commit()
        expected = {"PR.AA-01"} if scope == "one" else set()

    args = (assessment.organization_id, assessment.id, uuid.UUID(request["id"]))
    resolved = resolve_requested_evidence_controls(db, *args)
    assert {control.control_code for control in resolved} == expected
    # The same request never resolves controls outside its organization or assessment.
    assert resolve_requested_evidence_controls(db, uuid.uuid4(), args[1], args[2]) == []
    assert resolve_requested_evidence_controls(db, args[0], uuid.uuid4(), args[2]) == []
    assert resolve_requested_evidence_controls(db, args[0], args[1], uuid.uuid4()) == []

    uploaded = client.post(
        "/api/v1/evidence/", headers=AUTH,
        data={
            "organization_id": str(assessment.organization_id),
            "assessment_id": str(assessment.id),
            "interview_session_id": session_id,
            "evidence_request_turn_id": request["id"],
        },
        files={"file": ("onboarding.txt", b"Synthetic onboarding ticket. Manager approved and HR identity confirmed.", "text/plain")},
    )
    files = list(db.scalars(select(EvidenceFile).where(EvidenceFile.assessment_id == assessment.id)))
    if not expected:
        assert uploaded.status_code == 409, uploaded.text
        assert files == []
        assert list(tmp_path.iterdir()) == []
        return

    assert uploaded.status_code == 200, uploaded.text
    assert len(files) == 1
    links = list(db.scalars(select(EvidenceControlLink).where(
        EvidenceControlLink.assessment_id == assessment.id,
        EvidenceControlLink.evidence_file_id == files[0].id,
    )))
    assert {link.assessment_control_id for link in links} == {
        control.id for control in controls if control.control_code in expected
    }
    assert all(link.verified_at is None and link.verified_by_user_id is None for link in links)
    assert len(list(tmp_path.iterdir())) == 1
