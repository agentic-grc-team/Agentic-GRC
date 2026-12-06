"""LLM access with structured output, timing and a degradation path (E0-04).

Every call returns the validated object plus metadata that goes into the trace.
If the model fails, times out or returns invalid JSON after the retries,
`LLMError` is raised and the caller uses its deterministic fallback.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable, Protocol, TypeVar
from urllib.parse import urlsplit

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


# Why a model call failed (AGRC-262): the trace keeps the reason so a timeout, an unreachable or
# failing model and an invalid answer can be told apart. Only this label is kept, never the
# exception text, which can contain endpoint URLs or model output.
FAILURE_TIMEOUT = "timeout"
FAILURE_UNAVAILABLE = "unavailable"
FAILURE_INVALID_OUTPUT = "invalid_output"


class LLMError(RuntimeError):
    def __init__(self, message: str = "", *, reason: str = FAILURE_UNAVAILABLE, elapsed_ms: int | None = None):
        super().__init__(message)
        self.reason = reason
        self.elapsed_ms = elapsed_ms


def failure_reason(error: Exception) -> str:
    """Timeout or unavailable, for an exception raised by the model client."""
    if isinstance(error, TimeoutError):
        return FAILURE_TIMEOUT
    # httpx (used by the ollama client) raises ReadTimeout, ConnectTimeout... and the client may wrap
    # them; checking the class names along the chain avoids importing httpx here.
    current: BaseException | None = error
    while current is not None:
        if "Timeout" in type(current).__name__:
            return FAILURE_TIMEOUT
        current = current.__cause__ or current.__context__
    return FAILURE_UNAVAILABLE


def ensure_secure_model_host(host: str) -> None:
    """Reject a non-loopback model host that does not use HTTPS.

    Interview answers, and the bearer token when one is set, would otherwise cross the
    network in cleartext. Loopback HTTP stays allowed for local development.
    """
    parsed = urlsplit(host.strip())
    if parsed.hostname not in LOOPBACK_HOSTS and parsed.scheme != "https":
        raise ValueError("A remote interview model host must use HTTPS.")


@dataclass
class CallTimings:
    """Where the time of one model call went, as reported by the provider (last attempt only).

    Ollama reports durations and token counts; Gemini reports only token counts.
    """

    load_ms: int | None  # loading the model into memory (near 0 when it is already warm)
    prompt_tokens: int | None
    prompt_ms: int | None  # reading the prompt (prefill)
    output_tokens: int | None
    generation_ms: int | None  # generating the answer
    thinking_tokens: int | None = None  # hosted models that reason before answering (Gemini)


@dataclass
class CallMeta:
    model_name: str
    prompt_id: str
    prompt_version: str
    latency_ms: int
    attempts: int
    timings: CallTimings | None = None


def _field(resp, name: str):
    # ollama returns a pydantic model that also supports item access; plain dicts appear in tests.
    try:
        return resp[name]
    except (KeyError, TypeError):
        return getattr(resp, name, None)


def _ns_to_ms(value) -> int | None:
    return int(value / 1_000_000) if isinstance(value, (int, float)) else None


def timings_from_response(resp) -> CallTimings:
    return CallTimings(
        load_ms=_ns_to_ms(_field(resp, "load_duration")),
        prompt_tokens=_field(resp, "prompt_eval_count"),
        prompt_ms=_ns_to_ms(_field(resp, "prompt_eval_duration")),
        output_tokens=_field(resp, "eval_count"),
        generation_ms=_ns_to_ms(_field(resp, "eval_duration")),
    )


class LLM(Protocol):
    model_name: str

    def structured(
        self, *, prompt_id: str, prompt_version: str, system: str, user: str, schema: type[T]
    ) -> tuple[T, CallMeta]: ...

    def warm_up(self) -> int | None: ...


class OllamaLLM:
    """Structured-output client for Ollama; data locality depends on the configured endpoint."""

    def __init__(
        self,
        model_name: str,
        host: str,
        timeout_s: float,
        retries: int = 1,
        keep_alive: str = "30m",
        num_predict: int = 320,
        api_key: str | None = None,
    ):
        # Checked here, at the one place every caller goes through (backend and scripts alike),
        # before any client exists that could send a request.
        ensure_secure_model_host(host)
        import ollama  # imported here so tests do not need the package

        self.model_name = model_name
        self.retries = retries
        self.keep_alive = keep_alive
        self.num_predict = num_predict
        api_key = api_key.strip() if api_key else None
        client_kwargs = {}
        if api_key:
            # Ollama has no authentication of its own: a remote endpoint sits behind a proxy
            # that checks this bearer token. The key is never logged or written to traces.
            client_kwargs["headers"] = {"Authorization": f"Bearer {api_key}"}
        self._client = ollama.Client(host=host, timeout=timeout_s, **client_kwargs)

    def warm_up(self) -> int | None:
        """Load the model into memory before the first turn. Returns the load time in ms, or None if it failed.

        Never raises: if Ollama is down, the interview still starts and the normal fallback applies.
        """
        start = time.perf_counter()
        try:
            self._client.generate(model=self.model_name, prompt="", keep_alive=self.keep_alive)
            return int((time.perf_counter() - start) * 1000)
        except Exception:
            return None

    def structured(self, *, prompt_id, prompt_version, system, user, schema):
        start = time.perf_counter()
        last_error: Exception | None = None
        for attempt in range(1, self.retries + 2):
            try:
                resp = self._client.chat(
                    model=self.model_name,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    format=schema.model_json_schema(),  # Ollama constrains the output to this schema
                    options={"temperature": 0, "num_predict": self.num_predict},
                    keep_alive=self.keep_alive,
                )
                obj = schema.model_validate_json(resp["message"]["content"])
                latency = int((time.perf_counter() - start) * 1000)
                timings = timings_from_response(resp)
                return obj, CallMeta(self.model_name, prompt_id, prompt_version, latency, attempt, timings)
            except ValidationError as e:  # malformed JSON: retry
                last_error = e
            except Exception as e:  # timeout, connection refused, model not pulled...
                raise LLMError(
                    f"Model call failed ({type(e).__name__}).",
                    reason=failure_reason(e),
                    elapsed_ms=int((time.perf_counter() - start) * 1000),
                ) from e
        # Validation errors can embed model output, which may repeat sensitive
        # participant content. Do not carry the raw validation detail into traces.
        raise LLMError(
            f"Invalid structured output after {self.retries + 1} attempts.",
            reason=FAILURE_INVALID_OUTPUT,
            elapsed_ms=int((time.perf_counter() - start) * 1000),
        ) from last_error


GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_THINKING_LEVELS = frozenset({"minimal", "low", "medium", "high"})
_GEMINI_MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def _gemini_text(body: dict) -> str | None:
    """The answer text of a generateContent response, or None if the model gave none (e.g. blocked)."""
    candidates = body.get("candidates") or []
    if not candidates:
        return None
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
    return text or None


def gemini_timings(body: dict) -> CallTimings:
    usage = body.get("usageMetadata") or {}
    return CallTimings(
        load_ms=None,
        prompt_tokens=usage.get("promptTokenCount"),
        prompt_ms=None,
        output_tokens=usage.get("candidatesTokenCount"),
        generation_ms=None,
        thinking_tokens=usage.get("thoughtsTokenCount"),
    )


class GeminiLLM:
    """Structured-output client for the Gemini API (ADR 0005): synthetic data only.

    Selected only through AGRC_LLM_PROVIDER=gemini, which settings validation allows only with
    the transfer approvals and INTERVIEW_DATA_MODE=synthetic. The API key goes in a request
    header; it is never logged, put in an error message or written to traces, and neither is
    the response body, which may repeat what the participant wrote.
    """

    def __init__(
        self,
        model_name: str,
        api_key: str,
        timeout_s: float,
        retries: int = 1,
        max_output_tokens: int = 2048,
        thinking_level: str | None = None,
        transport=None,  # tests pass an httpx.MockTransport
    ):
        api_key = (api_key or "").strip()
        if not api_key:
            raise ValueError("The Gemini provider requires GEMINI_API_KEY.")
        if not _GEMINI_MODEL_NAME.fullmatch(model_name or ""):
            raise ValueError("The Gemini model name may contain only letters, digits, '.', '_' and '-'.")
        if thinking_level is not None and thinking_level not in GEMINI_THINKING_LEVELS:
            raise ValueError("The Gemini thinking level must be minimal, low, medium or high.")
        import httpx  # imported here so the agent tests do not need it

        self.model_name = model_name
        self.retries = retries
        self.max_output_tokens = max_output_tokens
        self.thinking_level = thinking_level
        self._client = httpx.Client(
            base_url=GEMINI_API_BASE,
            timeout=timeout_s,
            headers={"x-goog-api-key": api_key},
            transport=transport,
        )

    def warm_up(self) -> int | None:
        """Nothing to load: the model runs at Google. Returns 0 so callers treat it as ready."""
        return 0

    def _request(self, system: str, user: str, schema: type[BaseModel]) -> dict:
        generation_config = {
            "temperature": 0,
            "maxOutputTokens": self.max_output_tokens,
            "responseMimeType": "application/json",
            "responseJsonSchema": schema.model_json_schema(),
        }
        if self.thinking_level:
            generation_config["thinkingConfig"] = {"thinkingLevel": self.thinking_level}
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": generation_config,
        }

    def structured(self, *, prompt_id, prompt_version, system, user, schema):
        start = time.perf_counter()
        last_error: Exception | None = None
        payload = self._request(system, user, schema)
        for attempt in range(1, self.retries + 2):
            try:
                resp = self._client.post(f"/models/{self.model_name}:generateContent", json=payload)
            except Exception as e:  # timeout, DNS, connection refused...
                raise LLMError(
                    f"Model call failed ({type(e).__name__}).",
                    reason=failure_reason(e),
                    elapsed_ms=int((time.perf_counter() - start) * 1000),
                ) from e
            if resp.status_code != 200:
                # 400 bad request or model, 403 key, 429 quota, 5xx outage. Only the status
                # code is kept: the error body can quote the request.
                raise LLMError(
                    f"Model call failed (HTTP {resp.status_code}).",
                    reason=FAILURE_UNAVAILABLE,
                    elapsed_ms=int((time.perf_counter() - start) * 1000),
                )
            try:
                body = resp.json()
                text = _gemini_text(body)
                if text is None:
                    raise ValueError("The model returned no answer text.")
                obj = schema.model_validate_json(text)
            except (ValueError, ValidationError) as e:  # blocked, cut off or malformed JSON: retry
                last_error = e
                continue
            latency = int((time.perf_counter() - start) * 1000)
            return obj, CallMeta(self.model_name, prompt_id, prompt_version, latency, attempt, gemini_timings(body))
        raise LLMError(
            f"Invalid structured output after {self.retries + 1} attempts.",
            reason=FAILURE_INVALID_OUTPUT,
            elapsed_ms=int((time.perf_counter() - start) * 1000),
        ) from last_error


class FakeLLM:
    """Deterministic stand-in for tests: a function per prompt_id returns the object."""

    model_name = "fake"

    def __init__(self, handlers: dict[str, Callable[[str], BaseModel | Exception]]):
        self.handlers = handlers
        self.calls: list[tuple[str, str]] = []

    def warm_up(self) -> int:
        return 0

    def structured(self, *, prompt_id, prompt_version, system, user, schema):
        self.calls.append((prompt_id, user))
        result = self.handlers[prompt_id](user)
        if isinstance(result, LLMError):
            raise result
        if isinstance(result, Exception):
            raise LLMError(str(result), reason=failure_reason(result))
        return schema.model_validate(result.model_dump()), CallMeta("fake", prompt_id, prompt_version, 0, 1)
