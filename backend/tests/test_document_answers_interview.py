"""HU-13 decision D2 through the interview API: an answer accepted from a document reaches the
result through the interview, with the same rules as a typed answer, and the trace cites it."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import DecisionTraceRecord, EvidenceAnswerProposal
from app.services.evidence_links import document_reference
from tests.test_evidence_db import store
from tests.test_interviews_e2e import interview_api  # noqa: F401  (pytest fixture)

PASSAGE = "All administrator accounts must use MFA."
CONFIRMED = f'Our mfa-policy.txt states: "{PASSAGE}"'
CORRECTED = "Only the cloud console admins use MFA; on-premises admins don't yet."


def accept_from_document(db, organization, assessment, control, user, state="confirmed"):
    final_text = {"confirmed": CONFIRMED, "corrected": CORRECTED}.get(state)
    evidence = store(db, organization, original_filename="mfa-policy.txt", assessment_id=assessment.id)
    proposal = EvidenceAnswerProposal(
        id=uuid.uuid4(),
        organization_id=organization.id,
        assessment_id=assessment.id,
        assessment_control_id=control.id,
        evidence_file_id=evidence.id,
        locator={"page": None, "section": None, "char_start": 0, "char_end": 40},
        excerpt=PASSAGE,
        passage_key="a" * 64,
        proposed_text=CONFIRMED,
        match_confidence=0.75,
        matcher_version="test",
        prompt_id="rule:evidence-answer-proposal",
        prompt_version="0.1",
        state=state,
        final_text=final_text,
        decided_by_user_id=user.id,
        decided_at=datetime.now(timezone.utc),
    )
    db.add(proposal)
    db.commit()
    return evidence


def open_interview(client, organization, assessment, thread_ids):
    auth = {"Authorization": "Bearer synthetic-test-token"}
    base = f"/api/v1/organizations/{organization.id}/assessments/{assessment.id}/interview"
    opened = client.post(base, headers=auth, json={"session_type": "kickoff"})
    assert opened.status_code == 201, opened.text
    body = opened.json()
    thread_ids.append(uuid.UUID(body["session"]["id"]))
    return auth, base, body


def answer(client, auth, base, body, content):
    question = body["turns"][0]
    answered = client.post(
        f"{base}/turns",
        headers=auth,
        json={
            "session_id": body["session"]["id"],
            "content": content,
            "question_id": question["question_id"],
            "replies_to_turn_id": question["id"],
            "client_request_id": str(uuid.uuid4()),
        },
    )
    assert answered.status_code == 201, answered.text
    return answered.json()["draft_results"][0]


def test_a_confirmed_answer_is_shown_cited_and_sent_to_review(interview_api):  # noqa: F811
    client, organization, user, assessment, control, thread_ids, fake_llm, db = interview_api
    evidence = accept_from_document(db, organization, assessment, control, user)

    auth, base, body = open_interview(client, organization, assessment, thread_ids)
    question = body["turns"][0]
    assert question["turn_type"] == "question"
    assert f'mfa-policy.txt says: "{PASSAGE}"' in question["content"]

    draft = answer(client, auth, base, body, "No, never")
    assert draft["assessment_control_id"] == str(control.id)
    # HU-13 design, section 5: a result reached with a document answer goes to human review.
    assert draft["requires_human_review"] is True

    # The interpreter reads only the plain question and the participant's reply.
    interpret_input = next(user_prompt for prompt_id, user_prompt in fake_llm.calls if prompt_id == "interpret_answer")
    assert PASSAGE not in interpret_input and "No, never" in interpret_input

    trace = db.scalar(select(DecisionTraceRecord).where(DecisionTraceRecord.id == uuid.UUID(draft["trace_id"])))
    assert "interview_turn" in [source["type"] for source in trace.sources]
    assert {"type": "document_span", "ref": document_reference(evidence.id), "excerpt": PASSAGE} in trace.sources


def test_a_corrected_answer_is_never_cited_as_a_quote_from_the_file(interview_api):  # noqa: F811
    client, organization, user, assessment, control, thread_ids, fake_llm, db = interview_api
    accept_from_document(db, organization, assessment, control, user, state="corrected")

    auth, base, body = open_interview(client, organization, assessment, thread_ids)
    content = body["turns"][0]["content"]
    assert f'Your organization\'s own words, correcting mfa-policy.txt: "{CORRECTED}"' in content
    assert "says:" not in content

    draft = answer(client, auth, base, body, "No, never")
    trace = db.scalar(select(DecisionTraceRecord).where(DecisionTraceRecord.id == uuid.UUID(draft["trace_id"])))
    excerpts = [source.get("excerpt") for source in trace.sources if source["type"] == "document_span"]
    assert excerpts == [PASSAGE]


def test_a_rejected_proposal_is_not_shown(interview_api):  # noqa: F811
    client, organization, user, assessment, control, thread_ids, fake_llm, db = interview_api
    accept_from_document(db, organization, assessment, control, user, state="rejected")

    _auth, _base, body = open_interview(client, organization, assessment, thread_ids)
    assert "already confirmed" not in body["turns"][0]["content"]
