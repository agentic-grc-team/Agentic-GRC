"""An accepted document answer is shown once per session, on its strongest question (AGRC-228)."""

from app.agent.llm import FakeLLM
from app.agent.nodes import Deps, InterviewNodes, initial_state
from app.agent.schemas import AnswerInterpretation, DocumentAnswer, KnowledgeBase
from app.agent.trace import TraceRecorder
from tests.agent.helpers import run_scripted


def question(code, *mappings):
    return {
        "code": code,
        "module": "Access",
        "text": f"Question {code}?",
        "intent": "Find out.",
        "detail_needed": "Which systems.",
        "clarification": "Explained.",
        "mappings": [
            {"node_code": control, "justification": "Because.", "confidence": confidence}
            for control, confidence in mappings
        ],
    }


# PR.AA-05 is informed by three questions; Q2 and Q3 map to it most strongly.
KB = KnowledgeBase.model_validate(
    {
        "kb_version": "test-0.1",
        "questions": [
            question("Q1", ("PR.AA-05", 0.6), ("PR.AA-01", 0.85)),
            question("Q2", ("PR.AA-05", 0.9)),
            question("Q3", ("PR.AA-05", 0.9)),
        ],
    }
)
EXCERPT = "Access rights are reviewed every quarter."
REVIEW_DOCUMENT = DocumentAnswer(
    proposal_id="11111111-0000-0000-0000-000000000005",
    state="confirmed",
    control_code="PR.AA-05",
    file_name="access-policy.pdf",
    reference="document_span:22222222-2222-2222-2222-222222222222#page=1",
    excerpt=EXCERPT,
    text=f'Our access-policy.pdf (p. 1) states: "{EXCERPT}"',
)


def no(**kw):
    base = dict(intent="answer", category="no", summary="No.", rationale="r", confidence=0.9, key_quote="No")
    return AnswerInterpretation(**{**base, **kw})


def shown_questions(codes):
    """The question turns the agent asked, by question code, after answering "no" to each."""
    nodes = InterviewNodes(
        Deps(
            llm=FakeLLM({"interpret_answer": lambda _user: no()}),
            kb=KB,
            tracer=TraceRecorder(),
            document_answers={"PR.AA-05": [REVIEW_DOCUMENT]},
        )
    )
    state = run_scripted(nodes, initial_state("org", "a1", list(codes)), ["No."] * len(codes))
    asked = [turn["content"] for turn in state["turns"] if turn["speaker"] == "agent"]
    return {code: text for code, text in zip(codes, asked)}, state


def test_the_answer_is_shown_once_on_the_question_that_maps_to_it_most_strongly():
    asked, state = shown_questions(["Q1", "Q2", "Q3"])

    assert EXCERPT not in asked["Q1"]  # a side mapping (0.6)
    assert EXCERPT in asked["Q2"]  # the strongest mapping, earliest on a tie with Q3
    assert EXCERPT not in asked["Q3"]


def test_a_later_question_still_combines_with_the_answer_it_did_not_show_again():
    _asked, state = shown_questions(["Q1", "Q2", "Q3"])

    recorded = state["answer_sources"]
    assert [document["control_code"] for document in recorded["Q2"]["documents"]] == ["PR.AA-05"]
    assert recorded["Q3"]["documents"] == []


def test_when_the_strongest_question_is_not_in_the_session_the_next_one_shows_it():
    # An earlier session already answered Q2, so this session asks Q1 and Q3 only.
    asked, _state = shown_questions(["Q1", "Q3"])

    assert EXCERPT not in asked["Q1"]
    assert EXCERPT in asked["Q3"]


def test_a_side_mapping_shows_it_when_no_other_question_maps_to_the_subcategory():
    asked, _state = shown_questions(["Q1"])

    assert EXCERPT in asked["Q1"]
