"""A new session combines with the answers earlier sessions gave (AGRC-260).

A csf-0.3 subcategory is often covered by several questions, and since AGRC-228 a new session skips
the questions earlier sessions answered. Without the earlier answers, a later question of the new
session would replace the earlier answer to the same subcategory instead of combining with it:
ACC-01 "yes" in one session and ACC-02 "no" in the next gave not implemented, with no review.

Same fixture as test_interviews_csf_e2e.py: the API against the testing PostgreSQL database.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.agent import aggregation
from app.agent.llm import FakeLLM
from app.agent.schemas import AnswerCategory, AnswerInterpretation, FollowUpQuestion, Intent, Specificity
from app.db.models import AssessmentControl, ControlResult, DecisionTraceRecord, InterviewTurn
from app.services.interview_agent import _answer_from_checkpoint
from tests.test_interview_question_selection import open_session, question_text
from tests.test_interviews_csf_e2e import CSF, answer, csf_interview  # noqa: F401

FIRST, SECOND = CSF.questions[0], CSF.questions[1]
SHARED = sorted({m.node_code for m in FIRST.mappings} & {m.node_code for m in SECOND.mappings})
ONLY_FIRST = sorted({m.node_code for m in FIRST.mappings} - {m.node_code for m in SECOND.mappings})


def interpretation(category: AnswerCategory) -> AnswerInterpretation:
    return AnswerInterpretation(
        intent=Intent.answer,
        category=category,
        # A specific "yes" that names its scope and evidence closes without follow-up questions.
        specificity=Specificity.detailed,
        mentions_scope=True,
        mentions_evidence=True,
        summary=f"The participant answered {category.value}.",
        rationale=f"The participant answered {category.value}.",
        confidence=0.9,
        key_quote=category.value,
    )


def hear_yes_or_no(monkeypatch) -> None:
    """The model hears "yes" in a reply that says "Yes", and "no" in any other."""
    llm = FakeLLM({
        "interpret_answer": lambda user: interpretation(
            AnswerCategory.yes if "Yes, always" in user else AnswerCategory.no
        ),
        "generate_follow_up": lambda _user: FollowUpQuestion(question="Could you tell me more?"),
    })
    monkeypatch.setattr("app.agent.llm.OllamaLLM", lambda *_args, **_kwargs: llm)


def answer_until_next_question(client, base, session_id, turn, content):
    """Answer the question, and any follow-up or evidence request it brings, until the next question."""
    for _ in range(6):
        receipt = answer(client, base, session_id, turn, content=content)
        turn = receipt["agent_turns"][-1]
        if turn["turn_type"] == "question":
            return receipt, turn
    raise AssertionError("The question never closed.")


def latest_result(db, assessment, code):
    db.expire_all()
    control = db.scalar(
        select(AssessmentControl).where(
            AssessmentControl.assessment_id == assessment.id, AssessmentControl.control_code == code
        )
    )
    return db.scalars(
        select(ControlResult)
        .where(ControlResult.assessment_control_id == control.id)
        .order_by(ControlResult.version_no.desc())
    ).first()


def participant_turn_ids(db, session_id):
    return {
        turn.id
        for turn in db.scalars(
            select(InterviewTurn).where(
                InterviewTurn.session_id == uuid.UUID(session_id), InterviewTurn.speaker == "participant"
            )
        )
    }


def two_sessions(client, base, thread_ids, first_reply, second_reply):
    """The first question answered in one session, the second in a new one."""
    first = open_session(client, base, thread_ids)
    answer_until_next_question(client, base, first["session"]["id"], first["turns"][0], first_reply)
    second = open_session(client, base, thread_ids, restart=True)
    assert question_text(second["turns"][0]) == SECOND.text  # the new session skips the first question
    answer_until_next_question(client, base, second["session"]["id"], second["turns"][0], second_reply)
    return first["session"]["id"], second["session"]["id"]


def test_a_new_session_combines_with_an_earlier_answer_to_the_same_subcategory(csf_interview, monkeypatch):  # noqa: F811
    client, base, assessment, thread_ids, db = csf_interview
    assert SHARED and ONLY_FIRST  # the scenario needs both kinds of subcategory
    hear_yes_or_no(monkeypatch)

    first_id, second_id = two_sessions(client, base, thread_ids, "Yes, always", "No, never")

    for code in SHARED:
        result = latest_result(db, assessment, code)
        assert result.control_status == "partially_implemented"
        assert result.requires_human_review is True
        trace = db.get(DecisionTraceRecord, result.trace_id)
        assert trace.prompt_id == aggregation.RULE_ID
        assert [(item["question_code"], item["status"]) for item in trace.output["combined_from"]] == [
            (FIRST.code, "implemented"),
            (SECOND.code, "not_implemented"),
        ]
        # Both answers are cited by their persisted turns: the earlier session's and this one's.
        cited = {
            uuid.UUID(source["ref"].removeprefix("interview_turn:"))
            for source in trace.sources
            if source["type"] == "interview_turn"
        }
        assert cited & participant_turn_ids(db, first_id)
        assert cited & participant_turn_ids(db, second_id)
        assert cited <= participant_turn_ids(db, first_id) | participant_turn_ids(db, second_id)
    for code in ONLY_FIRST:  # the second question does not touch it: the first session's result stays
        result = latest_result(db, assessment, code)
        assert result.control_status == "implemented"
        trace = db.get(DecisionTraceRecord, result.trace_id)
        assert {uuid.UUID(source["ref"].removeprefix("interview_turn:")) for source in trace.sources} <= (
            participant_turn_ids(db, first_id)
        )


def test_answers_that_agree_across_sessions_are_combined_without_review(csf_interview, monkeypatch):  # noqa: F811
    client, base, assessment, thread_ids, db = csf_interview
    hear_yes_or_no(monkeypatch)

    two_sessions(client, base, thread_ids, "No, never", "No, never")

    for code in SHARED:
        result = latest_result(db, assessment, code)
        assert result.control_status == "not_implemented"
        assert result.requires_human_review is False
        trace = db.get(DecisionTraceRecord, result.trace_id)
        assert trace.prompt_id == aggregation.RULE_ID
        assert f"Combined the answers to {FIRST.code} (not implemented) and {SECOND.code}" in trace.rationale


def test_an_earlier_answer_left_without_an_assessment_is_asked_again_not_combined(csf_interview, monkeypatch):  # noqa: F811
    """Only answered questions are skipped and combined (AGRC-228): one closed as not assessed is not."""
    client, base, assessment, thread_ids, db = csf_interview
    off_topic = AnswerInterpretation(
        intent=Intent.off_topic, category=AnswerCategory.unsure, summary="Elsewhere.", rationale="Off topic.",
        confidence=0.9, key_quote="lunch",
    )
    llm = FakeLLM({
        "interpret_answer": lambda _user: off_topic,
        "generate_follow_up": lambda _user: FollowUpQuestion(question="Let's go back to the question."),
    })
    monkeypatch.setattr("app.agent.llm.OllamaLLM", lambda *_args, **_kwargs: llm)
    first = open_session(client, base, thread_ids)
    answer_until_next_question(client, base, first["session"]["id"], first["turns"][0], "When is lunch?")
    hear_yes_or_no(monkeypatch)

    second = open_session(client, base, thread_ids, restart=True)

    assert question_text(second["turns"][0]) == FIRST.text
    _receipt, _turn = answer_until_next_question(
        client, base, second["session"]["id"], second["turns"][0], "No, never"
    )
    for code in SHARED:
        trace = db.get(DecisionTraceRecord, latest_result(db, assessment, code).trace_id)
        assert trace.prompt_id != aggregation.RULE_ID  # nothing earlier to combine with


def test_a_later_session_combines_with_an_answer_from_any_earlier_session(csf_interview):  # noqa: F811
    """Not only the last session: IAM-03 (third session) combines with ACC-01 (first session) on PR.AA-01."""
    client, base, assessment, thread_ids, db = csf_interview
    codes = [question.code for question in CSF.questions]
    later = CSF.questions[codes.index("IAM-03")]
    assert "PR.AA-01" in {m.node_code for m in FIRST.mappings} & {m.node_code for m in later.mappings}
    assert "PR.AA-01" not in {m.node_code for q in CSF.questions[1:codes.index("IAM-03")] for m in q.mappings}

    first = open_session(client, base, thread_ids)
    answer_until_next_question(client, base, first["session"]["id"], first["turns"][0], "No, never")
    second = open_session(client, base, thread_ids, restart=True)
    turn = second["turns"][0]
    while question_text(turn) != later.text:  # the second session stops just before IAM-03
        _receipt, turn = answer_until_next_question(client, base, second["session"]["id"], turn, "No, never")
    third = open_session(client, base, thread_ids, restart=True)
    assert question_text(third["turns"][0]) == later.text
    answer_until_next_question(client, base, third["session"]["id"], third["turns"][0], "No, never")

    trace = db.get(DecisionTraceRecord, latest_result(db, assessment, "PR.AA-01").trace_id)
    assert [item["question_code"] for item in trace.output["combined_from"]] == [FIRST.code, later.code]
    cited = {
        uuid.UUID(source["ref"].removeprefix("interview_turn:"))
        for source in trace.sources
        if source["type"] == "interview_turn"
    }
    assert cited & participant_turn_ids(db, first["session"]["id"])
    assert cited & participant_turn_ids(db, third["session"]["id"])
    assert not cited & participant_turn_ids(db, second["session"]["id"])


# --- An earlier session's checkpoint, without the database ---------------------------------------

TURN_IDS = {2: uuid.UUID(int=2), 4: uuid.UUID(int=4)}


def checkpoint(status="implemented", answer_sources=True):
    state = {
        "results": {
            "ACC-01": {
                "question_code": "ACC-01",
                "control_ids": ["PR.AA-02", "PR.AA-01"],
                "status": status,
                "confidence": 0.9,
                "requires_human_review": False,
                "supporting_turns": [2],
            }
        },
        "turns": [
            {"seq": 1, "question_code": "ACC-01", "speaker": "agent"},
            {"seq": 2, "question_code": "ACC-01", "speaker": "participant"},
        ],
    }
    if answer_sources:
        document = {"type": "document_span", "ref": "evidence_file:1#p1", "excerpt": "Access is approved."}
        state["answer_sources"] = {
            "ACC-01": {
                "turns": [{"type": "interview_turn", "ref": "turn:2"}],
                "documents": [{"control_code": "PR.AA-01", "source": document}],
                "requires_human_review": True,
            }
        }
    return state


def test_an_earlier_answer_cites_its_turns_by_their_saved_ids_and_keeps_its_documents():
    answer = _answer_from_checkpoint(checkpoint(), "ACC-01", TURN_IDS)

    assert answer["sources"]["turns"] == [{"type": "interview_turn", "ref": f"interview_turn:{uuid.UUID(int=2)}"}]
    assert answer["sources"]["documents"][0]["control_code"] == "PR.AA-01"
    assert answer["sources"]["requires_human_review"] is True
    # Turn numbers only mean something inside their own session.
    assert answer["result"]["supporting_turns"] == []
    assert answer["result"]["status"] == "implemented"


def test_an_old_checkpoint_without_answer_sources_still_gives_the_answers_turns():
    answer = _answer_from_checkpoint(checkpoint(answer_sources=False), "ACC-01", TURN_IDS)

    assert answer["sources"] == {
        "turns": [{"type": "interview_turn", "ref": f"interview_turn:{uuid.UUID(int=2)}"}],
        "documents": [],
        "requires_human_review": False,
    }


def test_an_answer_with_a_turn_that_was_never_saved_is_left_out():
    assert _answer_from_checkpoint(checkpoint(), "ACC-01", {4: uuid.UUID(int=4)}) is None


def test_a_question_closed_as_not_assessed_is_not_an_earlier_answer():
    assert _answer_from_checkpoint(checkpoint(status="not_assessed"), "ACC-01", TURN_IDS) is None


def test_a_turn_already_cited_by_its_saved_id_is_kept():
    state = checkpoint()
    saved = f"interview_turn:{uuid.UUID(int=7)}"
    state["answer_sources"]["ACC-01"]["turns"] = [{"type": "interview_turn", "ref": saved}]

    assert _answer_from_checkpoint(state, "ACC-01", TURN_IDS)["sources"]["turns"] == [
        {"type": "interview_turn", "ref": saved}
    ]
