"""End-to-end interview flow with a fake LLM (no Ollama needed)."""

from tests.agent.helpers import KB_PATH, run_scripted, run_scripted_more

from app.agent.fallback import heuristic_interpret
from app.agent.llm import FakeLLM
from app.agent.nodes import Deps, InterviewNodes
from app.agent.schemas import AnswerInterpretation, Clarification, FollowUpQuestion
from app.agent.trace import TraceRecorder
from app.agent.nodes import initial_state


def scripted_interpretations(*interps):
    queue = list(interps)
    return lambda _user: queue.pop(0)


def I(**kw):  # noqa: E743
    base = dict(intent="answer", summary="summary", rationale="because", confidence=0.9, key_quote="yes")
    return AnswerInterpretation(**{**base, **kw})


def make(llm):
    tracer = TraceRecorder()
    return InterviewNodes(Deps(llm=llm, kb=pytest_kb(), tracer=tracer)), tracer


def pytest_kb():
    from app.agent.knowledge import load_kb
    return load_kb(KB_PATH)


def test_vague_yes_then_detail_closes_as_implemented():
    detailed = I(category="yes", specificity="detailed", mentions_scope=True)
    llm = FakeLLM({
        "interpret_answer": scripted_interpretations(I(category="yes", specificity="vague"), detailed, detailed),
        "generate_follow_up": lambda _u: FollowUpQuestion(question="You said yes: which accounts does it apply to?"),
    })
    nodes, tracer = make(llm)
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]),
                     ["Yes", "All of the 365 admins, with Authenticator", "The conditional access policy shows it"])

    r = s["results"]["IAM-01"]
    assert r["status"] == "implemented" and r["follow_ups_used"] == 2  # scope, then evidence
    assert r["supporting_turns"] == [2, 4, 6]  # every participant turn supports the result
    # the follow-up interpretation sees the whole dialogue about this question
    assert "Yes" in llm.calls[-1][1] and "Authenticator" in llm.calls[-1][1]
    kinds = [t.decision_type for t in tracer.records]
    assert kinds == ["answer_interpreted", "answer_interpreted", "evidence_requested",
                     "answer_interpreted", "status_assessed"]
    assert all(t.control_ids == ["PR.AA-03"] for t in tracer.records)
    # an answer is not proof: decisions derived from it are attestations
    assert all(t.evidence_nature == "attestation" for t in tracer.records if t.decision_type != "evidence_requested")


def test_result_is_a_preliminary_draft_with_confidence_and_controls():
    llm = FakeLLM({"interpret_answer": lambda _u: I(category="no", confidence=0.8)})
    nodes, _ = make(llm)
    r = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["No"])["results"]["IAM-01"]
    assert r["is_preliminary"] is True
    assert r["confidence"] == 0.8 and r["control_ids"] == ["PR.AA-03"]
    assert r["evidence_pending"] is False  # nothing to prove for a "no"


def test_detailed_yes_gets_one_evidence_request_before_closing():
    detailed = I(category="yes", specificity="detailed", mentions_scope=True)
    llm = FakeLLM({
        "interpret_answer": lambda _u: detailed,
    })
    nodes, tracer = make(llm)
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["Yes, all 365 admins, enforced centrally"])
    # the request is a template with the knowledge-base examples: no model call to phrase it
    assert "Conditional access policy" in s["pending_message"]
    assert [prompt_id for prompt_id, _ in llm.calls] == ["interpret_answer"]

    s = run_scripted_more(nodes, s, ["I can't share anything right now"])

    r = s["results"]["IAM-01"]
    assert r["status"] == "implemented" and r["evidence_pending"] and r["follow_ups_used"] == 1
    assert "evidence was requested" in r["reason"]
    kinds = [t.decision_type for t in tracer.records]
    assert kinds == ["answer_interpreted", "evidence_requested", "answer_interpreted", "status_assessed"]


def test_evidence_is_requested_once_even_if_the_answer_turns_vague():
    """Regression: detailed "yes", then vague "yes" answers, must not ask for evidence again."""
    yes = dict(category="yes", mentions_scope=True)
    llm = FakeLLM({
        "interpret_answer": scripted_interpretations(I(**yes, specificity="detailed"), I(**yes), I(**yes), I(**yes)),
        "generate_follow_up": lambda _u: FollowUpQuestion(question="How is it enforced?"),
    })
    nodes, tracer = make(llm)
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["a", "b", "c", "d"])

    assert [t.decision_type for t in tracer.records].count("evidence_requested") == 1
    evidence_requests = [t for t in s["turns"] if t["turn_type"] == "evidence_request"]
    assert len(evidence_requests) == 1
    request_trace = next(t for t in tracer.records if t.decision_type == "evidence_requested")
    assert f"turn:{evidence_requests[0]['seq']}" in [source.ref for source in request_trace.sources]

    follow_ups = [t["content"] for t in s["turns"] if t["turn_type"] == "follow_up"]
    assert follow_ups == ["How is it enforced?", "How is it enforced?"]  # asks for detail instead
    r = s["results"]["IAM-01"]
    assert r["status"] == "not_assessed" and r["requires_human_review"]  # still vague at the limit


def test_evidence_request_flag_resets_on_the_next_question():
    detailed = I(category="yes", specificity="detailed", mentions_scope=True)
    llm = FakeLLM({
        "interpret_answer": lambda _u: detailed,
    })
    nodes, tracer = make(llm)
    run_scripted(nodes, initial_state("org", "a1", ["IAM-01", "IAM-02"]), ["a", "b", "c", "d"])
    assert [t.decision_type for t in tracer.records].count("evidence_requested") == 2


def test_low_confidence_fallback_requires_clarification_before_result():
    down = lambda _u: RuntimeError("connection refused")  # noqa: E731
    llm = FakeLLM({
        "interpret_answer": down,
        "clarify_question": lambda _u: FollowUpQuestion(question="Could you clarify whether MFA is used?"),
    })
    nodes, tracer = make(llm)
    state = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["No, never"])

    assert state["results"] == {}
    assert state["turns"][-1]["turn_type"] == "clarification"
    assert "Could you clarify" in state["pending_message"]
    assert len(tracer.records) == 1
    assert tracer.records[0].decision_type == "answer_interpreted"
    assert tracer.records[0].fallback_used
    assert tracer.records[0].output["next_step"]["rule_id"] == "rule:low_confidence_clarify"


def test_three_vague_follow_ups_then_stops():
    llm = FakeLLM({
        "interpret_answer": lambda _u: I(category="yes", specificity="vague"),
        "generate_follow_up": lambda _u: FollowUpQuestion(question="Could you give more detail?"),
    })
    nodes, _ = make(llm)
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["yes", "yes", "yes", "yes"])
    r = s["results"]["IAM-01"]
    assert r["follow_ups_used"] == 3
    assert r["status"] == "not_assessed" and r["requires_human_review"]


def test_clarification_does_not_consume_follow_ups():
    llm = FakeLLM({
        "interpret_answer": scripted_interpretations(
            I(intent="clarification_request"), I(category="no"),
        ),
        "clarify_question": lambda _u: Clarification(explanation="It is an extra code on your phone."),
    })
    nodes, _ = make(llm)
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["what is that?", "No"])
    assert s["results"]["IAM-01"]["status"] == "not_implemented"
    assert s["results"]["IAM-01"]["follow_ups_used"] == 0
    assert any(t["turn_type"] == "clarification" for t in s["turns"])


def test_repeated_clarification_requests_stop_and_go_to_review():
    """AGRC-140: the MFA case where the participant keeps asking what the question means."""
    llm = FakeLLM({
        "interpret_answer": lambda _u: I(intent="clarification_request", confidence=1.0),
        "clarify_question": lambda _u: Clarification(explanation="It is an extra code on your phone."),
    })
    nodes, _ = make(llm)
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]),
                     ["what is a second factor?", "still lost", "which accounts?"])

    r = s["results"]["IAM-01"]
    assert r["status"] == "not_assessed" and r["requires_human_review"]
    assert r["follow_ups_used"] == 0
    assert [t["turn_type"] for t in s["turns"] if t["speaker"] == "agent"].count("clarification") == 2


def test_clarification_sees_what_was_already_explained():
    llm = FakeLLM({
        "interpret_answer": scripted_interpretations(
            I(intent="clarification_request"), I(intent="clarification_request"), I(category="no"),
        ),
        "clarify_question": scripted_interpretations(
            Clarification(explanation="Like a bank code on your phone."),
            Clarification(explanation="Admin accounts are the ones that can change settings."),
        ),
    })
    nodes, _ = make(llm)
    run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["what is that?", "which accounts?", "No"])

    second_clarify = [user for prompt_id, user in llm.calls if prompt_id == "clarify_question"][1]
    assert "Like a bank code on your phone." in second_clarify
    assert "do not repeat" in second_clarify


def test_clarification_limit_resets_on_the_next_question():
    llm = FakeLLM({
        "interpret_answer": scripted_interpretations(
            I(intent="clarification_request"), I(intent="clarification_request"), I(category="no"),
            I(intent="clarification_request"), I(category="no"),
        ),
        "clarify_question": lambda _u: Clarification(explanation="Explained."),
    })
    nodes, _ = make(llm)
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01", "IAM-02"]),
                     ["what?", "what?", "No", "what?", "No"])
    assert s["results"]["IAM-02"]["status"] == "not_implemented"


def test_moves_to_next_question():
    llm = FakeLLM({"interpret_answer": lambda _u: I(category="no")})
    nodes, _ = make(llm)
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01", "IAM-02"]), ["No", "No"])
    assert set(s["results"]) == {"IAM-01", "IAM-02"}
    assert s["pending_message"].startswith("Thank you")


def test_llm_down_degrades_to_heuristic_and_templates():
    down = lambda _u: RuntimeError("connection refused")  # noqa: E731
    llm = FakeLLM({"interpret_answer": down, "clarify_question": down, "generate_follow_up": down})
    nodes, tracer = make(llm)
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["Yes"])
    assert '"Yes"' in s["pending_message"]  # deterministic ambiguity clarification quotes the participant
    assert s["results"] == {}  # a fallback interpretation cannot close the control
    assert s["turns"][-1]["turn_type"] == "clarification"
    assert tracer.records[0].fallback_used and tracer.records[0].prompt_id == "rule:keyword_fallback"


def test_evidence_request_is_traced():
    llm = FakeLLM({"interpret_answer": lambda _u: I(category="yes", mentions_scope=True)})
    nodes, tracer = make(llm)
    run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["Yes, all of them"])
    request = next(t for t in tracer.records if t.decision_type == "evidence_requested")
    assert request.model_name is None and request.prompt_id == "rule:yes_vague_ask_evidence"


def test_heuristic_examples():
    assert heuristic_interpret("No, never").category.value == "no"
    assert heuristic_interpret("I don't know, the provider handles it").category.value == "unsure"
    assert heuristic_interpret("Only on some systems").category.value == "partial"
    assert heuristic_interpret("What does that mean?").intent.value == "clarification_request"
    assert heuristic_interpret("Yes, of course").category.value == "yes"
    assert heuristic_interpret("Not all of them").category.value == "partial"
    assert heuristic_interpret("I'm not sure").category.value == "unsure"


# --- HU-13 D2: answers accepted from documents ---------------------------------------------

POLICY_ANSWER = 'Our mfa-policy.pdf (p. 2) states: "All administrator accounts must use MFA."'


def make_with_documents(llm, answers):
    from app.agent.schemas import DocumentAnswer

    tracer = TraceRecorder()
    document_answers = {
        code: [
            DocumentAnswer(
                control_code=code,
                file_name="mfa-policy.pdf",
                reference="document_span:11111111-1111-1111-1111-111111111111#page=2",
                text=text,
            )
            for text in texts
        ]
        for code, texts in answers.items()
    }
    deps = Deps(llm=llm, kb=pytest_kb(), tracer=tracer, document_answers=document_answers)
    return InterviewNodes(deps), tracer


def test_an_accepted_document_answer_is_shown_before_its_question():
    nodes, _ = make_with_documents(FakeLLM({}), {"PR.AA-03": [POLICY_ANSWER]})
    s = initial_state("org", "a1", ["IAM-01"])
    update = nodes.ask_question(s)

    question = pytest_kb().get("IAM-01").text
    assert POLICY_ANSWER in update["pending_message"]
    assert "mfa-policy.pdf" in update["pending_message"]
    # The question text stays last, so the turn is still recognised as this question.
    assert update["pending_message"].endswith(question)
    assert update["document_answers"][0]["text"] == POLICY_ANSWER


def test_a_question_without_accepted_answers_is_asked_as_before():
    nodes, _ = make_with_documents(FakeLLM({}), {"PR.AA-05": [POLICY_ANSWER]})
    update = nodes.ask_question(initial_state("org", "a1", ["IAM-01"]))
    assert update["pending_message"] == pytest_kb().get("IAM-01").text
    assert update["document_answers"] == []


def test_the_accepted_answer_is_interpreted_as_the_participants_with_the_same_rules():
    detailed = I(category="yes", specificity="detailed", mentions_scope=True)
    llm = FakeLLM({"interpret_answer": lambda _u: detailed})
    nodes, tracer = make_with_documents(llm, {"PR.AA-03": [POLICY_ANSWER]})
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["Yes, that still holds for all admins"])

    # The interpreter reads the accepted answer as something the participant said.
    user = llm.calls[0][1]
    assert "Participant: (Confirmed from our documents) " + POLICY_ANSWER in user
    assert user.index("Confirmed from our documents") < user.index("that still holds")
    # A policy only says what is intended: a detailed yes still gets its evidence request.
    assert s["last_step"]["action"] == "follow_up" and s["evidence_asked"] is True
    assert "IAM-01" not in s.get("results", {})

    interpreted = tracer.records[0]
    assert interpreted.decision_type == "answer_interpreted"
    assert [source.type for source in interpreted.sources] == ["interview_turn", "document_span"]
    assert interpreted.sources[1].ref.startswith("document_span:")


def test_the_result_cites_the_document_but_only_typed_turns_support_it():
    llm = FakeLLM({"interpret_answer": lambda _u: I(category="no", specificity="detailed")})
    nodes, tracer = make_with_documents(llm, {"PR.AA-03": [POLICY_ANSWER]})
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["Actually, nobody enforces it"])

    r = s["results"]["IAM-01"]
    assert r["status"] == "not_implemented"
    assert r["supporting_turns"] == [2]
    assessed = tracer.records[-1]
    assert assessed.decision_type == "status_assessed"
    assert [source.type for source in assessed.sources] == ["interview_turn", "document_span"]


def test_document_answers_do_not_carry_over_to_the_next_question():
    llm = FakeLLM({"interpret_answer": lambda _u: I(category="no", specificity="detailed")})
    nodes, _ = make_with_documents(llm, {"PR.AA-03": [POLICY_ANSWER]})
    codes = [q.code for q in pytest_kb().questions][:2]
    s = run_scripted(nodes, initial_state("org", "a1", codes), ["No"])

    assert s["current_index"] == 1
    assert s["document_answers"] == []
    assert "already confirmed" not in s["pending_message"]
