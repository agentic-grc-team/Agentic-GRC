"""AGRC-227: a proposal decided while an interview turn runs.

A turn loads the accepted document answers when it starts and may ask the next question after a
model call. A proposal for that question's control accepted in between would never be shown or
cited. The decision has to wait for the turn, and then it sees that the question was asked.

These tests commit, so they run only on a throwaway database, like the other concurrency tests.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.llm import FakeLLM
from app.agent.schemas import AnswerCategory, AnswerInterpretation, Intent
from app.api.v1.dependencies import get_db_session
from app.core.config import get_settings
from app.db.models import EvidenceAnswerProposal
from app.db.session import get_engine
from app.main import app
from app.schemas.answer_proposals import AnswerProposalDecision
from app.security import auth as auth_module
from app.security.supabase import SupabaseIdentity
from app.services.answer_proposals import ProposalConflictError, decide_proposal
from app.services.langgraph_checkpointer import (
    initialize_interview_checkpointer,
    open_interview_checkpointer,
)
from tests.test_assessments_db import make_control
from tests.test_evidence_db import store
from tests.test_expert_review_db import make_assessment_context

AUTH = {"Authorization": "Bearer synthetic-test-token"}
PASSAGE = "Access to the core banking system is reviewed every quarter by the IT manager."


@pytest.fixture
def engine():
    settings = get_settings()
    on_local_test_db = (
        settings.db_host == "127.0.0.1" and settings.db_port == 55432 and settings.db_name == "agentic_grc_test"
    )
    if not on_local_test_db and os.getenv("AGRC_COMMITTING_DB_TESTS") != "1":
        pytest.skip("Requires a throwaway test database (set AGRC_COMMITTING_DB_TESTS=1).")
    try:
        engine = get_engine()
        with engine.connect():
            pass
    except (OSError, SQLAlchemyError, RuntimeError):
        pytest.skip("PostgreSQL is unavailable for the concurrency tests.")
    initialize_interview_checkpointer()
    return engine


def committing_sessions(engine):
    def get_session():
        session = Session(engine)
        try:
            yield session
        finally:
            session.close()

    return get_session


@pytest.fixture
def setting(engine, monkeypatch):
    """Two in-scope controls, the first question asked, and an open proposal for the second control.

    The model holds the next interpretation until the test releases it, so the test can act while
    the turn is running.
    """
    with Session(engine) as setup:
        organization, user, assessment, _first = make_assessment_context(setup)
        second = make_control(setup, organization, assessment, control_code="PR.AA-05", in_scope=True)
        make_control(setup, organization, assessment, control_code="PR.AA-01", in_scope=False, scope_rationale="Out.")
        evidence = store(setup, organization, original_filename="access-review.txt", assessment_id=assessment.id)
        proposal = EvidenceAnswerProposal(
            id=uuid.uuid4(),
            organization_id=organization.id,
            assessment_id=assessment.id,
            assessment_control_id=second.id,
            evidence_file_id=evidence.id,
            locator={"page": None, "section": None, "char_start": 0, "char_end": len(PASSAGE)},
            excerpt=PASSAGE,
            passage_key="b" * 64,
            proposed_text=f'Our access-review.txt states: "{PASSAGE}"',
            match_confidence=0.75,
            matcher_version="test",
            prompt_id="rule:evidence-answer-proposal",
            prompt_version="0.1",
            state="proposed",
        )
        setup.add(proposal)
        setup.commit()
        ids = {
            "organization": organization.id,
            "assessment": assessment.id,
            "user": user.id,
            "proposal": proposal.id,
        }
        email = user.email

    in_model = threading.Event()
    release = threading.Event()

    def interpret(_user_prompt):
        in_model.set()
        assert release.wait(timeout=20), "the test never released the model"
        return AnswerInterpretation(
            intent=Intent.answer,
            category=AnswerCategory.no,
            summary="The control is not implemented.",
            rationale="The participant says the control is not in place.",
            confidence=0.92,
            key_quote="No, never",
        )

    fake_llm = FakeLLM({"interpret_answer": interpret})
    monkeypatch.setattr("app.agent.llm.OllamaLLM", lambda *_args, **_kwargs: fake_llm)
    monkeypatch.setattr(
        auth_module,
        "get_verified_identity",
        lambda token, _settings: SupabaseIdentity(
            id=ids["user"], email=email, email_verified=(token == "synthetic-test-token")
        ),
    )
    saved_overrides = dict(app.dependency_overrides)
    app.dependency_overrides.pop(auth_module.get_current_user, None)
    # Some test modules replace the database dependency when they are imported.
    app.dependency_overrides[get_db_session] = committing_sessions(engine)

    body = None
    try:
        client = TestClient(app)
        base = f"/api/v1/organizations/{ids['organization']}/assessments/{ids['assessment']}/interview"
        opened = client.post(base, headers=AUTH, json={"session_type": "kickoff"})
        assert opened.status_code == 201, opened.text
        body = opened.json()
        yield client, base, body, ids, in_model, release
    finally:
        release.set()
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved_overrides)
        if body is not None:
            with open_interview_checkpointer() as checkpointer:
                checkpointer.delete_thread(body["session"]["id"])


def answer_first_question(client, base, body):
    question = body["turns"][0]
    return client.post(
        f"{base}/turns",
        headers=AUTH,
        json={
            "session_id": body["session"]["id"],
            "content": "No, never",
            "question_id": question["question_id"],
            "replies_to_turn_id": question["id"],
            "client_request_id": str(uuid.uuid4()),
        },
    )


def decide(engine, ids, action="confirm"):
    with Session(engine) as session:
        session.execute(text("SET LOCAL lock_timeout = '20s'"))
        try:
            decide_proposal(
                session,
                ids["organization"],
                ids["assessment"],
                ids["proposal"],
                ids["user"],
                AnswerProposalDecision(action=action),
            )
            return "accepted"
        except ProposalConflictError:
            session.rollback()
            return "refused"


def stored_state(engine, proposal_id):
    with Session(engine) as session:
        return session.scalar(select(EvidenceAnswerProposal.state).where(EvidenceAnswerProposal.id == proposal_id))


def test_a_decision_during_a_turn_waits_and_then_sees_the_question_the_turn_asked(engine, setting):
    client, base, body, ids, in_model, release = setting

    with ThreadPoolExecutor(max_workers=2) as pool:
        turn = pool.submit(answer_first_question, client, base, body)
        assert in_model.wait(timeout=20), "the turn never reached the model"

        decision = pool.submit(decide, engine, ids)
        time.sleep(1)
        # Before AGRC-227 the decision was accepted here, while the turn was still running.
        assert not decision.done(), "the decision did not wait for the running turn"

        release.set()
        answered = turn.result(timeout=30)
        outcome = decision.result(timeout=30)

    assert answered.status_code == 201, answered.text
    next_question = answered.json()["agent_turns"][-1]
    assert next_question["turn_type"] == "question"
    assert PASSAGE not in next_question["content"]
    # The turn asked the second control's question without the document, so the document can no
    # longer answer it: the decision is refused and the proposal stays as it was.
    assert outcome == "refused"
    assert stored_state(engine, ids["proposal"]) == "proposed"


def test_a_rejection_during_a_turn_is_kept_after_the_turn(engine, setting):
    client, base, body, ids, in_model, release = setting

    with ThreadPoolExecutor(max_workers=2) as pool:
        turn = pool.submit(answer_first_question, client, base, body)
        assert in_model.wait(timeout=20), "the turn never reached the model"
        decision = pool.submit(decide, engine, ids, "reject")
        time.sleep(1)
        release.set()
        assert turn.result(timeout=30).status_code == 201
        # A rejection adds no answer, so the question the turn asked does not stop it.
        assert decision.result(timeout=30) == "accepted"

    assert stored_state(engine, ids["proposal"]) == "rejected"


def test_a_turn_that_starts_after_a_decision_shows_the_accepted_answer(engine, setting):
    client, base, body, ids, _in_model, release = setting

    assert decide(engine, ids) == "accepted"
    release.set()
    answered = answer_first_question(client, base, body)

    assert answered.status_code == 201, answered.text
    next_question = answered.json()["agent_turns"][-1]
    assert f'access-review.txt says: "{PASSAGE}"' in next_question["content"]
    assert stored_state(engine, ids["proposal"]) == "confirmed"


def add_rival_proposal(engine, ids):
    """A second open proposal for the same control, from another passage of the file."""
    with Session(engine) as session:
        first = session.get(EvidenceAnswerProposal, ids["proposal"])
        rival = EvidenceAnswerProposal(
            id=uuid.uuid4(),
            organization_id=first.organization_id,
            assessment_id=first.assessment_id,
            assessment_control_id=first.assessment_control_id,
            evidence_file_id=first.evidence_file_id,
            locator={**first.locator, "char_start": 100, "char_end": 140},
            excerpt="User access is removed when it is no longer needed.",
            passage_key="c" * 64,
            proposed_text='Our access-review.txt states: "User access is removed when it is no longer needed."',
            match_confidence=0.7,
            matcher_version="test",
            prompt_id="rule:evidence-answer-proposal",
            prompt_version="0.1",
            state="proposed",
        )
        session.add(rival)
        session.commit()
        return rival.id


@pytest.mark.parametrize("same_proposal", [False, True], ids=["two-proposals", "same-proposal-twice"])
def test_simultaneous_decisions_leave_one_accepted_answer(engine, setting, same_proposal):
    _client, _base, _body, ids, _in_model, _release = setting
    targets = [ids["proposal"], ids["proposal"] if same_proposal else add_rival_proposal(engine, ids)]
    barrier = threading.Barrier(2)

    def confirm(proposal_id):
        barrier.wait(timeout=10)
        return decide(engine, {**ids, "proposal": proposal_id})

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = [future.result(timeout=30) for future in [pool.submit(confirm, t) for t in targets]]

    with Session(engine) as session:
        states = list(
            session.scalars(
                select(EvidenceAnswerProposal.state).where(EvidenceAnswerProposal.assessment_id == ids["assessment"])
            )
        )
    if same_proposal:
        # The same decision sent twice is a retry: both calls get the stored decision.
        assert outcomes == ["accepted", "accepted"]
        assert states == ["confirmed"]
    else:
        assert sorted(outcomes) == ["accepted", "refused"]
        assert sorted(states) == ["confirmed", "superseded"]
