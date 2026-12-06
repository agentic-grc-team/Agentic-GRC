"""AGRC-262: a fallback trace says why the model was not used (timeout, unavailable, invalid output)."""

import json

import pytest
from pydantic import BaseModel

from app.agent.llm import (
    FAILURE_INVALID_OUTPUT,
    FAILURE_TIMEOUT,
    FAILURE_UNAVAILABLE,
    CallMeta,
    CallTimings,
    FakeLLM,
    LLMError,
    OllamaLLM,
    failure_reason,
)
from app.agent.nodes import initial_state
from app.agent.schemas import FollowUpQuestion
from tests.agent.helpers import run_scripted
from tests.agent.test_interview_flow import I, make


class ReadTimeout(Exception):
    """Same class name as httpx's, which the ollama client raises when the timeout passes."""


class Answer(BaseModel):
    value: str


class FakeClient:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)

    def chat(self, **_kwargs):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return {"message": {"content": outcome}}


def ollama_with(client, retries=1):
    # Skips __init__, which imports the ollama package; the call path under test is structured().
    llm = object.__new__(OllamaLLM)
    llm.model_name, llm.retries, llm.keep_alive, llm.num_predict = "llama3.1:8b", retries, "-1m", 320
    llm._client = client
    return llm


def call(llm):
    return llm.structured(prompt_id="p", prompt_version="1", system="s", user="u", schema=Answer)


# --- The client says why it failed --------------------------------------------------------------


def test_a_timeout_is_reported_as_timeout_with_the_time_spent():
    with pytest.raises(LLMError) as raised:
        call(ollama_with(FakeClient(ReadTimeout("timed out"))))

    assert raised.value.reason == FAILURE_TIMEOUT
    assert raised.value.elapsed_ms is not None and raised.value.elapsed_ms >= 0


def test_an_unreachable_model_is_reported_as_unavailable():
    with pytest.raises(LLMError) as raised:
        call(ollama_with(FakeClient(ConnectionError("connection refused"))))

    assert raised.value.reason == FAILURE_UNAVAILABLE


def test_invalid_output_after_the_retries_is_reported_as_invalid_output():
    with pytest.raises(LLMError) as raised:
        call(ollama_with(FakeClient("not json", "{}"), retries=1))

    assert raised.value.reason == FAILURE_INVALID_OUTPUT
    assert "not json" not in str(raised.value)  # model output never reaches the message


def test_a_valid_answer_after_a_retry_is_not_a_failure():
    obj, meta = call(ollama_with(FakeClient("not json", json.dumps({"value": "ok"}))))

    assert obj.value == "ok"
    assert meta.attempts == 2


@pytest.mark.parametrize(
    "error, reason",
    [
        (TimeoutError(), FAILURE_TIMEOUT),
        (ReadTimeout(), FAILURE_TIMEOUT),
        (RuntimeError("connection refused"), FAILURE_UNAVAILABLE),
    ],
)
def test_failure_reason(error, reason):
    assert failure_reason(error) == reason


def test_a_timeout_wrapped_by_the_client_is_still_a_timeout():
    try:
        try:
            raise ReadTimeout("read timed out")
        except ReadTimeout as inner:
            raise RuntimeError("request failed") from inner
    except RuntimeError as outer:
        assert failure_reason(outer) == FAILURE_TIMEOUT


# --- The interpretation trace keeps the reason ------------------------------------------------


def interpret_with(handler):
    llm = FakeLLM({
        "interpret_answer": handler,
        "clarify_question": lambda _u: FollowUpQuestion(question="Could you say more about that?"),
        "generate_follow_up": lambda _u: FollowUpQuestion(question="Could you say more about that?"),
    })
    nodes, tracer = make(llm)
    run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["We use MFA for admins."])
    return tracer.records[0]


def test_a_timed_out_interpretation_records_the_reason_and_the_time():
    trace = interpret_with(lambda _u: LLMError("timed out", reason=FAILURE_TIMEOUT, elapsed_ms=60012))

    assert trace.fallback_used is True
    assert trace.prompt_id == "rule:keyword_fallback"
    assert trace.latency_ms == 60012
    assert trace.output["fallback"] == {"reason": "timeout", "elapsed_ms": 60012, "model_name": "fake"}
    assert "model timed out" in trace.rationale


@pytest.mark.parametrize(
    "error, note",
    [
        (LLMError("bad json", reason=FAILURE_INVALID_OUTPUT, elapsed_ms=900), "model output was invalid"),
        (RuntimeError("connection refused"), "model unavailable"),
    ],
)
def test_other_failures_are_told_apart(error, note):
    trace = interpret_with(lambda _u: error)

    assert trace.output["fallback"]["reason"] in ("invalid_output", "unavailable")
    assert note in trace.rationale
    assert "connection refused" not in json.dumps(trace.output)


class TimedLLM(FakeLLM):
    def structured(self, *, prompt_id, prompt_version, system, user, schema):
        obj, _ = super().structured(
            prompt_id=prompt_id, prompt_version=prompt_version, system=system, user=user, schema=schema
        )
        timings = CallTimings(load_ms=3, prompt_tokens=1800, prompt_ms=21000, output_tokens=90, generation_ms=6000)
        return obj, CallMeta("llama3.1:8b", prompt_id, prompt_version, 27100, 1, timings)


def test_a_model_call_records_where_its_time_went():
    llm = TimedLLM({"interpret_answer": lambda _u: I(category="no")})
    nodes, tracer = make(llm)
    run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["No."])
    trace = tracer.records[0]

    assert trace.fallback_used is False
    assert trace.latency_ms == 27100
    assert "fallback" not in trace.output
    assert trace.output["model_timings"] == {
        "load_ms": 3,
        "prompt_tokens": 1800,
        "prompt_ms": 21000,
        "output_tokens": 90,
        "generation_ms": 6000,
        "attempts": 1,
    }
