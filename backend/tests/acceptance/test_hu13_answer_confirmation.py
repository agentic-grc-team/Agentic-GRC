"""AGRC-131: proposal decisions through the API into the D2 interview."""

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.db.models import ControlResult, DecisionTraceRecord, OrganizationMembership
from tests.test_evidence_db import store
from tests.test_interviews_e2e import interview_api  # noqa: F401

POLICY = (
    "All administrator accounts must use multi-factor authentication "
    "with an authenticator app."
)
CORRECTION = "Only cloud administrators use MFA. Remote access is not covered."
AUTH = {"Authorization": "Bearer synthetic-test-token"}


@pytest.fixture
def case(interview_api):  # noqa: F811
    client, org, user, assessment, control, threads, llm, db = interview_api
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == org.id,
            OrganizationMembership.user_id == user.id,
        )
    )
    membership.role = "representative"
    db.commit()
    evidence = store(
        db,
        org,
        content=POLICY.encode(),
        original_filename="hu13-policy.txt",
        assessment_id=assessment.id,
        uploaded_by_user_id=user.id,
    )
    base = f"/api/v1/organizations/{org.id}/assessments/{assessment.id}"
    return SimpleNamespace(
        client=client,
        org=org,
        user=user,
        assessment=assessment,
        control=control,
        threads=threads,
        llm=llm,
        db=db,
        evidence=evidence,
        base=base,
    )


def generate(case):
    response = case.client.post(
        f"{case.base}/answer-proposals:generate",
        headers=AUTH,
    )
    assert response.status_code == 200, response.text
    proposals = response.json()
    assert len(proposals) == 1, proposals
    proposal = proposals[0]
    assert proposal["control_code"] == "PR.AA-03"
    assert proposal["state"] == "proposed"
    assert proposal["verification"] == "not_verified"
    assert proposal["excerpt"] == POLICY
    assert proposal["final_text"] is None

    repeated = case.client.post(
        f"{case.base}/answer-proposals:generate",
        headers=AUTH,
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json() == proposals
    return proposal


def decide(case, proposal, action):
    payload = {"action": action}
    if action == "correct":
        payload["text"] = CORRECTION
    response = case.client.post(
        f"{case.base}/answer-proposals/{proposal['id']}/decision",
        headers=AUTH,
        json=payload,
    )
    assert response.status_code == 200, response.text
    decision = response.json()
    assert decision["decided_by_user_id"] == str(case.user.id)
    assert decision["decided_at"]
    assert decision["verification"] == "not_verified"

    listed = case.client.get(f"{case.base}/answer-proposals", headers=AUTH)
    assert listed.status_code == 200, listed.text
    assert listed.json() == [decision]
    assert (
        case.db.scalar(
            select(ControlResult).where(
                ControlResult.assessment_id == case.assessment.id,
            )
        )
        is None
    )
    return decision


def interview_result(case, accepted_text=None):
    opened = case.client.post(
        f"{case.base}/interview",
        headers=AUTH,
        json={"session_type": "kickoff"},
    )
    assert opened.status_code == 201, opened.text
    body = opened.json()
    session_id = body["session"]["id"]
    case.threads.append(UUID(session_id))
    question = body["turns"][0]
    if accepted_text is None:
        assert "already confirmed" not in question["content"]
        assert "hu13-policy.txt" not in question["content"]
    else:
        assert "hu13-policy.txt" in question["content"]
        if accepted_text == CORRECTION:
            assert CORRECTION in question["content"]
            assert "own words" in question["content"]
        else:
            assert POLICY in question["content"]
            assert "hu13-policy.txt says:" in question["content"]

    response = case.client.post(
        f"{case.base}/interview/turns",
        headers=AUTH,
        json={
            "session_id": session_id,
            "content": "No, never",
            "question_id": question["question_id"],
            "replies_to_turn_id": question["id"],
            "client_request_id": str(uuid4()),
        },
    )
    assert response.status_code == 201, response.text
    receipt = response.json()
    draft = next(
        item
        for item in receipt["draft_results"]
        if item["assessment_control_id"] == str(case.control.id)
    )
    assert draft["status"] == "not_implemented"
    prompt = next(
        text for prompt_id, text in case.llm.calls if prompt_id == "interpret_answer"
    )
    # Accepted documents must never influence the model directly.
    assert "(Confirmed from our documents)" not in prompt
    assert POLICY not in prompt
    assert CORRECTION not in prompt
    assert "hu13-policy.txt" not in prompt
    assert "Participant: No, never" in prompt

    if accepted_text is not None:
        assert draft["requires_human_review"] is True

    restored = case.client.get(
        f"{case.base}/interview",
        headers=AUTH,
        params={"session_id": session_id},
    )
    assert restored.status_code == 200, restored.text
    participant_turns = [
        turn for turn in restored.json()["turns"] if turn["speaker"] == "participant"
    ]
    assert [turn["content"] for turn in participant_turns] == ["No, never"]

    trace = case.db.get(DecisionTraceRecord, UUID(draft["trace_id"]))
    assert trace is not None
    return trace


def test_hu13_ac1_confirmed_answer_keeps_source_reference(case):
    """Given a proposal, when confirmed, then its answer and source are retained."""
    proposal = generate(case)
    decision = decide(case, proposal, "confirm")
    assert decision["state"] == "confirmed"
    assert decision["final_text"] == proposal["proposed_text"]
    trace = interview_result(case, decision["final_text"])
    sources = [source for source in trace.sources if source["type"] == "document_span"]
    assert len(sources) == 1
    assert sources[0]["ref"] == proposal["reference"]
    assert sources[0]["excerpt"] == proposal["excerpt"]


def test_hu13_ac2_corrected_answer_keeps_original_document_source(case):
    """Given a proposal, when corrected, then the edited answer and source persist."""
    proposal = generate(case)
    decision = decide(case, proposal, "correct")
    assert decision["state"] == "corrected"
    assert decision["final_text"] == CORRECTION
    trace = interview_result(case, CORRECTION)
    sources = [source for source in trace.sources if source["type"] == "document_span"]
    assert len(sources) == 1
    assert sources[0]["ref"] == proposal["reference"]
    assert sources[0]["excerpt"] == proposal["excerpt"]


def test_hu13_ac3_rejected_proposal_leaves_control_unanswered(case):
    """Given a proposal, when rejected, then no answer is saved and interview continues."""
    proposal = generate(case)
    decision = decide(case, proposal, "reject")
    assert decision["state"] == "rejected"
    assert decision["final_text"] is None
    trace = interview_result(case)
    assert [
        source for source in trace.sources if source["type"] == "document_span"
    ] == []


def test_hu13_ac7_undecided_proposal_is_not_used_in_interview(case):
    """Given an undecided proposal, when interviewed, then it is not used as evidence."""
    proposal = generate(case)
    assert proposal["state"] == "proposed"
    trace = interview_result(case)
    assert [
        source for source in trace.sources if source["type"] == "document_span"
    ] == []


def test_hu13_ac7_unconfirmed_proposal_is_not_a_final_review_or_report_answer(case):
    """Given an undecided proposal, when review and report load, then no final answer appears."""
    from datetime import datetime, timezone

    from app.services.expert_reviews import list_pending_reviews
    from app.services.reports.builder import build_report_view
    from app.services.reports.source import DbReportSource
    from tests.test_assessments_db import make_user

    proposal = generate(case)
    assert proposal["state"] == "proposed"
    assert proposal["final_text"] is None

    reviewer = make_user(case.db)
    case.db.add(
        OrganizationMembership(
            organization_id=case.org.id,
            user_id=reviewer.id,
            role="consultant",
            status="active",
        )
    )
    case.db.commit()
    case.db.expire_all()

    assert (
        case.db.scalar(
            select(ControlResult).where(
                ControlResult.assessment_id == case.assessment.id,
            )
        )
        is None
    )

    # No unconfirmed document answer should enter Expert Review.
    assert list_pending_reviews(case.db, reviewer) == []

    # The database-backed report must keep the control unanswered.
    report_input = DbReportSource().load(
        case.db,
        case.org.id,
        case.assessment.id,
    )
    assert report_input is not None

    report = build_report_view(
        report_input,
        datetime.now(timezone.utc),
    )

    assert report.results == []
    assert report.exclusions == []
    assert report.summary.finalized == 0

    assert dict((item.code, item.reason) for item in report.pending) == {
        "PR.AA-03": "no_result",
        "PR.AA-05": "no_result",
    }

    assert proposal["excerpt"] not in report.model_dump_json()
