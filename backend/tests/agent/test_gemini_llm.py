"""ADR 0005: the Gemini client — request shape, answer parsing, failure reasons and secrecy."""

import json

import httpx
import pytest
from pydantic import BaseModel

from app.agent.llm import (
    FAILURE_INVALID_OUTPUT,
    FAILURE_TIMEOUT,
    FAILURE_UNAVAILABLE,
    GeminiLLM,
    LLMError,
)

KEY = "gemini-key-must-not-leak"


class Answer(BaseModel):
    value: str


def _ok(text: str, **usage) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 9, **usage},
        },
    )


def _client(*responses, seen=None, **kwargs) -> GeminiLLM:
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    kwargs.setdefault("retries", 1)
    return GeminiLLM("gemini-test-flash", KEY, 5, transport=httpx.MockTransport(handler), **kwargs)


def _call(llm: GeminiLLM):
    return llm.structured(
        prompt_id="interpret", prompt_version="v9", system="be brief", user="we use MFA", schema=Answer
    )


def test_request_sends_prompts_schema_and_key_in_header():
    seen = []
    llm = _client(_ok('{"value": "yes"}'), seen=seen, thinking_level="low", max_output_tokens=1024)

    obj, meta = _call(llm)

    assert obj == Answer(value="yes")
    request = seen[0]
    assert request.url.path == "/v1beta/models/gemini-test-flash:generateContent"
    assert request.url.query == b""  # the key never goes in the URL
    assert request.headers["x-goog-api-key"] == KEY
    body = json.loads(request.content)
    assert body["systemInstruction"] == {"parts": [{"text": "be brief"}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": "we use MFA"}]}]
    config = body["generationConfig"]
    assert config["temperature"] == 0
    assert config["maxOutputTokens"] == 1024
    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"] == Answer.model_json_schema()
    assert config["thinkingConfig"] == {"thinkingLevel": "low"}
    assert (meta.model_name, meta.prompt_id, meta.prompt_version, meta.attempts) == (
        "gemini-test-flash",
        "interpret",
        "v9",
        1,
    )


def test_no_thinking_config_when_unset():
    seen = []
    _call(_client(_ok('{"value": "x"}'), seen=seen))
    assert "thinkingConfig" not in json.loads(seen[0].content)["generationConfig"]


def test_token_counts_go_into_the_timings():
    _obj, meta = _call(_client(_ok('{"value": "x"}', thoughtsTokenCount=40)))
    assert meta.timings.prompt_tokens == 120
    assert meta.timings.output_tokens == 9
    assert meta.timings.thinking_tokens == 40
    assert meta.timings.prompt_ms is None and meta.timings.load_ms is None


def test_reasoning_parts_are_not_part_of_the_answer():
    response = httpx.Response(
        200,
        json={
            "candidates": [
                {"content": {"parts": [{"text": "thinking...", "thought": True}, {"text": '{"value": "ok"}'}]}}
            ]
        },
    )
    obj, _meta = _call(_client(response))
    assert obj.value == "ok"


def test_malformed_answer_is_retried_then_accepted():
    obj, meta = _call(_client(_ok("not json"), _ok('{"value": "second"}')))
    assert obj.value == "second"
    assert meta.attempts == 2


@pytest.mark.parametrize(
    "bad",
    [
        _ok('{"value": '),  # cut off at maxOutputTokens
        httpx.Response(200, json={"candidates": []}),  # blocked
        httpx.Response(200, content=b"<html>"),
    ],
)
def test_invalid_output_after_retries(bad):
    second = httpx.Response(bad.status_code, content=bad.content, headers=bad.headers)
    with pytest.raises(LLMError) as raised:
        _call(_client(bad, second))
    assert raised.value.reason == FAILURE_INVALID_OUTPUT
    assert raised.value.elapsed_ms is not None


def test_timeout_is_reported_as_timeout():
    with pytest.raises(LLMError) as raised:
        _call(_client(httpx.ReadTimeout("slow")))
    assert raised.value.reason == FAILURE_TIMEOUT


@pytest.mark.parametrize("status", [400, 403, 429, 500, 503])
def test_http_errors_are_unavailable_and_keep_no_body(status):
    response = httpx.Response(status, json={"error": {"message": f"echo we use MFA {KEY}"}})
    with pytest.raises(LLMError) as raised:
        _call(_client(response))
    assert raised.value.reason == FAILURE_UNAVAILABLE
    assert str(raised.value) == f"Model call failed (HTTP {status})."
    assert KEY not in str(raised.value) and "MFA" not in str(raised.value)


def test_http_errors_are_not_retried():
    seen = []
    with pytest.raises(LLMError):
        _call(_client(httpx.Response(429), _ok('{"value": "x"}'), seen=seen))
    assert len(seen) == 1


def test_key_is_not_in_repr_or_error_messages():
    llm = _client(httpx.ConnectError("down"))
    with pytest.raises(LLMError) as raised:
        _call(llm)
    assert KEY not in repr(llm) and KEY not in str(raised.value)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"api_key": "  "}, "GEMINI_API_KEY"),
        ({"model_name": "../files/x"}, "model name"),
        ({"model_name": "gemini?key=1"}, "model name"),
        ({"thinking_level": "max"}, "thinking level"),
    ],
)
def test_construction_rejects_bad_settings(kwargs, message):
    args = {"model_name": "gemini-test-flash", "api_key": KEY, "timeout_s": 5, **kwargs}
    with pytest.raises(ValueError, match=message):
        GeminiLLM(**args)


def test_warm_up_has_nothing_to_load():
    assert _client().warm_up() == 0
