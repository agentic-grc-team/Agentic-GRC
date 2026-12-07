"""The agent against NIST's single-shot prompt, on the same evaluation cases (AGRC-177).

Aligo's handover (04_policy_documents/README.md) names NIST's own Use Case 2 prompt from SP 1353 ipd
("CSF Current State Profile Development Based on Organizational Artifacts") as the baseline to beat:
one prompt over the organization's documents, with strict evidence rules. This module runs both
approaches on the cases in evals/nist_baseline_cases.yaml with the same model and the same text:

- **Agent.** The interview graph with the csf-0.3 question that maps to the case's subcategory. The
  case's sources are the participant's answer; a source marked `turn: 2` is given only when the agent
  asks again, and after that the participant has nothing more to add. Its status is the result of
  that question, which is what the agent proposes for the subcategory.
- **Single-shot.** NIST's Use Case 2 prompt for one row of the Current Profile, the case's sources as
  its source register, all at once. Its column H prefix is the status (PREFIX_STATUS).

Every run records the status, whether the output can be traced to the sources it was given, the
time and the number of model calls. `summarize` compares both with the reference status of each case:
accuracy, consistency over repeated runs, traceability and time. scripts/compare_nist_baseline.py
runs it against a real model; the results and their limits are in
docs/testing/nist-baseline-comparison.md.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

import yaml
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from pydantic import BaseModel, Field, model_validator

from app.agent.graph import build_graph, initial_state
from app.agent.llm import LLM, LLMError
from app.agent.nodes import Deps
from app.agent.schemas import KnowledgeBase
from app.agent.trace import TraceRecorder
from app.services.framework_catalog import csf_subcategory_titles

CASES_PATH = Path(__file__).resolve().parents[2] / "evals" / "nist_baseline_cases.yaml"

Status = Literal["implemented", "partially_implemented", "not_implemented", "not_assessed"]
ScenarioClass = Literal["compliant", "partially_compliant", "non_compliant", "ambiguous", "insufficient_evidence"]

# What the participant says once the case has nothing more to tell the agent.
NOTHING_MORE = "I have nothing more to add."
# A run of the agent that is still asking after this many answers is stopped (never seen; a guard).
MAX_PARTICIPANT_TURNS = 8

AGENT = "agent"
SINGLE_SHOT = "single_shot"
APPROACHES = (AGENT, SINGLE_SHOT)


# --- Evaluation cases ---------------------------------------------------------------------------


class CaseSource(BaseModel):
    # NIST Use Case 2 citation IDs: INT-<role> interview, POL-<document>-<control> policy, standard or
    # requirement, RR-<n> risk register entry.
    id: str = Field(pattern=r"^(INT|POL|RR)-[A-Z0-9.-]+$")
    locator: str
    text: str = Field(min_length=1)
    turn: Literal[1, 2] = 1  # 2: the agent gets it only when it asks again


class EvaluationCase(BaseModel):
    id: str
    subcategory: str
    question: str
    scenario_class: ScenarioClass
    reference: Status
    basis: Literal["nist_assessor", "aligo_rubric", "team"]
    basis_note: str = Field(min_length=1)
    sources: list[CaseSource] = Field(min_length=1)

    @model_validator(mode="after")
    def check_sources(self) -> EvaluationCase:
        ids = [source.id for source in self.sources]
        if len(ids) != len(set(ids)):
            raise ValueError(f"Case {self.id} repeats a source id.")
        if not any(source.turn == 1 for source in self.sources):
            raise ValueError(f"Case {self.id} has nothing for the participant's first answer.")
        return self

    def answers(self) -> list[str]:
        """What the participant says, turn by turn: each source labelled with its citation ID."""
        turns = sorted({source.turn for source in self.sources})
        return [
            "\n\n".join(f"[{s.id}] {s.text}" for s in self.sources if s.turn == turn)
            for turn in turns
        ]


class CaseFile(BaseModel):
    version: str
    kb_version: str
    cases: list[EvaluationCase] = Field(min_length=1)

    @model_validator(mode="after")
    def check_ids(self) -> CaseFile:
        ids = [case.id for case in self.cases]
        repeated = sorted({case_id for case_id in ids if ids.count(case_id) > 1})
        if repeated:
            raise ValueError(f"Case ids must be unique: {', '.join(repeated)}.")
        return self


def load_cases(path: Path = CASES_PATH) -> CaseFile:
    return CaseFile.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


# --- The single-shot baseline: NIST SP 1353 ipd, Use Case 2 -------------------------------------

BASELINE_ID, BASELINE_VERSION = "nist_sp1353_uc2_row", "0.1.0"

# Column H prefixes of the Use Case 2 prompt and the agent status each one corresponds to.
PREFIX_STATUS: dict[str, Status] = {
    "Strength": "implemented",
    "Partial": "partially_implemented",
    "Gap": "not_implemented",
    "Undetermined": "not_assessed",
}

# NIST's Use Case 2 prompt (SP 1353 ipd, Aligo handover 04_policy_documents/nist_sp1353_prompts/), in
# its CO-STAR order. The evidence rules, the column definitions and the prefixes are verbatim. The
# changes, listed in docs/testing/nist-baseline-comparison.md: one row instead of all 106, the case's
# sources instead of whole documents, no CRI Profile attached, and the row returned as JSON so it
# can be scored.
BASELINE_SYSTEM = """# CONTEXT

You are supporting a NIST CSF 2.0 Current Profile assessment for a financial institution.

Frameworks. Row set and column structure come from the NIST CSF 2.0 Organizational Profile template. The CRI Profile is not attached: interpret what an outcome means from its CSF 2.0 wording only.
Out-of-scope outcomes: mark as "Not applicable — [reason]" rather than Gap.

Sources. Use only the attached materials: (1) organizational policies, standards, and procedures; (2) the risk register; (3) interview notes from personnel. Do not use general knowledge of this institution, peer practice, or industry norms as evidence. CSF and CRI text may be used to interpret what an outcome means, never as evidence of what this organization does.

Evidence rules.
- An uncited assertion is a fabrication.
- Do not infer a control from adjacent controls or from the existence of a policy suite.
- The risk register evidences practice (column H) where it describes implemented treatment; cite it in column G only where it sets a requirement. An open risk item corroborates a gap, not a control.
- Where policy and interview conflict, state both rather than reconciling them.

# OBJECTIVE

For the outcome in column A, populate column G with current policies and column H with current practices, mapping the outcome to the specific requirement(s) and/or risk response(s) that drive it, with citations.
Scope fence: current state only. No target profile, no implementation tiers, no maturity scores, no remediation recommendations, no prioritization.

# STYLE

Source-grounded and traceable. Concise and specific. Every claim carries a citation ID. Where sources are silent, say so plainly rather than filling the cell.

Column G — Current Policies
   Documented requirements that drive the outcome. 1–2 sentences, ≤40 words, every claim cited.

Column H — Current Practices
  How the outcome is actually performed, per interviews and risk responses.
  1–2 sentences, ≤40 words, with citations. Append "(documented process; not observed)" where H rests on procedure rather than a practitioner account.

  Prefixes:
    Strength     policy establishes the outcome AND practice is corroborated
    Partial      policy exists but practice is unverified, inconsistent, or narrower in scope; OR practice exists without policy authority
    Gap          no policy and no practice evidence
    Undetermined sources silent or too thin to rate

No cell may be blank. Use Undetermined rather than guessing.

# TONE

Technical but plainly readable. Precise cybersecurity terminology. No hedging prose, no assurance language the evidence doesn't support.

# AUDIENCE

The CISO and cybersecurity team, who will use this as the evidence-based Current Profile baseline for gap analysis, prioritization, and later target-state planning. They need to trace any cell back to a specific source, and to see clearly where the baseline rests on documented process rather than observed practice.

# RESPONSE

Return the row as JSON: the subcategory ID; column_g; the column H prefix in column_h_prefix and the rest of column H in column_h; and in citations every citation ID used in G and H. Use only the citation IDs of the source register."""


class ProfileRow(BaseModel):
    """One row of the Current Profile, as the single-shot prompt returns it."""

    subcategory: str
    column_g: str
    column_h_prefix: Literal["Strength", "Partial", "Gap", "Undetermined"]
    column_h: str
    citations: list[str] = []


_SOURCE_KIND = {"INT": "interview", "POL": "policy, standard or procedure", "RR": "risk register entry"}


def baseline_prompt(case: EvaluationCase, outcome: str) -> tuple[str, str]:
    """System and user prompt of the single-shot baseline for one case."""
    register = "\n\n".join(
        f"[{s.id}] ({_SOURCE_KIND[s.id.split('-')[0]]})\n{s.text}" for s in case.sources
    )
    user = (
        f"Column A: {case.subcategory} — {outcome}\n\n"
        f"Source register:\n\n{register}"
    )
    return BASELINE_SYSTEM, user


# --- Running both approaches --------------------------------------------------------------------


@dataclass
class RunResult:
    approach: str
    case_id: str
    run: int
    status: str | None  # None: no usable output (the model failed or the run did not finish)
    latency_ms: int
    model_calls: int
    traceable: bool
    detail: dict = field(default_factory=dict)


class CountingLLM:
    """Passes calls to the model and records which prompts were called and what each call took."""

    def __init__(self, llm: LLM):
        self.llm = llm
        self.model_name = llm.model_name
        self.calls: list[dict] = []

    def warm_up(self) -> int | None:
        return self.llm.warm_up()

    def structured(self, *, prompt_id, prompt_version, system, user, schema):
        start = time.perf_counter()
        try:
            output, meta = self.llm.structured(
                prompt_id=prompt_id, prompt_version=prompt_version, system=system, user=user, schema=schema
            )
        except LLMError as error:
            self.calls.append({"prompt_id": prompt_id, "ok": False, "reason": error.reason,
                               "ms": _ms_since(start)})
            raise
        self.calls.append({"prompt_id": prompt_id, "prompt_version": prompt_version, "ok": True,
                           "ms": _ms_since(start)})
        return output, meta


def run_single_shot(case: EvaluationCase, llm: LLM, run: int = 1) -> RunResult:
    outcome = csf_subcategory_titles()[case.subcategory]
    system, user = baseline_prompt(case, outcome)
    counting = CountingLLM(llm)
    start = time.perf_counter()
    try:
        row, _ = counting.structured(
            prompt_id=BASELINE_ID, prompt_version=BASELINE_VERSION, system=system, user=user, schema=ProfileRow
        )
    except LLMError as error:
        return RunResult(SINGLE_SHOT, case.id, run, None, _ms_since(start), len(counting.calls), False,
                         {"error": error.reason})
    known = {source.id for source in case.sources}
    cited = {citation.strip() for citation in row.citations} | set(_cited_ids(f"{row.column_g} {row.column_h}"))
    # Traceable: it cites at least one source ID, and every source ID it cites is one it was given.
    # A citation that is not a source ID, such as NIST's evidence mark "E - asset workbook" copied
    # from the interview notes, quotes a source rather than inventing one: recorded, not counted.
    source_ids = {citation for citation in cited if _CITATION.fullmatch(citation)}
    traceable = bool(source_ids) and source_ids <= known
    return RunResult(
        SINGLE_SHOT, case.id, run, PREFIX_STATUS[row.column_h_prefix], _ms_since(start), len(counting.calls),
        traceable,
        {
            "row": row.model_dump(),
            "unknown_citations": sorted(source_ids - known),
            "other_citations": sorted(cited - source_ids),
            "subcategory_echoed": row.subcategory.strip() == case.subcategory,
        },
    )


def run_agent(case: EvaluationCase, llm: LLM, kb: KnowledgeBase, max_follow_ups: int = 3, run: int = 1) -> RunResult:
    counting = CountingLLM(llm)
    graph = build_graph(Deps(llm=counting, kb=kb, tracer=TraceRecorder(), max_follow_ups=max_follow_ups),
                        checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": f"{case.id}-{run}"}}
    answers = case.answers()
    said: list[str] = []
    start = time.perf_counter()
    graph.invoke(initial_state("benchmark", f"benchmark-{case.id}", [case.question], kb_version=kb.kb_version), config)
    while _waiting_for_answer(graph, config) and len(said) < MAX_PARTICIPANT_TURNS:
        answer = answers[len(said)] if len(said) < len(answers) else NOTHING_MORE
        said.append(answer)
        graph.invoke(Command(resume=answer), config)
    latency = _ms_since(start)

    values = graph.get_state(config).values
    result = values.get("results", {}).get(case.question)
    traces = values.get("traces", [])
    quotes = [
        t["output"]["interpretation"].get("key_quote", "").strip()
        for t in traces
        if t["decision_type"] == "answer_interpreted"
    ]
    quotes = [quote for quote in quotes if quote]
    sources_text = _normalized(" ".join(case.answers()))
    invented = [quote for quote in quotes if _normalized(quote) not in _normalized(" ".join(said))]
    detail = {
        "participant_turns": len(said),
        "nothing_more_turns": sum(answer == NOTHING_MORE for answer in said),
        "fallback_used": any(t.get("fallback_used") for t in traces),
        "key_quotes": quotes,
        "invented_quotes": invented,
    }
    if result is None:
        return RunResult(AGENT, case.id, run, None, latency, len(counting.calls), False,
                         {**detail, "error": "the interview did not close the question"})
    # Traceable: the result rests on the participant's answers, at least one quote the model gave as
    # the basis of its reading is literally in the case's sources, and no quote is invented. The
    # model quotes the participant's last message, which can be NOTHING_MORE, so not every quote
    # comes from a source.
    from_sources = any(_normalized(quote) in sources_text for quote in quotes)
    return RunResult(
        AGENT, case.id, run, result["status"], latency, len(counting.calls),
        bool(result["supporting_turns"]) and from_sources and not invented,
        {
            **detail,
            "reason": result["reason"],
            "requires_human_review": result["requires_human_review"],
            "evidence_pending": result["evidence_pending"],
            "follow_ups_used": result["follow_ups_used"],
            "rule_id": next((t["prompt_id"] for t in reversed(traces) if t["decision_type"] == "status_assessed"), None),
        },
    )


def run_all(
    cases: list[EvaluationCase],
    llm: LLM,
    kb: KnowledgeBase,
    repeats: int = 1,
    approaches: tuple[str, ...] = APPROACHES,
    max_follow_ups: int = 3,
    progress=None,
) -> list[RunResult]:
    """Every case with every approach, `repeats` times, in that order."""
    results = []
    for run in range(1, repeats + 1):
        for case in cases:
            for approach in approaches:
                if approach == AGENT:
                    result = run_agent(case, llm, kb, max_follow_ups, run)
                else:
                    result = run_single_shot(case, llm, run)
                results.append(result)
                if progress:
                    progress(result)
    return results


# --- Measures -----------------------------------------------------------------------------------


def summarize(cases: list[EvaluationCase], results: list[RunResult]) -> dict:
    """Accuracy, consistency, traceability and time of each approach against the reference."""
    reference = {case.id: case.reference for case in cases}
    scenario_class = {case.id: case.scenario_class for case in cases}
    summary = {}
    for approach in sorted({r.approach for r in results}, key=APPROACHES.index):
        runs = [r for r in results if r.approach == approach]
        by_case: dict[str, list[RunResult]] = {}
        for r in runs:
            by_case.setdefault(r.case_id, []).append(r)
        per_class: dict[str, list[int]] = {}
        for r in runs:
            counts = per_class.setdefault(scenario_class[r.case_id], [0, 0])
            counts[0] += r.status == reference[r.case_id]
            counts[1] += 1
        latencies = sorted(r.latency_ms for r in runs)
        summary[approach] = {
            "runs": len(runs),
            "correct": sum(r.status == reference[r.case_id] for r in runs),
            "no_output": sum(r.status is None for r in runs),
            "per_class": {name: {"correct": c, "runs": n} for name, (c, n) in per_class.items()},
            "confusion": {
                f"{expected} -> {got}": count for (expected, got), count in _count_pairs(runs, reference).items()
            },
            # A case is consistent when every run gave the same status; it needs two runs or more.
            "consistent_cases": sum(len({r.status for r in rs}) == 1 for rs in by_case.values() if len(rs) > 1),
            "repeated_cases": sum(len(rs) > 1 for rs in by_case.values()),
            "traceable": sum(r.traceable for r in runs),
            "latency_ms": {"p50": _percentile(latencies, 50), "p95": _percentile(latencies, 95)},
            "model_calls": sum(r.model_calls for r in runs),
        }
    summary["disagreements"] = _disagreements(cases, results)
    return summary


def render_summary(summary: dict) -> str:
    """The summary as a Markdown table, followed by the cases where an approach missed the reference."""
    approaches = [a for a in APPROACHES if a in summary]
    lines = ["| Measure | " + " | ".join(approaches) + " |", "| --- |" + " --- |" * len(approaches)]

    def row(label, value):
        lines.append(f"| {label} | " + " | ".join(value(summary[a]) for a in approaches) + " |")

    row("Accuracy against the reference", lambda s: _share(s["correct"], s["runs"]))
    row("Runs without usable output", lambda s: str(s["no_output"]))
    row("Consistent over repeated runs", lambda s: _share(s["consistent_cases"], s["repeated_cases"]))
    row("Traceable to the given sources", lambda s: _share(s["traceable"], s["runs"]))
    row("Time per case, p50 / p95 (s)",
        lambda s: f"{s['latency_ms']['p50'] / 1000:.1f} / {s['latency_ms']['p95'] / 1000:.1f}")
    row("Model calls per run", lambda s: f"{s['model_calls'] / s['runs']:.1f}" if s["runs"] else "-")
    classes = sorted({name for a in approaches for name in summary[a]["per_class"]})
    for name in classes:
        row(f"Accuracy, {name.replace('_', ' ')}",
            lambda s, name=name: _share(s["per_class"].get(name, {}).get("correct", 0),
                                         s["per_class"].get(name, {}).get("runs", 0)))
    lines += ["", "| Case | Reference | " + " | ".join(approaches) + " |",
              "| --- | --- |" + " --- |" * len(approaches)]
    for item in summary["disagreements"]:
        lines.append(f"| {item['case_id']} | {item['reference']} | "
                     + " | ".join(", ".join(item["statuses"].get(a, [])) or "-" for a in approaches) + " |")
    if not summary["disagreements"]:
        lines.append("| none | | " + " | ".join("" for _ in approaches) + " |")
    return "\n".join(lines) + "\n"


def result_dicts(results: list[RunResult]) -> list[dict]:
    return [asdict(result) for result in results]


# --- Helpers ------------------------------------------------------------------------------------


def _waiting_for_answer(graph, config) -> bool:
    return any(task.interrupts for task in graph.get_state(config).tasks)


def _ms_since(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


_CITATION = re.compile(r"\b(?:INT|POL|RR)-[A-Z0-9.-]*[A-Z0-9]")


def _cited_ids(text: str) -> list[str]:
    return _CITATION.findall(text)


def _normalized(text: str) -> str:
    return " ".join(text.lower().split())


def _percentile(values: list[int], percent: int) -> int:
    """Nearest-rank percentile; 0 for no values."""
    if not values:
        return 0
    rank = max(1, -(-len(values) * percent // 100))
    return values[rank - 1]


def _share(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else "-"


def _count_pairs(runs: list[RunResult], reference: dict[str, str]) -> Counter:
    return Counter(sorted(((reference[r.case_id], r.status) for r in runs), key=str))


def _disagreements(cases: list[EvaluationCase], results: list[RunResult]) -> list[dict]:
    """Cases where at least one run of an approach missed the reference, with every run's status."""
    items = []
    for case in cases:
        statuses = {
            approach: [str(r.status) for r in results if r.case_id == case.id and r.approach == approach]
            for approach in APPROACHES
        }
        if any(status != case.reference for runs in statuses.values() for status in runs):
            items.append({"case_id": case.id, "reference": case.reference,
                          "statuses": {a: s for a, s in statuses.items() if s}})
    return items
