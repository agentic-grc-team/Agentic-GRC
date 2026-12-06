"""Many-to-many: answers of several questions combined for one subcategory (AGRC-172)."""

import pytest

from app.agent import aggregation
from app.agent.aggregation import Answer, combine_answers
from app.agent.llm import FakeLLM
from app.agent.nodes import Deps, InterviewNodes, initial_state
from app.agent.schemas import AnswerInterpretation, ControlStatus, DocumentAnswer, KnowledgeBase
from app.agent.trace import TraceRecorder
from tests.agent.helpers import run_scripted

S = ControlStatus


def answer(code, status, confidence=0.9, review=False):
    return Answer(question_code=code, status=status, confidence=confidence, requires_human_review=review)


# --- The combination rules ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "statuses, expected",
    [
        ((S.implemented, S.implemented), S.implemented),
        ((S.not_implemented, S.not_implemented), S.not_implemented),
        ((S.partially_implemented, S.partially_implemented), S.partially_implemented),
        ((S.implemented, S.not_implemented), S.partially_implemented),
        ((S.implemented, S.partially_implemented), S.partially_implemented),
        ((S.not_implemented, S.partially_implemented), S.partially_implemented),
        ((S.implemented, S.implemented, S.not_implemented), S.partially_implemented),
        # Not applicable and not assessed answers do not change what the assessing answers say.
        ((S.implemented, S.not_applicable), S.implemented),
        ((S.not_assessed, S.not_implemented), S.not_implemented),
        ((S.not_applicable, S.not_assessed, S.implemented), S.implemented),
        # Without an assessing answer.
        ((S.not_applicable, S.not_applicable), S.not_applicable),
        ((S.not_applicable, S.not_assessed), S.not_assessed),
        ((S.not_assessed, S.not_assessed), S.not_assessed),
    ],
)
def test_combined_status(statuses, expected):
    answers = [answer(f"Q{index}", status) for index, status in enumerate(statuses, start=1)]
    assert combine_answers(answers).status is expected


def test_answers_that_agree_need_no_review_and_say_so():
    combined = combine_answers([answer("ISM-01", S.implemented), answer("ISM-03", S.implemented)])

    assert combined.requires_human_review is False
    assert combined.reason == "Combined the answers to ISM-01 (implemented) and ISM-03 (implemented). They agree: implemented."


def test_answers_that_differ_always_go_to_review():
    combined = combine_answers([answer("BCM-01", S.implemented), answer("BCM-02", S.not_implemented)])

    assert combined.status is S.partially_implemented
    assert combined.requires_human_review is True
    assert combined.reason == (
        "Combined the answers to BCM-01 (implemented) and BCM-02 (not implemented). "
        "The answers differ, so the proposed status is partially implemented and it needs human review."
    )


def test_an_answer_that_does_not_assess_the_outcome_is_named_and_left_out():
    combined = combine_answers(
        [answer("ACC-01", S.implemented), answer("RAC-01", S.not_applicable), answer("LOG-02", S.not_assessed)]
    )

    assert combined.status is S.implemented
    assert combined.requires_human_review is True
    assert "RAC-01 and LOG-02 do not assess the outcome, so they are left out of the status." in combined.reason
    single = combine_answers([answer("ACC-01", S.implemented), answer("RAC-01", S.not_applicable)])
    assert "RAC-01 does not assess the outcome, so it is left out of the status." in single.reason


def test_no_assessing_answer_names_nothing_as_left_out():
    combined = combine_answers([answer("Q1", S.not_applicable), answer("Q2", S.not_assessed)])

    assert combined.status is S.not_assessed
    assert "left out" not in combined.reason


def test_a_review_flag_on_one_answer_is_kept_even_when_the_answers_agree():
    combined = combine_answers([answer("Q1", S.not_implemented, review=True), answer("Q2", S.not_implemented)])

    assert combined.requires_human_review is True


def test_the_combined_confidence_is_the_lowest_one():
    combined = combine_answers([answer("Q1", S.implemented, 0.9), answer("Q2", S.implemented, 0.6)])

    assert combined.confidence == 0.6


def test_one_answer_is_not_a_combination():
    with pytest.raises(ValueError):
        combine_answers([answer("Q1", S.implemented)])


# --- In the interview ---------------------------------------------------------------------------


def question(code, *controls):
    return {
        "code": code,
        "module": "Access",
        "text": f"Question {code}?",
        "intent": "Find out.",
        "detail_needed": "Which systems.",
        "clarification": "Explained.",
        "mappings": [{"node_code": control, "justification": "Because.", "confidence": 0.8} for control in controls],
    }


# Q2 maps to a subcategory that Q1 already assessed (PR.AA-05) and to a new one (PR.AA-01).
KB = KnowledgeBase.model_validate(
    {
        "kb_version": "test-0.1",
        "questions": [
            question("Q1", "PR.AA-05"),
            question("Q2", "PR.AA-05", "PR.AA-01"),
            question("Q3", "PR.AA-05"),
        ],
    }
)


def I(**kw):  # noqa: E743
    base = dict(intent="answer", summary="summary", rationale="because", confidence=0.9, key_quote="quote")
    return AnswerInterpretation(**{**base, **kw})


def interview(interpretations, codes=("Q1", "Q2"), answers=None, in_scope=None, document_answers=None):
    queue = list(interpretations)
    tracer = TraceRecorder()
    nodes = InterviewNodes(
        Deps(
            llm=FakeLLM({"interpret_answer": lambda _user: queue.pop(0)}),
            kb=KB,
            tracer=tracer,
            document_answers=document_answers or {},
        )
    )
    state = initial_state("org", "a1", list(codes), in_scope_control_codes=in_scope)
    state = run_scripted(nodes, state, answers or ["answer"] * len(interpretations))
    statuses = [trace for trace in tracer.records if trace.decision_type == "status_assessed"]
    return state, statuses


def test_a_later_answer_is_combined_with_the_earlier_one_instead_of_replacing_it():
    state, statuses = interview(
        [I(category="no", summary="Nobody reviews access."), I(category="partial", specificity="detailed",
                                                                summary="HR tells IT about some leavers.")]
    )

    first, combined, new_control = statuses
    assert first.control_ids == ["PR.AA-05"] and first.output["status"] == "not_implemented"
    # PR.AA-05 gets one status from both answers.
    assert combined.control_ids == ["PR.AA-05"]
    assert combined.prompt_id == aggregation.RULE_ID and combined.prompt_version == aggregation.RULE_VERSION
    assert combined.output["status"] == "partially_implemented"
    assert combined.output["question_code"] == "Q2"
    assert combined.requires_human_review is True
    assert combined.output["summary"] == "Q1: Nobody reviews access. Q2: HR tells IT about some leavers."
    assert combined.output["combined_from"] == [
        {"question_code": "Q1", "status": "not_implemented", "reason": "The participant states the control does not exist."},
        {"question_code": "Q2", "status": "partially_implemented", "reason": "The participant describes what is missing."},
    ]
    # It cites the turns of both answers.
    assert combined.output["supporting_turns"] == [2, 4]
    assert [source.ref for source in combined.sources] == ["turn:2", "turn:4"]
    # PR.AA-01 has only Q2's answer, so it keeps Q2's own status and rule.
    assert new_control.control_ids == ["PR.AA-01"]
    assert new_control.output["status"] == "partially_implemented"
    assert new_control.prompt_id == "rule:partial_detailed"
    assert "combined_from" not in new_control.output
    # The state keeps every question's own result, which later combinations start from.
    assert state["results"]["Q2"]["status"] == "partially_implemented"
    assert state["results"]["Q2"]["control_ids"] == ["PR.AA-05", "PR.AA-01"]


def test_answers_that_agree_are_combined_without_review():
    _, statuses = interview([I(category="no"), I(category="no")])

    combined = statuses[1]
    assert combined.output["status"] == "not_implemented"
    assert combined.requires_human_review is False
    assert combined.output["evidence_pending"] is False


def test_a_third_answer_is_combined_with_both_earlier_ones():
    _, statuses = interview(
        [I(category="no"), I(category="no"), I(category="partial", specificity="detailed")],
        codes=("Q1", "Q2", "Q3"),
    )

    last = statuses[-1]
    assert last.control_ids == ["PR.AA-05"]
    assert [item["question_code"] for item in last.output["combined_from"]] == ["Q1", "Q2", "Q3"]
    assert last.output["status"] == "partially_implemented"
    assert last.output["supporting_turns"] == [2, 4, 6]


def test_without_an_earlier_answer_the_question_closes_exactly_as_before():
    _, statuses = interview([I(category="no")], codes=("Q2",))

    (only,) = statuses
    assert only.control_ids == ["PR.AA-05", "PR.AA-01"]
    assert only.prompt_id == "rule:no"
    assert "combined_from" not in only.output


def test_out_of_scope_controls_are_not_combined():
    _, statuses = interview([I(category="no"), I(category="partial", specificity="detailed")], in_scope=["PR.AA-05"])

    assert [trace.control_ids for trace in statuses] == [["PR.AA-05"], ["PR.AA-05"]]
    assert statuses[1].prompt_id == aggregation.RULE_ID


DOCUMENT_REF = "document_span:11111111-1111-1111-1111-111111111111#page=3"
ACCESS_REVIEW_DOCUMENT = DocumentAnswer(
    proposal_id="11111111-0000-0000-0000-000000000001",
    state="confirmed",
    control_code="PR.AA-05",
    file_name="access-policy.pdf",
    reference=DOCUMENT_REF,
    excerpt="Access is reviewed every quarter.",
    text="Our access-policy.pdf (p. 3) states the review.",
)


def test_the_combined_result_cites_a_document_accepted_for_an_earlier_question():
    state, statuses = interview(
        [I(category="no"), I(category="no")],
        document_answers={"PR.AA-05": [ACCESS_REVIEW_DOCUMENT]},
    )

    recorded = state["answer_sources"]["Q1"]
    assert [source["ref"] for source in recorded["turns"]] == ["turn:2"]
    assert recorded["documents"] == [
        {"control_code": "PR.AA-05", "source": {"type": "document_span", "ref": DOCUMENT_REF,
                                                "excerpt": "Access is reviewed every quarter."}}
    ]
    combined = next(trace for trace in statuses[1:] if trace.prompt_id == aggregation.RULE_ID)
    assert combined.control_ids == ["PR.AA-05"]
    # The document is cited once: Q1 showed it, and Q2 combines with that answer (AGRC-228).
    assert [source.ref for source in combined.sources] == ["turn:2", DOCUMENT_REF, "turn:4"]
    assert combined.requires_human_review is True  # an answer reached with a document is always reviewed


def test_a_document_for_one_subcategory_does_not_affect_the_other_one():
    # Q2 maps to PR.AA-05 and PR.AA-01; the accepted document answer is about PR.AA-05 only.
    _, statuses = interview(
        [I(category="no"), I(category="no")],
        document_answers={"PR.AA-05": [ACCESS_REVIEW_DOCUMENT]},
    )

    q2 = {tuple(trace.control_ids): trace for trace in statuses[1:]}
    assert set(q2) == {("PR.AA-05",), ("PR.AA-01",)}
    assert [source.ref for source in q2[("PR.AA-01",)].sources] == ["turn:4"]
    assert q2[("PR.AA-01",)].requires_human_review is False
    assert q2[("PR.AA-01",)].output["requires_human_review"] is False
    assert q2[("PR.AA-05",)].requires_human_review is True


def test_without_earlier_answers_a_document_still_only_counts_for_its_subcategory():
    _, statuses = interview(
        [I(category="no")], codes=("Q2",), document_answers={"PR.AA-05": [ACCESS_REVIEW_DOCUMENT]}
    )

    by_controls = {tuple(trace.control_ids): trace for trace in statuses}
    assert set(by_controls) == {("PR.AA-05",), ("PR.AA-01",)}
    assert DOCUMENT_REF in [source.ref for source in by_controls[("PR.AA-05",)].sources]
    assert by_controls[("PR.AA-05",)].requires_human_review is True
    assert DOCUMENT_REF not in [source.ref for source in by_controls[("PR.AA-01",)].sources]
    assert by_controls[("PR.AA-01",)].requires_human_review is False
    # Both results rest on the same answer and rule.
    assert {trace.prompt_id for trace in statuses} == {"rule:no"}


def test_an_earlier_document_about_another_subcategory_is_not_cited_in_a_combination():
    # Q2 (PR.AA-05, PR.AA-01) is answered with a document for PR.AA-05; Q3 maps to PR.AA-05 only,
    # and Q2's document is about PR.AA-05, so it is cited there. A document for PR.AA-01 is not.
    other = ACCESS_REVIEW_DOCUMENT.model_copy(
        update={"proposal_id": "11111111-0000-0000-0000-000000000002", "control_code": "PR.AA-01",
                "reference": "document_span:22222222-2222-2222-2222-222222222222"}
    )
    _, statuses = interview(
        [I(category="no"), I(category="no")],
        codes=("Q2", "Q3"),
        document_answers={"PR.AA-01": [other]},
    )

    combined = next(trace for trace in statuses if trace.prompt_id == aggregation.RULE_ID)
    assert combined.control_ids == ["PR.AA-05"]
    assert [source.ref for source in combined.sources] == ["turn:2", "turn:4"]
    assert combined.requires_human_review is False


def test_an_answer_closed_before_its_sources_were_recorded_still_cites_its_turns():
    queue = [I(category="no"), I(category="no")]
    tracer = TraceRecorder()
    nodes = InterviewNodes(Deps(llm=FakeLLM({"interpret_answer": lambda _u: queue.pop(0)}), kb=KB, tracer=tracer))
    state = run_scripted(nodes, initial_state("org", "a1", ["Q1"]), ["No"])
    # A checkpoint from before this change has results but no answer_sources.
    state.pop("answer_sources")
    state["results"]["Q1"]["requires_human_review"] = True
    state["question_codes"] = ["Q1", "Q2"]
    state = run_scripted(nodes, state, ["No"])

    (combined,) = [trace for trace in tracer.records if trace.prompt_id == aggregation.RULE_ID]
    assert [source.ref for source in combined.sources] == ["turn:2", "turn:4"]
    # Its review flag is still taken into account.
    assert combined.requires_human_review is True


# --- Answers from an earlier session (AGRC-260) --------------------------------------------------


def test_answers_from_an_earlier_session_come_first_when_a_later_question_combines():
    """Q1 was answered in an earlier session; Q3 combines with Q1 and with Q2 of this session.

    The earlier session's answer was given first, so it comes first, and its turn is cited by the
    saved id it has in the database.
    """
    first_state, _ = interview([I(category="no", summary="Nobody reviews access.")], codes=("Q1",))
    earlier = {
        "Q1": {
            "result": {**first_state["results"]["Q1"], "supporting_turns": []},
            "sources": {**first_state["answer_sources"]["Q1"], "turns": [
                {"type": "interview_turn", "ref": "interview_turn:00000000-0000-0000-0000-000000000002"}
            ]},
        }
    }
    queue = [I(category="no", summary="Still nobody."), I(category="no", summary="No review at all.")]
    tracer = TraceRecorder()
    nodes = InterviewNodes(Deps(llm=FakeLLM({"interpret_answer": lambda _user: queue.pop(0)}), kb=KB, tracer=tracer))
    state = initial_state("org", "a1", ["Q2", "Q3"], skipped_question_codes=["Q1"], earlier_answers=earlier)

    run_scripted(nodes, state, ["No", "No"])

    combined = [trace for trace in tracer.records if trace.output.get("question_code") == "Q3"]
    [q3] = combined
    assert [item["question_code"] for item in q3.output["combined_from"]] == ["Q1", "Q2", "Q3"]
    assert q3.sources[0].ref == "interview_turn:00000000-0000-0000-0000-000000000002"
    assert q3.requires_human_review is False  # the three answers agree
