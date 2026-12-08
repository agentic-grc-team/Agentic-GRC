"""Run the agent and NIST's single-shot prompt on the same evaluation cases (AGRC-177, AGRC-179).

Run from the backend directory, with Ollama running and the model pulled:
    python scripts/compare_nist_baseline.py                        # llama3.1:8b, every case, 3 runs
    python scripts/compare_nist_baseline.py --repeats 1 --only hcb-hardware-inventory
    AGRC_OLLAMA_HOST=https://<vm host> python scripts/compare_nist_baseline.py --timeout 120

Both approaches use the same model client, temperature 0, the same timeout and the same output
limit. Every run is written to evals/results/<timestamp>-nist-baseline-<model>.json (not committed),
with the model, prompt versions and settings, so a result can be reproduced and inspected; the
summary is printed as Markdown for docs/testing/nist-baseline-comparison.md.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from app.agent import prompts  # noqa: E402
from app.agent.config import Settings  # noqa: E402
from app.agent.llm import LOOPBACK_HOSTS, OllamaLLM  # noqa: E402
from app.services import nist_comparison  # noqa: E402
from app.services.knowledge_bases import load_knowledge_base  # noqa: E402

RESULTS_DIR = ROOT / "evals" / "results"


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    settings = Settings()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default=settings.llm_model)
    parser.add_argument("--repeats", type=int, default=3, help="runs per case and approach (consistency)")
    parser.add_argument("--only", nargs="*", help="case ids to run")
    parser.add_argument("--approach", choices=[*nist_comparison.APPROACHES, "both"], default="both")
    # The interview's 8 s timeout keeps a turn under the 10 s NFR on the deployed server; a benchmark
    # on a slower machine would only measure fallbacks with it.
    parser.add_argument("--timeout", type=float, default=120.0, help="seconds per model call")
    parser.add_argument("--num-predict", type=int, default=600, help="output token limit per model call")
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, llm=None) -> int:
    args = parse_args(argv)
    settings = Settings()
    case_file = nist_comparison.load_cases()
    cases = [case for case in case_file.cases if not args.only or case.id in args.only]
    unknown = sorted(set(args.only or []) - {case.id for case in case_file.cases})
    if unknown:
        print(f"Unknown case ids: {', '.join(unknown)}", file=sys.stderr)
        return 2
    kb = load_knowledge_base(case_file.kb_version)
    approaches = nist_comparison.APPROACHES if args.approach == "both" else (args.approach,)

    if llm is None:
        llm = OllamaLLM(
            args.model, settings.ollama_host, args.timeout, settings.llm_retries,
            keep_alive=settings.llm_keep_alive, num_predict=args.num_predict, api_key=settings.ollama_api_key,
        )
    warm_ms = llm.warm_up()
    print(f"Model {llm.model_name} · {len(cases)} cases · {args.repeats} runs · {', '.join(approaches)}"
          + (f" · loaded in {warm_ms} ms" if warm_ms is not None else " · model not loaded"), flush=True)

    def progress(result):
        print(f"  run {result.run} {result.approach:<11} {result.case_id:<34} {str(result.status):<22} "
              f"{result.latency_ms / 1000:6.1f} s", flush=True)  # shows progress when piped to a log

    results = nist_comparison.run_all(cases, llm, kb, args.repeats, approaches, settings.max_follow_ups, progress)
    summary = nist_comparison.summarize(cases, results)
    markdown = nist_comparison.render_summary(summary)

    started = datetime.now(timezone.utc)
    record = {
        "created_at": started.isoformat(timespec="seconds"),
        "cases_version": case_file.version,
        "kb_version": case_file.kb_version,
        "model": llm.model_name,
        # The host itself is not recorded: a remote one can be an internal address.
        "model_host": "local" if urlsplit(settings.ollama_host).hostname in LOOPBACK_HOSTS else "remote",
        "settings": {
            "temperature": 0,
            "timeout_s": args.timeout,
            "num_predict": args.num_predict,
            "retries": settings.llm_retries,
            "max_follow_ups": settings.max_follow_ups,
            "repeats": args.repeats,
        },
        "prompts": {
            prompts.INTERPRET_ID: prompts.INTERPRET_VERSION,
            prompts.FOLLOW_UP_ID: prompts.FOLLOW_UP_VERSION,
            prompts.CLARIFY_ID: prompts.CLARIFY_VERSION,
            nist_comparison.BASELINE_ID: nist_comparison.BASELINE_VERSION,
        },
        "platform": platform.platform(),
        "summary": summary,
        "runs": nist_comparison.result_dicts(results),
    }
    args.results_dir.mkdir(parents=True, exist_ok=True)
    safe_model = "".join(c if c.isalnum() or c in "-." else "_" for c in llm.model_name)
    path = args.results_dir / f"{started:%Y%m%dT%H%M%SZ}-nist-baseline-{safe_model}.json"
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")

    print()
    print(markdown)
    print(f"Every run: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
