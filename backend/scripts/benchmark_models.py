"""Compare Ollama models on the interpretation test set (E0-04 evidence).

    ollama pull qwen2.5:7b && ollama pull llama3.1:8b
    python scripts/benchmark_models.py qwen2.5:7b llama3.1:8b

A model named gemini/<model> runs on the Gemini API instead (ADR 0005, synthetic cases only).
The key is read from GEMINI_API_KEY, or only that line of the file given with --env-file:

    python scripts/benchmark_models.py llama3.1:8b gemini/gemini-3.5-flash \
        --env-file /etc/agentic-grc/backend.env

Prints per-model accuracy (intent, category, specificity, resulting action),
JSON validity and latency p50/p95 (per call and per turn), and writes every
prediction to evals/results/<timestamp>-<model>.json so mistakes can be inspected.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from app.agent import prompts  # noqa: E402
from app.agent.config import Settings  # noqa: E402
from app.agent.knowledge import load_kb  # noqa: E402
from app.agent.llm import CallMeta, GeminiLLM, LLMError, OllamaLLM  # noqa: E402
from app.agent.rules import decide_next_step  # noqa: E402
from app.agent.schemas import (  # noqa: E402
    Action,
    AnswerInterpretation,
    Clarification,
    FollowUpQuestion,
    Missing,
)

FIELDS = ("intent", "category", "specificity", "mentions_evidence", "action")
GEMINI_PREFIX = "gemini/"


def read_env_values(path: str, names: tuple[str, ...]) -> dict[str, str]:
    """Only the named KEY=VALUE lines of an env file; nothing else from it is kept or printed."""
    values = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and name.strip() in names:
            values[name.strip()] = value.strip().strip("'\"")
    return values


def make_llm(model: str, settings: Settings, timeout: float, gemini: dict):
    """An Ollama client, or a Gemini client for gemini/<model>. Both get no retries: we measure."""
    if model.startswith(GEMINI_PREFIX):
        return GeminiLLM(
            model.removeprefix(GEMINI_PREFIX),
            gemini.get("GEMINI_API_KEY", ""),
            timeout,
            retries=0,
            max_output_tokens=int(gemini.get("AGRC_GEMINI_MAX_OUTPUT_TOKENS") or 2048),
            thinking_level=gemini.get("AGRC_GEMINI_THINKING_LEVEL", "low").strip().lower() or None,
        )
    return OllamaLLM(
        model,
        settings.ollama_host,
        timeout_s=timeout,
        retries=0,  # generous timeout: we measure, not enforce
        keep_alive=settings.llm_keep_alive,
        num_predict=settings.llm_num_predict,
        api_key=settings.ollama_api_key,
    )


def summarize_tokens(calls: list[dict], turns: int) -> dict:
    """Token use, for the cost per assessment: multiply the per-turn figures by the price per token."""
    totals = {key: sum(c.get(key) or 0 for c in calls) for key in ("prompt_tokens", "output_tokens", "thinking_tokens")}
    return {
        **totals,
        "calls": len(calls),
        "per_turn": {key: (value / turns if turns else 0.0) for key, value in totals.items()},
    }


def to_turns(case: dict, question_text: str) -> list[dict]:
    turns = [{"speaker": "agent", "content": question_text}]
    for item in case["dialogue"]:
        (speaker, content), = item.items()
        turns.append({"speaker": speaker, "content": content})
    return turns


def percentile(values: list[int], p: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p * (len(ordered) - 1)))]


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def summarize_latencies(call_ms: list[int], turn_ms: list[int]) -> dict:
    call_p50 = percentile(call_ms, 0.5)
    call_p95 = percentile(call_ms, 0.95)
    turn_p50 = percentile(turn_ms, 0.5)
    turn_p95 = percentile(turn_ms, 0.95)
    turns_over = sum(1 for t in turn_ms if t > 10000)
    turns_over_pct = (turns_over / len(turn_ms)) if turn_ms else 0.0

    return {
        "call_p50": call_p50,
        "call_p95": call_p95,
        "turn_p50": turn_p50,
        "turn_p95": turn_p95,
        "turns_over_10s": turns_over,
        "turns_over_10s_pct": turns_over_pct,
        "call": {"p50": call_p50, "p95": call_p95},
        "turn": {"p50": turn_p50, "p95": turn_p95},
    }


def call_record(meta: CallMeta) -> dict:
    """One model call: total latency plus Ollama's own split (load, prompt reading, generation)."""
    t = meta.timings
    return {
        "prompt_id": meta.prompt_id,
        "latency_ms": meta.latency_ms,
        "load_ms": t.load_ms if t else None,
        "prompt_tokens": t.prompt_tokens if t else None,
        "prompt_ms": t.prompt_ms if t else None,
        "output_tokens": t.output_tokens if t else None,
        "generation_ms": t.generation_ms if t else None,
        "thinking_tokens": t.thinking_tokens if t else None,
    }


def _p50_p95(values: list) -> dict:
    present = [v for v in values if v is not None]
    return {"p50": percentile(present, 0.5), "p95": percentile(present, 0.95)}


def summarize_breakdown(calls: list[dict], turn_call_counts: list[int]) -> dict:
    """Split call time into model load, prompt reading and generation, per prompt and overall.

    "other" is what Ollama does not report: HTTP, JSON-schema setup, validation in Python.
    """
    by_prompt = {}
    for prompt_id in sorted({c["prompt_id"] for c in calls}):
        group = [c for c in calls if c["prompt_id"] == prompt_id]
        by_prompt[prompt_id] = {
            "calls": len(group),
            **{key: _p50_p95([c[key] for c in group]) for key in (
                "latency_ms", "prompt_ms", "generation_ms", "prompt_tokens", "output_tokens", "load_ms",
            )},
        }

    total = sum(c["latency_ms"] for c in calls)
    parts = {key: sum(c[key] or 0 for c in calls) for key in ("load_ms", "prompt_ms", "generation_ms")}
    share = {key.removesuffix("_ms"): (value / total if total else 0.0) for key, value in parts.items()}
    share["other"] = max(0.0, 1.0 - sum(share.values())) if total else 0.0

    calls_per_turn = {}
    for count in turn_call_counts:
        calls_per_turn[count] = calls_per_turn.get(count, 0) + 1

    return {"by_prompt": by_prompt, "share": share, "calls_per_turn": dict(sorted(calls_per_turn.items()))}


def run_model(
    model: str, cases: list[dict], kb, settings: Settings, repeat: int = 1, timeout: float = 60.0, gemini: dict | None = None
) -> dict:
    llm = make_llm(model, settings, timeout, gemini or {})
    # A hosted model has nothing to load; None prints as N/A.
    cold_load_ms = None if model.startswith(GEMINI_PREFIX) else llm.warm_up()
    hits = {f: [0, 0] for f in FIELDS}
    call_latencies: list[int] = []
    turn_latencies: list[int] = []
    failures = 0
    rows = []
    calls: list[dict] = []  # every successful call, all repeats
    turn_call_counts: list[int] = []  # model calls made per turn
    slow_turns: list[dict] = []  # every turn with its calls, to explain the p95

    for rep in range(repeat):
        for case in cases:
            q = kb.get(case["question"])
            turns = to_turns(case, q.text)
            system, user = prompts.interpret(q, turns)
            # A failed call still costs its time before the fallback, so failures add their elapsed time to the turn.
            started = time.perf_counter()
            try:
                interp, meta = llm.structured(
                    prompt_id=prompts.INTERPRET_ID,
                    prompt_version=prompts.INTERPRET_VERSION,
                    system=system,
                    user=user,
                    schema=AnswerInterpretation,
                )
            except LLMError as e:
                failures += 1
                turn_latencies.append(_elapsed_ms(started))
                turn_call_counts.append(1)
                if rep == 0:
                    rows.append({"case": case["id"], "error": str(e)})
                    print(f"  ✗ {case['id']}: {e}")
                continue

            call_latencies.append(meta.latency_ms)
            turn_ms = meta.latency_ms
            turn_calls = [call_record(meta)]

            step = decide_next_step(
                interp,
                follow_ups_used=0,
                max_follow_ups=settings.max_follow_ups,
                evidence_asked=case.get("evidence_asked", False),
                clarifications_used=case.get("clarifications_used", 0),
            )

            # Per-turn latency:
            # - follow_up (non-evidence): call generate_follow_up
            # - clarify: call clarify
            # - evidence or close: turn latency is just interpret latency
            if step.action == Action.follow_up and step.missing is not Missing.evidence:
                quote = interp.key_quote or turns[-1]["content"][:80]
                missing = step.missing or Missing.redirect
                f_system, f_user = prompts.follow_up(q, turns, quote, missing)
                started = time.perf_counter()
                try:
                    _, f_meta = llm.structured(
                        prompt_id=prompts.FOLLOW_UP_ID,
                        prompt_version=prompts.FOLLOW_UP_VERSION,
                        system=f_system,
                        user=f_user,
                        schema=FollowUpQuestion,
                    )
                    call_latencies.append(f_meta.latency_ms)
                    turn_ms += f_meta.latency_ms
                    turn_calls.append(call_record(f_meta))
                except LLMError as e:
                    failures += 1
                    turn_ms += _elapsed_ms(started)
                    turn_calls.append({"prompt_id": prompts.FOLLOW_UP_ID, "failed": True})
                    if rep == 0:
                        print(f"  ✗ {case['id']} (follow-up call failed): {e}")
            elif step.action == Action.clarify:
                if step.rule_id == "rule:low_confidence_clarify":
                    c_system, c_user = prompts.ambiguity_clarification(q, turns[-1]["content"], interp.summary)
                    c_schema = FollowUpQuestion
                else:
                    # Same call as the clarify node in app/agent/nodes.py.
                    c_system, c_user = prompts.clarify(q, turns[-1]["content"])
                    c_schema = Clarification
                started = time.perf_counter()
                try:
                    _, c_meta = llm.structured(
                        prompt_id=prompts.CLARIFY_ID,
                        prompt_version=prompts.CLARIFY_VERSION,
                        system=c_system,
                        user=c_user,
                        schema=c_schema,
                    )
                    call_latencies.append(c_meta.latency_ms)
                    turn_ms += c_meta.latency_ms
                    turn_calls.append(call_record(c_meta))
                except LLMError as e:
                    failures += 1
                    turn_ms += _elapsed_ms(started)
                    turn_calls.append({"prompt_id": prompts.CLARIFY_ID, "failed": True})
                    if rep == 0:
                        print(f"  ✗ {case['id']} (clarify call failed): {e}")

            turn_latencies.append(turn_ms)
            turn_call_counts.append(len(turn_calls))
            calls.extend(c for c in turn_calls if not c.get("failed"))
            slow_turns.append({"case": case["id"], "turn_latency_ms": turn_ms, "calls": turn_calls})

            # Accuracy uses the first run only
            if rep == 0:
                got = {
                    "intent": interp.intent.value,
                    "category": interp.category.value,
                    "specificity": interp.specificity.value,
                    "mentions_evidence": str(interp.mentions_evidence).lower(),
                    "action": step.action.value,
                }
                wrong = []
                for field, expected in case["expected"].items():
                    hits[field][1] += 1
                    if got[field] == str(expected).lower():
                        hits[field][0] += 1
                    else:
                        wrong.append(f"{field}: expected {expected}, got {got[field]}")
                mark = "✓" if not wrong else "✗"
                print(f"  {mark} {case['id']} (interpret: {meta.latency_ms} ms, turn: {turn_ms} ms) {'; '.join(wrong)}")
                rows.append({
                    "case": case["id"],
                    "got": got,
                    "expected": case["expected"],
                    "latency_ms": meta.latency_ms,
                    "turn_latency_ms": turn_ms,
                    "calls": turn_calls,
                    "interpretation": interp.model_dump(mode="json"),
                })

    stats = summarize_latencies(call_latencies, turn_latencies)
    breakdown = summarize_breakdown(calls, turn_call_counts)
    breakdown["slowest_turns"] = sorted(slow_turns, key=lambda t: t["turn_latency_ms"], reverse=True)[:3]
    return {
        "model": model,
        "tokens": summarize_tokens(calls, len(turn_latencies)),
        "breakdown": breakdown,
        "accuracy": {f: (h[0] / h[1] if h[1] else None) for f, h in hits.items()},
        "invalid_or_failed": failures,
        "cold_load_ms": cold_load_ms,
        "call_p50": stats["call_p50"],
        "call_p95": stats["call_p95"],
        "turn_p50": stats["turn_p50"],
        "turn_p95": stats["turn_p95"],
        "turns_over_10s": stats["turns_over_10s"],
        "turns_over_10s_pct": stats["turns_over_10s_pct"],
        "latency_ms": {
            "p50": stats["call_p50"],
            "p95": stats["call_p95"],
            "call_p50": stats["call_p50"],
            "call_p95": stats["call_p95"],
            "turn_p50": stats["turn_p50"],
            "turn_p95": stats["turn_p95"],
            "turns_over_10s": stats["turns_over_10s"],
        },
        "stats": stats,
        "rows": rows,
    }


def print_breakdown(model: str, breakdown: dict) -> None:
    share = breakdown["share"]
    hosted = model.startswith(GEMINI_PREFIX)  # the Gemini API reports token counts, no durations
    print(f"\n== Where the time goes: {model} ==")
    if hosted:
        print("Share of call time: not reported (the Gemini API gives token counts only)")
    else:
        print(
            f"Share of call time: prompt reading {share['prompt']:.0%}, generation {share['generation']:.0%}, "
            f"model load {share['load']:.0%}, other {share['other']:.0%}"
        )
    per_turn = ", ".join(f"{n} call(s): {turns} turns" for n, turns in breakdown["calls_per_turn"].items())
    print(f"Model calls per turn: {per_turn}")
    print(f"{'prompt':<14}{'calls':>6}{'call p50/p95':>18}{'read p50/p95':>18}{'gen p50/p95':>18}{'in tok p50':>12}{'out tok p50/p95':>17}")
    for prompt_id, b in breakdown["by_prompt"].items():
        def pair(key, unit=" ms"):
            if hosted and key in ("prompt_ms", "generation_ms", "load_ms"):
                return "n/a"
            return f"{b[key]['p50']}/{b[key]['p95']}{unit}"
        print(
            f"{prompt_id:<14}{b['calls']:>6}{pair('latency_ms'):>18}{pair('prompt_ms'):>18}"
            f"{pair('generation_ms'):>18}{b['prompt_tokens']['p50']:>12}{pair('output_tokens', ''):>17}"
        )
    print("Slowest turns:")
    for turn in breakdown["slowest_turns"]:
        parts = "; ".join(
            f"{c['prompt_id']} failed" if c.get("failed") else
            f"{c['prompt_id']} {c['latency_ms']} ms ({c['output_tokens']} out tok)"
            if c.get("prompt_ms") is None else
            f"{c['prompt_id']} {c['latency_ms']} ms (read {c['prompt_ms']}, gen {c['generation_ms']}, "
            f"load {c['load_ms']}, {c['output_tokens']} out tok)"
            for c in turn["calls"]
        )
        print(f"  {turn['case']}: {turn['turn_latency_ms']} ms -> {parts}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("models", nargs="+")
    parser.add_argument("--cases", default=str(ROOT / "evals" / "interpret_cases.yaml"))
    parser.add_argument("--repeat", type=int, default=1, help="number of times to run all cases")
    parser.add_argument("--machine", default=platform.node(), help="label stored in the results file")
    parser.add_argument("--timeout", type=float, default=60.0, help="per-call timeout in seconds")
    parser.add_argument("--env-file", help="read GEMINI_API_KEY (and the Gemini settings) from this file only")
    args = parser.parse_args()

    gemini_names = ("GEMINI_API_KEY", "AGRC_GEMINI_THINKING_LEVEL", "AGRC_GEMINI_MAX_OUTPUT_TOKENS")
    gemini = {name: os.environ[name] for name in gemini_names if os.environ.get(name)}
    if args.env_file:
        gemini.update(read_env_values(args.env_file, gemini_names))
    if any(m.startswith(GEMINI_PREFIX) for m in args.models) and not gemini.get("GEMINI_API_KEY"):
        parser.error("gemini/<model> needs GEMINI_API_KEY in the environment or in --env-file.")

    settings = Settings()
    kb = load_kb(settings.kb_path)
    cases = yaml.safe_load(Path(args.cases).read_text(encoding="utf-8"))["cases"]

    summaries = []
    for model in args.models:
        print(f"\n== {model} ==")
        summaries.append(
            run_model(model, cases, kb, settings, repeat=args.repeat, timeout=args.timeout, gemini=gemini)
        )

    print(f"\n{'model':<18}" + "".join(f"{f:>16}" for f in FIELDS) + f"{'failed':>8}{'call p50/p95':>16}{'turn p50/p95':>16}{'>10s':>10}{'cold load':>12}")
    for s in summaries:
        acc = "".join(f"{(s['accuracy'][f] or 0):>16.0%}" for f in FIELDS)
        call_str = f"{s['call_p50']}/{s['call_p95']} ms"
        turn_str = f"{s['turn_p50']}/{s['turn_p95']} ms"
        over_str = f"{s['turns_over_10s']} ({s['turns_over_10s_pct']:.0%})"
        cold_str = f"{s['cold_load_ms']} ms" if s['cold_load_ms'] is not None else "N/A"
        print(f"{s['model']:<18}{acc}{s['invalid_or_failed']:>8}{call_str:>16}{turn_str:>16}{over_str:>10}{cold_str:>12}")
    print("\nNote: turn latency includes follow-up phrasing or clarification when triggered; evidence requests use a template.")
    for s in summaries:
        print_breakdown(s["model"], s["breakdown"])
        t = s["tokens"]
        print(
            f"Tokens per turn: {t['per_turn']['prompt_tokens']:.0f} in, {t['per_turn']['output_tokens']:.0f} out, "
            f"{t['per_turn']['thinking_tokens']:.0f} thinking ({t['calls']} calls)"
        )

    out_dir = ROOT / "evals" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    for s in summaries:
        safe_model = s["model"].replace(":", "-").replace("/", "-")
        out = out_dir / f"{timestamp}-{safe_model}.json"
        out_data = {
            "model": s["model"],
            "prompt_version": prompts.INTERPRET_VERSION,
            "machine": args.machine,
            "platform": platform.platform(),
            "processor": platform.processor(),
            "keep_alive": settings.llm_keep_alive,
            "num_predict": settings.llm_num_predict,
            "timeout": args.timeout,
            "cold_load_ms": s["cold_load_ms"],
            "accuracy": s["accuracy"],
            "invalid_or_failed": s["invalid_or_failed"],
            "call_p50": s["call_p50"],
            "call_p95": s["call_p95"],
            "turn_p50": s["turn_p50"],
            "turn_p95": s["turn_p95"],
            "turns_over_10s": s["turns_over_10s"],
            "turns_over_10s_pct": s["turns_over_10s_pct"],
            "tokens": s["tokens"],
            "thinking_level": gemini.get("AGRC_GEMINI_THINKING_LEVEL", "low") if s["model"].startswith(GEMINI_PREFIX) else None,
            "breakdown": s["breakdown"],
            "rows": s["rows"],
        }
        out.write_text(json.dumps(out_data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Details: {out}")

    print("\nMarkdown table row for docs/ollama-setup.md:")
    today = datetime.now().strftime("%Y-%m-%d")
    for s in summaries:
        call_str = f"{s['call_p50']} / {s['call_p95']} ms"
        turn_str = f"{s['turn_p50']} / {s['turn_p95']} ms"
        over_str = f"{s['turns_over_10s']} ({s['turns_over_10s_pct']:.0%})"
        cold_str = f"{s['cold_load_ms']} ms" if s['cold_load_ms'] is not None else "N/A"
        row = (
            f"| {today} | {args.machine} | {s['model']} | {prompts.INTERPRET_VERSION} | "
            f"{call_str} | {turn_str} | {over_str} | {cold_str} | |"  # last cell: "Evaluation / Notes", filled by hand
        )
        print(row)


if __name__ == "__main__":
    main()
