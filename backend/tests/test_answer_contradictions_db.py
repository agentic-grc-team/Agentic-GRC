"""HU-07 (AGRC-197) through the interview API and the HU-14 view, against the testing PostgreSQL database.

A csf-0.3 interview where the participant says there is no security policy (ISM-01) and later that the
policy is reviewed on a schedule (ISM-02). The agent records the contradiction with both answers, the
later result goes to review, and the consistency view shows it for both subcategories.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.agent.llm import FakeLLM
from app.agent.schemas import AnswerCategory, AnswerInterpretation, Intent, Specificity
from app.db.models import DecisionTraceRecord, InterviewTurn
from tests.test_interviews_csf_e2e import AUTH, CSF, answer, csf_interview, next_question  # noqa: F401

POLICY_TEXT = CSF.get("ISM-01").text
REVIEW_TEXT = CSF.get("ISM-02").text


def model_that_hears(monkeypatch):
    """No to every question, except a detailed partial answer to ISM-02."""

    def interpret(user_prompt):
        partial = REVIEW_TEXT in user_prompt
        return AnswerInterpretation(
            intent=Intent.answer,
            category=AnswerCategory.partial if partial else AnswerCategory.no,
            specificity=Specificity.detailed,
            summary="The participant answered.",
            rationale="Read from the answer.",
            confidence=0.9,
            key_quote="answer",
        )

    fake = FakeLLM({"interpret_answer": interpret})
    monkeypatch.setattr("app.agent.llm.OllamaLLM", lambda *_args, **_kwargs: fake)


def answer_until(client, base, session_id, first_turn, last_text):
    """Answer the questions in order until the one ending with `last_text` is answered."""
    turn = first_turn
    while True:
        receipt = answer(client, base, session_id, turn, "Our answer.")
        if turn["content"].endswith(last_text):
            return receipt
        turn = next_question(receipt)


def test_a_contradiction_between_two_answers_is_recorded_and_shown(csf_interview, monkeypatch):  # noqa: F811
    client, base, assessment, thread_ids, db = csf_interview
    model_that_hears(monkeypatch)
    opened = client.post(base, headers=AUTH, json={"session_type": "kickoff"}).json()
    session_id = opened["session"]["id"]
    thread_ids.append(uuid.UUID(session_id))

    receipt = answer_until(client, base, session_id, opened["turns"][0], REVIEW_TEXT)

    # The later answer's draft goes to review; its status is what the participant said.
    review_draft = next(draft for draft in receipt["draft_results"] if draft["control_code"] == "GV.PO-02")
    assert review_draft["status"] == "partially_implemented"
    assert review_draft["requires_human_review"] is True

    (trace,) = db.scalars(
        select(DecisionTraceRecord).where(
            DecisionTraceRecord.assessment_id == assessment.id,
            DecisionTraceRecord.decision_type == "contradiction_detected",
        )
    ).all()
    assert trace.output["rule_id"] == "policy-reviewed-needs-policy"
    assert set(trace.control_ids) == {"GV.PO-01", "GV.PO-02"}
    refs = [source["ref"] for source in trace.sources]
    assert len(refs) == 2 and all(ref.startswith("interview_turn:") for ref in refs)
    turns = {
        str(turn.id): turn
        for turn in db.scalars(select(InterviewTurn).where(InterviewTurn.session_id == uuid.UUID(session_id)))
    }
    # The first source is the participant's answer to ISM-02, the second the answer to ISM-01.
    replied_to = [turns[str(turns[ref.split(":")[1]].replies_to_turn_id)].content for ref in refs]
    assert replied_to[0].endswith(REVIEW_TEXT) and replied_to[1].endswith(POLICY_TEXT)

    organization_id = base.split("/organizations/")[1].split("/")[0]
    response = client.get(
        f"/api/v1/organizations/{organization_id}/assessments/{assessment.id}/contradictions",
        headers=AUTH,
    )
    assert response.status_code == 200, response.text
    controls = {control["control_code"]: control for control in response.json()["controls"]}
    for code in ("GV.PO-01", "GV.PO-02"):
        assert controls[code]["verdict"] == "contradiction"
        (flag,) = [c for c in controls[code]["contradictions"] if c["kind"] == "answer_vs_answer"]
        assert flag["first"]["source_type"] == "interview_answer"
        assert (flag["first"]["stance"], flag["second"]["stance"]) == ("in_place", "not_in_place")
        assert (flag["first"]["reference"], flag["second"]["reference"]) == (refs[0], refs[1])
        assert flag["first"]["content"].startswith("ISM-02:")
        assert flag["second"]["content"].endswith("Answered: not implemented.")
        assert flag["summary"] == trace.rationale
    # A subcategory neither question maps to has no answer contradiction.
    assert not any(c["kind"] == "answer_vs_answer" for c in controls["ID.AM-01"]["contradictions"])
