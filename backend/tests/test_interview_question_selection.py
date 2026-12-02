"""A new interview session of a csf-0.3 assessment skips what earlier sessions answered (AGRC-228).

Same fixture as test_interviews_csf_e2e.py: the API against the testing PostgreSQL database, with a
model that hears "no", so every answer closes its question.
"""

from __future__ import annotations

import uuid

from app.agent.llm import FakeLLM
from app.agent.schemas import AnswerCategory, AnswerInterpretation, FollowUpQuestion, Intent
from tests.test_interviews_csf_e2e import AUTH, CSF, answer, csf_interview, next_question  # noqa: F401


def open_session(client, base, thread_ids, restart=False):
    response = client.post(base, headers=AUTH, json={"session_type": "kickoff", "restart": restart})
    assert response.status_code == 201, response.text
    body = response.json()
    thread_ids.append(uuid.UUID(body["session"]["id"]))
    return body


def question_text(turn):
    """The question itself, without the "Thank you. Let's move on" prefix."""
    return turn["content"].split("\n\n")[-1]


def test_a_new_session_starts_with_the_first_question_no_session_has_answered(csf_interview):  # noqa: F811
    client, base, _assessment, thread_ids, _db = csf_interview
    first = open_session(client, base, thread_ids)
    receipt = answer(client, base, first["session"]["id"], first["turns"][0])
    answer(client, base, first["session"]["id"], next_question(receipt))

    second = open_session(client, base, thread_ids, restart=True)

    assert second["session"]["id"] != first["session"]["id"]
    assert [turn["turn_type"] for turn in second["turns"]] == ["question"]
    assert question_text(second["turns"][0]) == CSF.questions[2].text


def test_a_session_that_skipped_questions_can_be_resumed(csf_interview):  # noqa: F811
    client, base, _assessment, thread_ids, _db = csf_interview
    first = open_session(client, base, thread_ids)
    answer(client, base, first["session"]["id"], first["turns"][0])
    second = open_session(client, base, thread_ids, restart=True)
    receipt = answer(client, base, second["session"]["id"], second["turns"][0])

    resumed = client.post(base, headers=AUTH, json={"session_type": "kickoff"})

    assert resumed.status_code == 200, resumed.text  # resumed, not created
    assert resumed.json()["resumed"] is True
    assert resumed.json()["session"]["id"] == second["session"]["id"]
    assert question_text(next_question(receipt)) == CSF.questions[2].text


def test_a_question_closed_without_an_answer_is_asked_again(csf_interview, monkeypatch):  # noqa: F811
    """Closed as not assessed (only off-topic replies): another participant may know the answer."""
    client, base, _assessment, thread_ids, _db = csf_interview
    off_topic = AnswerInterpretation(
        intent=Intent.off_topic,
        category=AnswerCategory.unsure,
        summary="Talks about something else.",
        rationale="Off topic.",
        confidence=0.9,
        key_quote="lunch",
    )
    llm = FakeLLM({
        "interpret_answer": lambda _user: off_topic,
        "generate_follow_up": lambda _user: FollowUpQuestion(question="Let's go back to the question."),
    })
    monkeypatch.setattr("app.agent.llm.OllamaLLM", lambda *_args, **_kwargs: llm)
    first = open_session(client, base, thread_ids)
    turn = first["turns"][0]
    for _ in range(6):
        receipt = answer(client, base, first["session"]["id"], turn, content="When is lunch?")
        turn = receipt["agent_turns"][-1]
        if turn["turn_type"] == "question":
            break
    assert question_text(turn) == CSF.questions[1].text  # the first question closed, not assessed

    second = open_session(client, base, thread_ids, restart=True)

    assert question_text(second["turns"][0]) == CSF.questions[0].text


def test_when_every_question_is_answered_a_new_session_is_refused(csf_interview):  # noqa: F811
    client, base, _assessment, thread_ids, _db = csf_interview
    session = open_session(client, base, thread_ids)
    turn = session["turns"][0]
    for _ in CSF.questions:
        receipt = answer(client, base, session["session"]["id"], turn)
        if receipt["agent_turns"] and receipt["agent_turns"][-1]["turn_type"] == "question":
            turn = receipt["agent_turns"][-1]

    response = client.post(base, headers=AUTH, json={"session_type": "kickoff", "restart": True})

    assert response.status_code == 409
    assert response.json()["detail"] == "Every interview question of this assessment has already been answered."
