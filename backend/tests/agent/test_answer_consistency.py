"""Contradictions between answers in the same interview session (HU-07, AGRC-197). No database."""

import pytest
from pydantic import ValidationError

from app.agent import consistency
from app.agent.consistency import find_contradictions
from app.agent.llm import FakeLLM
from app.agent.nodes import Deps, InterviewNodes, initial_state
from app.agent.schemas import AnswerInterpretation, ConsistencyRule, KnowledgeBase
from app.agent.trace import TraceRecorder
from app.services.knowledge_bases import load_knowledge_base
from tests.agent.helpers import run_scripted

CSF = load_knowledge_base("csf-0.3")
POLICY_REVIEWED = next(rule for rule in CSF.consistency_rules if rule.id == "policy-reviewed-needs-policy")
INVENTORY_RECONCILED = next(
    rule for rule in CSF.consistency_rules if rule.id == "inventory-reconciled-needs-inventory"
)


# --- The rules in the knowledge base ---------------------------------------------------------


def test_csf_0_3_has_the_seven_rules_the_po_approved():
    assert {(rule.question, tuple(rule.requires_any)) for rule in CSF.consistency_rules} == {
        ("ISM-03", ("ISM-01",)),
        ("ISM-02", ("ISM-01",)),
        ("AST-03", ("AST-01", "AST-02")),
        ("AST-04", ("AST-01", "AST-02")),
        ("BCM-02", ("BCM-01",)),
        ("RAC-01", ("IAM-01",)),
        ("LOG-02", ("LOG-01", "NET-01", "END-02")),
    }
    assert all(rule.confirmation == "provisional" and rule.justification for rule in CSF.consistency_rules)


def test_the_demo_knowledge_base_has_no_rules():
    assert load_knowledge_base("demo-0.2").consistency_rules == []


def kb_with_rules(*rules):
    data = CSF.model_dump(mode="json")
    data["consistency_rules"] = list(rules)
    return data


@pytest.mark.parametrize(
    "rule, message",
    [
        ({"id": "r", "question": "ISM-02", "requires_any": ["XX-01"], "justification": "j"}, "unknown questions: XX-01"),
        ({"id": "r", "question": "ISM-02", "requires_any": ["ISM-02"], "justification": "j"}, "depend on itself"),
        ({"id": "r", "question": "ISM-02", "requires_any": ["ISM-01", "ISM-01"], "justification": "j"}, "more than once"),
        ({"id": "r", "question": "ISM-02", "requires_any": ["ISM-01"], "justification": " "}, "needs a justification"),
        (
            {"id": "r", "question": "ISM-02", "requires_any": ["ISM-01"], "justification": "j", "confirmation": "client_confirmed"},
            "needs confirmed_on",
        ),
    ],
)
def test_an_invalid_rule_is_refused(rule, message):
    with pytest.raises(ValidationError, match=message):
        KnowledgeBase.model_validate(kb_with_rules(rule))


def test_rule_ids_must_be_unique():
    rule = {"id": "r", "question": "ISM-02", "requires_any": ["ISM-01"], "justification": "j"}
    with pytest.raises(ValidationError, match="ids must be unique"):
        KnowledgeBase.model_validate(kb_with_rules(rule, rule))


# --- find_contradictions -----------------------------------------------------------------------


def test_an_answer_in_place_with_its_requirement_not_in_place_is_a_contradiction():
    statuses = {"ISM-01": "not_implemented", "ISM-02": "partially_implemented"}

    (found,) = find_contradictions([POLICY_REVIEWED], statuses, "ISM-02", asked=["ISM-01", "ISM-02"])

    assert found.dependent == ("ISM-02", "partially_implemented")
    assert found.required == (("ISM-01", "not_implemented"),)


@pytest.mark.parametrize(
    "dependent, required",
    [
        ("not_implemented", "not_implemented"),  # both not in place: consistent
        ("partially_implemented", "partially_implemented"),
        ("implemented", "implemented"),
        ("not_assessed", "not_implemented"),  # an unknown answer is not evidence of anything
        ("implemented", "not_assessed"),
        ("implemented", "not_applicable"),
    ],
)
def test_answers_that_can_both_be_true_are_not_a_contradiction(dependent, required):
    statuses = {"ISM-01": required, "ISM-02": dependent}

    assert find_contradictions([POLICY_REVIEWED], statuses, "ISM-02", asked=["ISM-01", "ISM-02"]) == []


def test_it_is_found_whichever_answer_comes_last():
    statuses = {"ISM-02": "implemented", "ISM-01": "not_implemented"}

    found = find_contradictions([POLICY_REVIEWED], statuses, "ISM-01", asked=["ISM-02", "ISM-01"])

    assert [item.dependent for item in found] == [("ISM-02", "implemented")]


def test_one_required_answer_in_place_is_enough():
    statuses = {"AST-01": "not_implemented", "AST-02": "partially_implemented", "AST-03": "implemented"}

    assert find_contradictions([INVENTORY_RECONCILED], statuses, "AST-03", asked=list(statuses)) == []


def test_a_rule_waits_until_every_asked_question_is_answered_and_is_found_once():
    asked = ["AST-03", "AST-01", "AST-02"]
    closed = {}
    found = []
    for code, status in [("AST-03", "implemented"), ("AST-01", "not_implemented"), ("AST-02", "not_implemented")]:
        closed[code] = status
        found += find_contradictions([INVENTORY_RECONCILED], closed, code, asked)

    assert len(found) == 1
    assert found[0].required == (("AST-01", "not_implemented"), ("AST-02", "not_implemented"))


def test_a_required_question_that_is_not_asked_is_ignored():
    statuses = {"AST-01": "not_implemented", "AST-03": "implemented"}

    (found,) = find_contradictions([INVENTORY_RECONCILED], statuses, "AST-03", asked=["AST-01", "AST-03"])
    assert found.required == (("AST-01", "not_implemented"),)
    # With none of its required questions asked, a rule says nothing.
    assert find_contradictions([INVENTORY_RECONCILED], {"AST-03": "implemented"}, "AST-03", asked=["AST-03"]) == []



@pytest.mark.parametrize(("earlier", "found"), [("implemented", 0), ("partially_implemented", 0), ("not_implemented", 1)])
def test_a_required_answer_from_an_earlier_session_in_place_means_the_rule_holds(earlier, found):
    # AGRC-260: AST-01 was answered in an earlier session, so this session does not ask it, but its
    # status is known. Only AST-02 is asked here, and it is not in place.
    statuses = {"AST-01": earlier, "AST-02": "not_implemented", "AST-03": "implemented"}

    contradictions = find_contradictions([INVENTORY_RECONCILED], statuses, "AST-03", asked=["AST-02", "AST-03"])
    assert len(contradictions) == found
    # An earlier session's answer never starts a contradiction on its own (same session only).
    assert all(item.required == (("AST-02", "not_implemented"),) for item in contradictions)

def test_an_answer_outside_the_rule_does_not_trigger_it():
    statuses = {"ISM-01": "not_implemented", "ISM-02": "implemented", "AST-01": "not_implemented"}

    assert find_contradictions([POLICY_REVIEWED], statuses, "AST-01", asked=list(statuses)) == []


# --- In the interview --------------------------------------------------------------------------


def interpretation(category, specificity="detailed"):
    return AnswerInterpretation(
        intent="answer",
        category=category,
        specificity=specificity,
        summary="summary",
        rationale="because",
        confidence=0.9,
        key_quote="quote",
    )


def interview(codes, categories):
    """Run the csf-0.3 questions `codes`, the model reading each answer as `categories[code]`."""
    texts = {code: CSF.get(code).text for code in codes}

    def interpret(user_prompt):
        code = next(code for code, text in texts.items() if text in user_prompt)
        return interpretation(categories[code])

    tracer = TraceRecorder()
    nodes = InterviewNodes(
        Deps(llm=FakeLLM({"interpret_answer": interpret}), kb=CSF, tracer=tracer)
    )
    state = run_scripted(nodes, initial_state("org", "a1", codes), [f"answer {code}" for code in codes])
    return state, tracer


def contradiction_traces(tracer):
    return [record for record in tracer.records if record.decision_type == "contradiction_detected"]


def test_the_interview_records_the_contradiction_and_sends_the_later_answer_to_review():
    state, tracer = interview(["ISM-01", "ISM-02"], {"ISM-01": "no", "ISM-02": "partial"})

    assert state["results"]["ISM-01"]["status"] == "not_implemented"
    assert state["results"]["ISM-02"]["status"] == "partially_implemented"
    assert state["results"]["ISM-01"]["requires_human_review"] is False
    assert state["results"]["ISM-02"]["requires_human_review"] is True

    (trace,) = contradiction_traces(tracer)
    assert trace.prompt_id == consistency.RULE_ID
    assert trace.model_name is None
    assert trace.requires_human_review is True
    assert set(trace.control_ids) == {"GV.PO-01", "GV.PO-02"}
    assert trace.output["kind"] == "answer_vs_answer"
    assert trace.output["rule_id"] == "policy-reviewed-needs-policy"
    assert trace.output["dependent"] == {
        "question_code": "ISM-02",
        "question": CSF.get("ISM-02").text,
        "status": "partially_implemented",
        "source_count": 1,
    }
    assert [side["question_code"] for side in trace.output["required"]] == ["ISM-01"]
    # The dependent answer's turn first, then the required answer's.
    assert [source.ref for source in trace.sources] == ["turn:4", "turn:2"]
    assert trace.rationale.startswith(
        "ISM-02 was answered partially implemented, but ISM-01 was answered not implemented."
    )
    # The status of each answer is unchanged.
    status_traces = [r for r in tracer.records if r.decision_type == "status_assessed"]
    assert {r.output["question_code"]: r.output["status"] for r in status_traces} == {
        "ISM-01": "not_implemented",
        "ISM-02": "partially_implemented",
    }


def test_the_contradiction_is_found_in_the_other_order_too():
    state, tracer = interview(["ISM-02", "ISM-01"], {"ISM-01": "no", "ISM-02": "partial"})

    (trace,) = contradiction_traces(tracer)
    assert trace.output["dependent"]["question_code"] == "ISM-02"
    # The answer that completed the contradiction goes to review.
    assert state["results"]["ISM-01"]["requires_human_review"] is True
    assert state["results"]["ISM-02"]["requires_human_review"] is False


def test_consistent_answers_record_nothing():
    state, tracer = interview(["ISM-01", "ISM-02"], {"ISM-01": "partial", "ISM-02": "partial"})

    assert contradiction_traces(tracer) == []
    assert state["results"]["ISM-02"]["requires_human_review"] is False


def combined_trace(tracer, question_code, control_id):
    (trace,) = [
        record
        for record in tracer.records
        if record.decision_type == "status_assessed"
        and record.output["question_code"] == question_code
        and record.output.get("combined_from")
        and record.control_ids == [control_id]
    ]
    return trace


@pytest.mark.parametrize(("backups", "review"), [("no", True), ("partial", False)])
def test_a_later_answer_combined_with_a_contradicted_answer_goes_to_review(backups, review):
    # BCM-02 contradicts BCM-01 only when there are no backups. BCM-04 is in no rule, but it shares
    # RC.RP-05 with BCM-02, so the status combined from both rests on an answer in doubt.
    state, tracer = interview(
        ["BCM-01", "BCM-02", "BCM-04"],
        {"BCM-01": backups, "BCM-02": "partial", "BCM-04": "partial"},
    )

    assert len(contradiction_traces(tracer)) == (1 if review else 0)
    assert state["results"]["BCM-04"]["requires_human_review"] is False
    trace = combined_trace(tracer, "BCM-04", "RC.RP-05")
    assert [item["question_code"] for item in trace.output["combined_from"]] == ["BCM-02", "BCM-04"]
    assert trace.requires_human_review is review
    assert trace.output["requires_human_review"] is review
