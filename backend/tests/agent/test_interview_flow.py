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


def test_fallback_excerpts_end_at_word_boundaries_and_mark_omissions():
    answer = "No, " + "security controls are reviewed regularly. " * 10
    result = heuristic_interpret(answer)
    assert len(result.summary) <= 200
    assert result.summary.endswith("…")
    assert len(result.key_quote) <= 80
    assert result.key_quote == "No, security controls are reviewed regularly."
    assert result.summary.endswith(".…")
    assert answer.startswith(result.summary[:-1])
    assert result.key_quote in answer
    assert not result.summary[-2].isspace()
    assert heuristic_interpret("No, never").summary == "No, never"


def test_fallback_long_sentence_keeps_literal_quote_and_readable_summary():
    answer = "  Yes, we review  every administrator account across cloud services and remote access every month before reporting findings to management and scheduling follow-up actions for each system and each privileged role across the organization  "
    result = heuristic_interpret(answer)
    assert result.key_quote in answer
    assert not result.key_quote.endswith("…")
    assert result.key_quote.endswith("cloud services and remote")
    assert result.summary.endswith("…")
    assert "  " not in result.summary
    assert len(result.summary) <= 200


# --- HU-13 D2: answers accepted from documents ---------------------------------------------

PASSAGE = "All administrator accounts must use MFA."
CONFIRMED = f'Our mfa-policy.pdf (p. 2) states: "{PASSAGE}"'
CORRECTED = "We use MFA for admins, but only on the cloud console."


def document_answer(code="PR.AA-03", state="confirmed", text=CONFIRMED):
    from app.agent.schemas import DocumentAnswer

    return DocumentAnswer(
        proposal_id="11111111-0000-0000-0000-000000000001",
        state=state,
        control_code=code,
        file_name="mfa-policy.pdf",
        reference="document_span:11111111-1111-1111-1111-111111111111#page=2",
        excerpt=PASSAGE,
        text=text,
    )


def make_with_documents(llm, *answers):
    tracer = TraceRecorder()
    by_code = {}
    for answer in answers:
        by_code.setdefault(answer.control_code, []).append(answer)
    deps = Deps(llm=llm, kb=pytest_kb(), tracer=tracer, document_answers=by_code)
    return InterviewNodes(deps), tracer


def test_a_confirmed_answer_is_shown_as_the_document_passage_before_its_question():
    nodes, _ = make_with_documents(FakeLLM({}), document_answer())
    update = nodes.ask_question(initial_state("org", "a1", ["IAM-01"]))

    assert f'mfa-policy.pdf says: "{PASSAGE}"' in update["pending_message"]
    # The question text stays last, so the turn is still recognised as this question.
    assert update["pending_message"].endswith(pytest_kb().get("IAM-01").text)
    assert update["document_answers"][0]["proposal_id"] == "11111111-0000-0000-0000-000000000001"


def test_a_corrected_answer_is_shown_as_the_representatives_words_not_as_a_quote():
    nodes, _ = make_with_documents(FakeLLM({}), document_answer(state="corrected", text=CORRECTED))
    message = nodes.ask_question(initial_state("org", "a1", ["IAM-01"]))["pending_message"]

    assert f'Your organization\'s own words, correcting mfa-policy.pdf: "{CORRECTED}"' in message
    assert "says:" not in message


def test_a_question_without_accepted_answers_is_asked_as_before():
    nodes, _ = make_with_documents(FakeLLM({}), document_answer(code="PR.AA-05"))
    update = nodes.ask_question(initial_state("org", "a1", ["IAM-01"]))
    assert update["pending_message"] == pytest_kb().get("IAM-01").text
    assert update["document_answers"] == []


def test_the_interpreter_reads_exactly_what_it_reads_without_a_document():
    """A document must not change how the reply is read: "I don't know" stays unsure (#99 review)."""
    unsure = I(category="unsure", specificity="vague")
    follow_up = lambda _u: FollowUpQuestion(question="Who in the organization would know?")  # noqa: E731
    with_document = FakeLLM({"interpret_answer": lambda _u: unsure, "generate_follow_up": follow_up})
    without_document = FakeLLM({"interpret_answer": lambda _u: unsure, "generate_follow_up": follow_up})
    nodes, _ = make_with_documents(with_document, document_answer())
    plain, _ = make(without_document)

    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["I don't know."])
    run_scripted(plain, initial_state("org", "a1", ["IAM-01"]), ["I don't know."])

    assert with_document.calls[0] == without_document.calls[0]
    assert PASSAGE not in with_document.calls[0][1]
    # The usual rule applies: ask who would know, nothing is closed.
    assert s["last_step"]["rule_id"] == "rule:unsure_ask_owner"
    assert "IAM-01" not in s.get("results", {})


def test_every_model_prompt_is_the_same_with_and_without_a_document():
    """Follow-ups written by the model must not see the document either (#99 review): otherwise a
    follow-up can repeat document details and the next interpretation reads them as said."""

    def scripted():
        interpretations = [
            I(intent="off_topic", category="unsure", specificity="vague"),
            I(category="yes", specificity="vague"),
            I(category="partial", specificity="detailed"),
        ]
        return FakeLLM({
            "interpret_answer": lambda _u: interpretations.pop(0),
            "generate_follow_up": lambda _u: FollowUpQuestion(question="Which accounts does it cover?"),
        })

    replies = ["Can we schedule the next meeting for Friday?", "Yes.", "Only the cloud admins."]
    with_document, without_document = scripted(), scripted()
    nodes, _ = make_with_documents(with_document, document_answer())
    plain, _ = make(without_document)
    run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), replies)
    run_scripted(plain, initial_state("org", "a1", ["IAM-01"]), replies)

    prompt_ids = [prompt_id for prompt_id, _ in with_document.calls]
    assert prompt_ids.count("generate_follow_up") >= 2  # at least one model-written follow-up
    assert with_document.calls == without_document.calls
    assert not any(PASSAGE in user for _, user in with_document.calls)


def test_the_interpretation_trace_cites_the_passage_and_the_decision_separately():
    llm = FakeLLM({
        "interpret_answer": lambda _u: I(category="yes", specificity="vague"),
        "generate_follow_up": lambda _u: FollowUpQuestion(question="Which accounts does it cover?"),
    })
    nodes, tracer = make_with_documents(llm, document_answer(state="corrected", text=CORRECTED))
    run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["Yes, that still holds"])

    interpreted = tracer.records[0]
    assert interpreted.decision_type == "answer_interpreted"
    document = interpreted.sources[1]
    assert document.type == "document_span" and document.ref.startswith("document_span:")
    # The excerpt is the passage from the file, never the representative's correction.
    assert document.excerpt == PASSAGE
    assert interpreted.output["document_answers"] == [
        {"proposal_id": "11111111-0000-0000-0000-000000000001", "state": "corrected", "text": CORRECTED}
    ]


def test_a_result_reached_with_a_document_answer_goes_to_human_review():
    llm = FakeLLM({"interpret_answer": lambda _u: I(category="partial", specificity="detailed")})
    nodes, tracer = make_with_documents(llm, document_answer())
    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["Only the cloud admins use it"])

    r = s["results"]["IAM-01"]
    assert r["status"] == "partially_implemented"
    assert r["requires_human_review"] is True and r["evidence_pending"] is True
    assert r["supporting_turns"] == [2]  # only what the participant typed supports the result
    assessed = tracer.records[-1]
    assert assessed.decision_type == "status_assessed" and assessed.requires_human_review is True
    assert [source.type for source in assessed.sources] == ["interview_turn", "document_span"]


def test_a_no_that_contradicts_the_document_is_reviewed_too():
    llm = FakeLLM({"interpret_answer": lambda _u: I(category="no", specificity="detailed")})
    nodes, _ = make_with_documents(llm, document_answer())
    r = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["No, we never enforced it"])["results"]["IAM-01"]
    assert r["status"] == "not_implemented" and r["requires_human_review"] is True


def test_without_a_document_the_review_flag_is_unchanged():
    llm = FakeLLM({"interpret_answer": lambda _u: I(category="no", specificity="detailed")})
    nodes, _ = make(llm)
    r = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["No"])["results"]["IAM-01"]
    assert r["requires_human_review"] is False


def test_document_answers_do_not_carry_over_to_the_next_question():
    llm = FakeLLM({"interpret_answer": lambda _u: I(category="no", specificity="detailed")})
    nodes, _ = make_with_documents(llm, document_answer())
    codes = [q.code for q in pytest_kb().questions][:2]
    s = run_scripted(nodes, initial_state("org", "a1", codes), ["No"])

    assert s["current_index"] == 1
    assert s["document_answers"] == []
    assert "already confirmed" not in s["pending_message"]


def test_clarification_limit_transition_explains_unassessed_result():
    llm = FakeLLM({
        "interpret_answer": lambda _u: I(intent="clarification_request", confidence=1.0),
        "clarify_question": lambda _u: Clarification(explanation="An explanation."),
    })
    nodes, tracer = make(llm)
    state = run_scripted(
        nodes, initial_state("org", "a1", ["IAM-01", "IAM-02"]),
        ["What does it mean?", "Still unclear", "Please explain again"],
    )
    assert state["results"]["IAM-01"]["status"] == "not_assessed"
    assert state["results"]["IAM-01"]["requires_human_review"] is True
    message = state["pending_message"]
    assert "left unassessed for consultant review" in message
    assert not message.startswith("Thank you")
    assert message.endswith(nodes.d.kb.get("IAM-02").text)
    assert [trace.prompt_id for trace in tracer.records if trace.decision_type == "status_assessed"] == [
        "rule:clarify_limit"
    ]


def test_follow_up_limit_transition_explains_unassessed_result():
    llm = FakeLLM({
        "interpret_answer": lambda _u: I(category="unsure"),
        "generate_follow_up": lambda _u: FollowUpQuestion(question="Who can confirm this?"),
    })
    nodes, _ = make(llm)
    state = run_scripted(
        nodes, initial_state("org", "a1", ["IAM-01", "IAM-02"]),
        ["I don't know"] * 4,
    )
    result = state["results"]["IAM-01"]
    assert result["follow_ups_used"] == 3
    assert result["status"] == "not_assessed"
    assert result["requires_human_review"] is True
    assert "left unassessed for consultant review" in state["pending_message"]
    assert not state["pending_message"].startswith("Thank you")
