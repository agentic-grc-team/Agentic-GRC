"""Find out why reading the prompt is slow on a machine (e.g. the Tesla M10 VM).

    python scripts/probe_prompt_cache.py            # uses AGRC_OLLAMA_HOST, AGRC_LLM_MODEL
    python scripts/probe_prompt_cache.py --model llama3.1:8b

It sends a few model calls built from the real interview prompts, on a synthetic dialogue,
and prints how long Ollama spent reading each prompt. The calls answer three questions:

1. Is the prompt cache reused? The same follow-up call is sent three times in a row.
   If the 2nd and 3rd read the prompt much faster than the 1st, the cache works.
2. Does another prompt evict it? An interpret call runs, then the same follow-up again.
   If that follow-up is as slow as a fresh one, each new prompt pushes the old one out.
3. Is reading itself slow? Two fresh prompts (a unique first line defeats the cache), one with
   the JSON schema the agent uses and one without. Their reading speed (tokens/s) shows whether
   the hardware is slow at reading, and whether the JSON schema adds to it.

Nothing is written to disk and no participant data is used.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.agent import prompts  # noqa: E402
from app.agent.config import Settings  # noqa: E402
from app.agent.knowledge import load_kb  # noqa: E402
from app.agent.llm import OllamaLLM, timings_from_response  # noqa: E402
from app.agent.schemas import AnswerInterpretation, FollowUpQuestion, Missing  # noqa: E402

QUESTION_CODE = "IAM-01"
DIALOGUE = [
    {"speaker": "agent", "content": "Do accounts with administrator privileges use a second factor?"},
    {"speaker": "participant", "content": "Yes, we have that for the admins I think."},
]
QUOTE = "we have that for the admins"

# A cached prompt should read at least this many times faster than a fresh one.
CACHE_SPEEDUP = 3
# Below this, reading a prompt is slow on its own, cache or not (a GPU reads hundreds per second).
SLOW_READING_TOKENS_PER_S = 100
# The JSON schema counts as a cost when reading with it takes this much longer than without.
SCHEMA_OVERHEAD = 1.5


@dataclass
class Call:
    step: str
    prompt_tokens: int | None
    prompt_ms: int | None
    generation_ms: int | None
    load_ms: int | None

    @property
    def tokens_per_s(self) -> float | None:
        if not self.prompt_tokens or not self.prompt_ms:
            return None
        return self.prompt_tokens / (self.prompt_ms / 1000)


def _chat(llm: OllamaLLM, step: str, system: str, user: str, schema=None) -> Call:
    kwargs = {"format": schema.model_json_schema()} if schema is not None else {}
    resp = llm._client.chat(
        model=llm.model_name,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        options={"temperature": 0, "num_predict": llm.num_predict},
        keep_alive=llm.keep_alive,
        **kwargs,
    )
    t = timings_from_response(resp)
    return Call(step, t.prompt_tokens, t.prompt_ms, t.generation_ms, t.load_ms)


def run_probe(llm: OllamaLLM, kb) -> list[Call]:
    question = kb.get(QUESTION_CODE)
    follow_system, follow_user = prompts.follow_up(question, DIALOGUE, QUOTE, Missing.scope)
    interpret_system, interpret_user = prompts.interpret(question, DIALOGUE)

    calls = [_chat(llm, f"follow-up, same prompt #{n}", follow_system, follow_user, FollowUpQuestion) for n in (1, 2, 3)]
    calls.append(_chat(llm, "interpret (another prompt)", interpret_system, interpret_user, AnswerInterpretation))
    calls.append(_chat(llm, "follow-up again, after interpret", follow_system, follow_user, FollowUpQuestion))
    # A unique first line makes the model read the whole prompt again.
    calls.append(_chat(llm, "fresh, with JSON schema", f"Run {uuid.uuid4()}.\n{follow_system}", follow_user, FollowUpQuestion))
    calls.append(_chat(llm, "fresh, plain text", f"Run {uuid.uuid4()}.\n{follow_system}", follow_user))
    return calls


def _faster(slow: int | None, fast: int | None) -> bool:
    return slow is not None and fast is not None and fast * CACHE_SPEEDUP <= slow


def read_probe(calls: list[Call]) -> list[str]:
    """Plain-language conclusions from the calls, in the order of run_probe."""
    first, second, third, _interpret, after, fresh_schema, fresh_plain = calls
    findings = []

    if _faster(first.prompt_ms, second.prompt_ms) and _faster(first.prompt_ms, third.prompt_ms):
        findings.append("Cache: reused. Sending the same prompt again reads it much faster.")
    else:
        findings.append("Cache: NOT reused. The same prompt sent again is read just as slowly.")

    if _faster(first.prompt_ms, second.prompt_ms):
        if _faster(fresh_schema.prompt_ms, after.prompt_ms):
            findings.append("Eviction: no. The follow-up stayed cached while another prompt ran.")
        else:
            findings.append(
                "Eviction: yes. After another prompt ran, the follow-up was read from scratch, "
                "so each turn pays the full reading cost. A warm-up would not survive; "
                "OLLAMA_NUM_PARALLEL or a shared prompt prefix is the lever."
            )

    rate = fresh_plain.tokens_per_s
    if rate is not None and rate < SLOW_READING_TOKENS_PER_S:
        findings.append(
            f"Reading speed: slow ({rate:.0f} tokens/s without the cache). The hardware or backend "
            "(e.g. Vulkan) is slow at reading prompts, so the cache alone does not explain the latency."
        )
    elif rate is not None:
        findings.append(f"Reading speed: normal ({rate:.0f} tokens/s without the cache).")

    if (
        fresh_schema.prompt_ms is not None
        and fresh_plain.prompt_ms
        and fresh_schema.prompt_ms >= fresh_plain.prompt_ms * SCHEMA_OVERHEAD
    ):
        findings.append(
            "JSON schema: adds to reading time "
            f"({fresh_schema.prompt_ms} ms with it, {fresh_plain.prompt_ms} ms without)."
        )
    else:
        findings.append("JSON schema: no visible cost on reading time.")
    return findings


def _ms(value: int | None) -> str:
    return f"{value} ms" if value is not None else "n/a"


def main() -> None:
    settings = Settings()
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=settings.llm_model)
    parser.add_argument("--timeout", type=float, default=120.0, help="per-call timeout in seconds")
    args = parser.parse_args()

    llm = OllamaLLM(
        args.model,
        settings.ollama_host,
        timeout_s=args.timeout,
        retries=0,
        keep_alive=settings.llm_keep_alive,
        num_predict=settings.llm_num_predict,
        api_key=settings.ollama_api_key,
    )
    print(f"Warming up {args.model}...")
    load_ms = llm.warm_up()
    if load_ms is None:
        sys.exit("The model could not be loaded. Is Ollama running at AGRC_OLLAMA_HOST?")

    calls = run_probe(llm, load_kb(settings.kb_path))

    print(f"\n{'step':<36}{'prompt tokens':>14}{'reading':>12}{'tokens/s':>10}{'generation':>12}{'load':>10}")
    for call in calls:
        rate = f"{call.tokens_per_s:.0f}" if call.tokens_per_s is not None else "n/a"
        print(
            f"{call.step:<36}{call.prompt_tokens if call.prompt_tokens is not None else 'n/a':>14}"
            f"{_ms(call.prompt_ms):>12}{rate:>10}{_ms(call.generation_ms):>12}{_ms(call.load_ms):>10}"
        )
    print("\nWhat this shows:")
    for finding in read_probe(calls):
        print(f"- {finding}")
    print(
        "\nNote: depending on the Ollama version, a cached call may still report every prompt token. "
        "Compare the reading time, not the token count."
    )


if __name__ == "__main__":
    main()
