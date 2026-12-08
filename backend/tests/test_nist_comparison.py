"""The agent against NIST's single-shot prompt (AGRC-177). A fake model; no database, no Ollama."""

import json
from pathlib import Path

import pytest
import yaml
from pydantic import BaseModel, ValidationError

from app.agent.llm import FAILURE_TIMEOUT, FakeLLM, LLMError
from app.agent.schemas import AnswerInterpretation, FollowUpQuestion
from app.services import nist_comparison
from app.services.assessment_scope import KB_SCOPES
from app.services.knowledge_bases import load_knowledge_base
from app.services.nist_comparison import (
    AGENT,
    BASELINE_ID,
    BASELINE_SYSTEM,
    NOTHING_MORE,
    PREFIX_STATUS,
    SINGLE_SHOT,
    CaseFile,
    EvaluationCase,
    ProfileRow,
    RunResult,
    baseline_prompt,
    load_cases,
    render_summary,
    run_agent,
    run_all,
    run_single_shot,
    summarize,
)
from scripts.compare_nist_baseline import main

CASES = load_cases()
KB = load_knowledge_base(CASES.kb_version)
NIST_PROMPT_UC2 = Path(__file__).resolve().parent / "data" / "nist_sp1353_uc2_rules.txt"
DIRECT_CONFIDENCE = 0.75  # a direct mapping (docs/knowledge-base/csf-0.3.md, section 3)


def case(**changes):
    base = {
        "id": "case-1",
        "subcategory": "ID.AM-01",
        "question": "AST-01",
        "scenario_class": "compliant",
        "reference": "implemented",
        "basis": "team",
        "basis_note": "Because.",
        "sources": [
            {"id": "INT-CIO", "locator": "Session 2", "text": "The inventory is reconciled quarterly. [E - workbook]"},
            {"id": "POL-HB-CM-8", "locator": "Handbook CM-8", "text": "An inventory must be maintained."},
        ],
    }
    return EvaluationCase.model_validate({**base, **changes})


def interpretation(category="yes", specificity="detailed", quote="reconciled quarterly", confidence=0.9, **changes):
    return AnswerInterpretation(
        intent="answer", category=category, specificity=specificity, mentions_scope=True,
        mentions_evidence=True, summary="Summary.", key_quote=quote, rationale="Read.", confidence=confidence,
        **changes,
    )


def profile_row(prefix="Strength", citations=("INT-CIO", "POL-HB-CM-8"), **changes):
    row = {
        "subcategory": "ID.AM-01", "column_g": "An inventory is required [POL-HB-CM-8].",
        "column_h_prefix": prefix, "column_h": "Reconciled quarterly [INT-CIO].", "citations": list(citations),
    }
    return ProfileRow.model_validate({**row, **changes})


class Explanation(BaseModel):
    # clarify_question serves two schemas: Clarification (explanation) and, for an ambiguous answer,
    # FollowUpQuestion (question). The fake answers both.
    explanation: str = "It means the list of devices."
    question: str = "Do you mean every device, or only some?"


def fake(interpret=None, row=None, follow_up="Which systems does it cover?"):
    return FakeLLM({
        "interpret_answer": interpret or (lambda user: interpretation()),
        "generate_follow_up": lambda user: FollowUpQuestion(question=follow_up),
        "clarify_question": lambda user: Explanation(),
        BASELINE_ID: row or (lambda user: profile_row()),
    })


# --- The evaluation cases (AGRC-178) ------------------------------------------------------------


def test_the_cases_cover_every_outcome_class_and_status():
    assert {c.scenario_class for c in CASES.cases} == {
        "compliant", "partially_compliant", "non_compliant", "ambiguous", "insufficient_evidence",
    }
    assert {c.reference for c in CASES.cases} == set(PREFIX_STATUS.values())


def test_each_case_asks_a_question_that_assesses_its_subcategory_directly():
    for c in CASES.cases:
        assert c.subcategory in KB_SCOPES[CASES.kb_version], c.id
        confidence = {m.node_code: m.confidence for m in KB.get(c.question).mappings}
        assert confidence.get(c.subcategory, 0) >= DIRECT_CONFIDENCE, c.id


def test_halverston_cases_quote_nist_documents_and_synthetic_cases_say_so():
    for c in CASES.cases:
        synthetic = c.id.startswith("syn-")
        for source in c.sources:
            assert source.locator.startswith("Synthetic") == synthetic, (c.id, source.id)
        # The NIST assessor's reading is the reference only for Halverston cases, and it is cited.
        if c.basis == "nist_assessor":
            assert not synthetic and "assessor observations" in c.basis_note, c.id


def test_the_reference_is_never_given_to_either_approach():
    for c in CASES.cases:
        given = " ".join(c.answers()) + baseline_prompt(c, "Outcome.")[1]
        assert "assessor" not in given.lower(), c.id
        assert c.basis_note not in given, c.id


def test_a_case_repeating_a_source_or_without_a_first_answer_is_refused():
    with pytest.raises(ValidationError, match="repeats a source id"):
        case(sources=[{"id": "INT-A", "locator": "x", "text": "a"}, {"id": "INT-A", "locator": "x", "text": "b"}])
    with pytest.raises(ValidationError, match="first answer"):
        case(sources=[{"id": "INT-A", "locator": "x", "text": "a", "turn": 2}])
    with pytest.raises(ValidationError):
        case(sources=[{"id": "DOC-1", "locator": "x", "text": "a"}])  # not a NIST citation ID
    with pytest.raises(ValidationError, match="unique"):
        CaseFile.model_validate({"version": "v", "kb_version": "csf-0.3",
                                 "cases": [case().model_dump(), case().model_dump()]})


def test_the_case_file_loads_from_any_path(tmp_path):
    path = tmp_path / "cases.yaml"
    path.write_text(yaml.safe_dump({"version": "v", "kb_version": "csf-0.3", "cases": [case().model_dump()]}))

    assert [c.id for c in load_cases(path).cases] == ["case-1"]


def test_the_participant_answers_by_turn_with_each_source_labelled():
    two_turns = case(sources=[
        {"id": "INT-REP", "locator": "Synthetic", "text": "More or less."},
        {"id": "INT-REP-2", "locator": "Synthetic", "text": "Every night, to a NAS.", "turn": 2},
    ])

    assert case().answers() == [
        "[INT-CIO] The inventory is reconciled quarterly. [E - workbook]\n\n[POL-HB-CM-8] An inventory must be maintained."
    ]
    assert two_turns.answers() == ["[INT-REP] More or less.", "[INT-REP-2] Every night, to a NAS."]


# --- The single-shot baseline -------------------------------------------------------------------


def test_the_baseline_keeps_nists_evidence_rules_and_prefixes_verbatim():
    # Lines copied unchanged from NIST SP 1353 ipd, Use Case 2 - Full Prompt (Aligo handover).
    for line in NIST_PROMPT_UC2.read_text(encoding="utf-8").splitlines():
        if line.strip():
            assert line in BASELINE_SYSTEM, line


def test_the_baseline_prompt_gives_the_outcome_and_every_source_with_its_id():
    system, user = baseline_prompt(case(), "Inventories of hardware managed by the organization are maintained")

    assert system == BASELINE_SYSTEM
    assert user.startswith("Column A: ID.AM-01 — Inventories of hardware managed by the organization are maintained")
    assert "[INT-CIO] (interview)\nThe inventory is reconciled quarterly." in user
    assert "[POL-HB-CM-8] (policy, standard or procedure)\nAn inventory must be maintained." in user


@pytest.mark.parametrize(("prefix", "status"), list(PREFIX_STATUS.items()))
def test_each_column_h_prefix_gives_a_status(prefix, status):
    result = run_single_shot(case(), fake(row=lambda user: profile_row(prefix)))

    assert result.status == status
    assert result.approach == SINGLE_SHOT and result.model_calls == 1


def test_a_baseline_row_citing_only_given_sources_is_traceable():
    result = run_single_shot(case(), fake())

    assert result.traceable is True
    assert result.detail["unknown_citations"] == [] and result.detail["subcategory_echoed"] is True


def test_a_baseline_row_citing_nists_evidence_marks_stays_traceable():
    # Seen with llama3.1:8b: it listed the notes' "[E - ...]" marks among its citations.
    row = profile_row(citations=["INT-CIO", "E - asset workbook", "POL-HB-CM-8"])

    result = run_single_shot(case(), fake(row=lambda user: row))

    assert result.traceable is True
    assert result.detail["other_citations"] == ["E - asset workbook"]
    assert result.detail["unknown_citations"] == []


def test_a_baseline_row_citing_no_source_id_is_not_traceable():
    row = profile_row(citations=["E - asset workbook"], column_g="Required.", column_h="Done.")

    result = run_single_shot(case(), fake(row=lambda user: row))

    assert result.traceable is False and result.detail["other_citations"] == ["E - asset workbook"]


def test_a_baseline_row_citing_an_unknown_source_or_nothing_is_not_traceable():
    invented = run_single_shot(case(), fake(row=lambda user: profile_row(citations=["INT-CIO", "RR-07"])))
    inline = run_single_shot(case(), fake(row=lambda user: profile_row(citations=[], column_h="Done [POL-HB-CA-2].")))
    uncited = run_single_shot(case(), fake(row=lambda user: ProfileRow(
        subcategory="ID.AM-01", column_g="Sources are silent.", column_h_prefix="Undetermined",
        column_h="Sources are silent.", citations=[])))

    assert invented.traceable is False and invented.detail["unknown_citations"] == ["RR-07"]
    assert inline.traceable is False and "POL-HB-CA-2" in inline.detail["unknown_citations"]
    assert uncited.traceable is False


def test_a_failed_baseline_call_has_no_status():
    result = run_single_shot(case(), fake(row=lambda user: LLMError("slow", reason=FAILURE_TIMEOUT)))

    assert result.status is None and result.traceable is False
    assert result.detail == {"error": FAILURE_TIMEOUT}


# --- The agent ----------------------------------------------------------------------------------


def test_the_agent_asks_for_evidence_then_closes_a_detailed_yes_as_implemented():
    llm = fake()
    result = run_agent(case(), llm, KB)

    assert result.approach == AGENT and result.status == "implemented"
    assert result.detail["rule_id"] == "rule:yes_detailed"
    assert result.detail["participant_turns"] == 2 and result.detail["nothing_more_turns"] == 1
    # It saw the sources as the participant's first answer, then NOTHING_MORE after asking for evidence.
    answers = [user for prompt_id, user in llm.calls if prompt_id == "interpret_answer"]
    assert "[INT-CIO] The inventory is reconciled quarterly." in answers[0] and NOTHING_MORE in answers[1]
    assert result.traceable is True


def test_the_agent_gets_the_second_turn_only_when_it_asks_again():
    two_turns = case(sources=[
        {"id": "INT-REP", "locator": "Synthetic", "text": "Yes, more or less."},
        {"id": "INT-REP-2", "locator": "Synthetic", "text": "Every night to a NAS, nothing offline.", "turn": 2},
    ], reference="partially_implemented")

    def interpret(user):
        if "Every night" in user:
            return interpretation("partial", quote="nothing offline")
        return interpretation("yes", "vague", quote="more or less")

    llm = fake(interpret=interpret)
    result = run_agent(two_turns, llm, KB)

    assert result.status == "partially_implemented"
    assert result.detail["participant_turns"] == 2 and result.detail["nothing_more_turns"] == 0
    assert "[INT-REP] Yes, more or less." in llm.calls[0][1] and "Every night" not in llm.calls[0][1]


def test_an_agent_quote_that_is_not_in_the_answers_is_not_traceable():
    result = run_agent(case(), fake(interpret=lambda user: interpretation(quote="a configuration export")), KB)

    assert result.status == "implemented"
    assert result.traceable is False
    assert result.detail["invented_quotes"] == ["a configuration export", "a configuration export"]


def test_an_agent_that_also_invents_a_quote_is_not_traceable():
    quotes = iter(["reconciled quarterly", "signed by the auditor"])
    result = run_agent(case(), fake(interpret=lambda user: interpretation(quote=next(quotes))), KB)

    assert result.detail["key_quotes"] == ["reconciled quarterly", "signed by the auditor"]
    assert result.detail["invented_quotes"] == ["signed by the auditor"]
    assert result.traceable is False


def test_an_agent_that_only_quotes_nothing_more_is_not_traceable():
    result = run_agent(case(), fake(interpret=lambda user: interpretation(quote=NOTHING_MORE)), KB)

    assert result.detail["invented_quotes"] == []
    assert result.traceable is False  # no quote comes from the case's sources


def test_the_agent_records_a_model_failure_as_a_fallback():
    result = run_agent(case(), fake(interpret=lambda user: LLMError("down")), KB)

    assert result.detail["fallback_used"] is True
    assert result.status is not None  # the deterministic fallback still closes the question


def test_an_agent_that_never_closes_is_stopped_without_a_status(monkeypatch):
    monkeypatch.setattr(nist_comparison, "MAX_PARTICIPANT_TURNS", 1)
    vague = fake(interpret=lambda user: interpretation("yes", "vague", quote="reconciled quarterly"))

    result = run_agent(case(), vague, KB)

    assert result.status is None and result.traceable is False
    assert result.detail["error"] == "the interview did not close the question"


def test_run_all_runs_each_case_with_each_approach_per_repeat():
    seen = []
    results = run_all([case(), case(id="case-2")], fake(), KB, repeats=2, progress=seen.append)

    assert [(r.run, r.case_id, r.approach) for r in results] == [
        (1, "case-1", AGENT), (1, "case-1", SINGLE_SHOT), (1, "case-2", AGENT), (1, "case-2", SINGLE_SHOT),
        (2, "case-1", AGENT), (2, "case-1", SINGLE_SHOT), (2, "case-2", AGENT), (2, "case-2", SINGLE_SHOT),
    ]
    assert seen == results
    assert [r.approach for r in run_all([case()], fake(), KB, approaches=(SINGLE_SHOT,))] == [SINGLE_SHOT]


# --- Measures -----------------------------------------------------------------------------------


def run(approach, case_id, status, run_number=1, latency=1000, traceable=True, calls=1):
    return RunResult(approach, case_id, run_number, status, latency, calls, traceable)


def test_summary_counts_accuracy_consistency_traceability_and_time():
    cases = [case(), case(id="case-2", scenario_class="non_compliant", reference="not_implemented")]
    results = [
        run(AGENT, "case-1", "implemented", 1, 2000, calls=3), run(AGENT, "case-1", "implemented", 2, 4000, calls=3),
        run(AGENT, "case-2", "not_implemented", 1, 1000), run(AGENT, "case-2", "partially_implemented", 2, 3000),
        run(SINGLE_SHOT, "case-1", "partially_implemented", 1, 500, traceable=False),
        run(SINGLE_SHOT, "case-1", "partially_implemented", 2, 700),
        run(SINGLE_SHOT, "case-2", None, 1, 900, traceable=False),
        run(SINGLE_SHOT, "case-2", "not_implemented", 2, 600),
    ]

    summary = summarize(cases, results)
    agent, single = summary[AGENT], summary[SINGLE_SHOT]

    assert (agent["correct"], agent["runs"], agent["no_output"]) == (3, 4, 0)
    assert (single["correct"], single["runs"], single["no_output"]) == (1, 4, 1)
    assert agent["per_class"] == {"compliant": {"correct": 2, "runs": 2}, "non_compliant": {"correct": 1, "runs": 2}}
    assert (agent["consistent_cases"], agent["repeated_cases"]) == (1, 2)
    assert (single["consistent_cases"], single["repeated_cases"]) == (1, 2)
    assert agent["traceable"] == 4 and single["traceable"] == 2
    assert agent["latency_ms"] == {"p50": 2000, "p95": 4000}
    assert single["latency_ms"] == {"p50": 600, "p95": 900}
    assert agent["model_calls"] == 8
    assert agent["confusion"] == {
        "implemented -> implemented": 2, "not_implemented -> not_implemented": 1,
        "not_implemented -> partially_implemented": 1,
    }
    assert single["confusion"]["not_implemented -> None"] == 1
    assert summary["disagreements"] == [
        {"case_id": "case-1", "reference": "implemented",
         "statuses": {AGENT: ["implemented", "implemented"], SINGLE_SHOT: ["partially_implemented", "partially_implemented"]}},
        {"case_id": "case-2", "reference": "not_implemented",
         "statuses": {AGENT: ["not_implemented", "partially_implemented"], SINGLE_SHOT: ["None", "not_implemented"]}},
    ]


def test_percentiles_are_nearest_rank_and_zero_without_values():
    assert nist_comparison._percentile([], 95) == 0
    assert nist_comparison._percentile([100, 200, 300, 400], 50) == 200
    assert nist_comparison._percentile([100, 200, 300, 400], 95) == 400


def test_the_counting_client_passes_warm_up_and_records_each_call():
    counting = nist_comparison.CountingLLM(fake())

    assert counting.warm_up() == 0 and counting.model_name == "fake"
    run_single_shot(case(), counting)
    assert [call["prompt_id"] for call in counting.calls] == [BASELINE_ID]


def test_a_case_with_one_run_does_not_count_for_consistency():
    summary = summarize([case()], [run(AGENT, "case-1", "implemented")])

    assert (summary[AGENT]["consistent_cases"], summary[AGENT]["repeated_cases"]) == (0, 0)
    assert summary["disagreements"] == []


def test_the_rendered_summary_shows_each_measure_and_each_miss():
    cases = [case(), case(id="case-2", scenario_class="ambiguous", reference="partially_implemented")]
    results = [run(AGENT, "case-1", "implemented", latency=12_300), run(SINGLE_SHOT, "case-1", "implemented", latency=4_100),
               run(AGENT, "case-2", "not_assessed"), run(SINGLE_SHOT, "case-2", "partially_implemented")]

    markdown = render_summary(summarize(cases, results))

    assert "| Measure | agent | single_shot |" in markdown
    assert "| Accuracy against the reference | 1/2 (50%) | 2/2 (100%) |" in markdown
    assert "| Consistent over repeated runs | - | - |" in markdown
    assert "| Time per case, p50 / p95 (s) | 1.0 / 12.3 | 1.0 / 4.1 |" in markdown
    assert "| Accuracy, ambiguous | 0/1 (0%) | 1/1 (100%) |" in markdown
    assert "| case-2 | partially_implemented | not_assessed | partially_implemented |" in markdown


def test_the_rendered_summary_says_when_nothing_was_missed():
    markdown = render_summary(summarize([case()], [run(AGENT, "case-1", "implemented")]))

    assert "| none |" in markdown


# --- The script ---------------------------------------------------------------------------------


def test_the_script_runs_both_approaches_and_writes_every_run(tmp_path, capsys):
    only = ["hcb-hardware-inventory", "syn-admin-mfa-report-only"]

    code = main(["--repeats", "2", "--only", *only, "--results-dir", str(tmp_path)], llm=fake())

    assert code == 0
    [path] = list(tmp_path.glob("*-nist-baseline-fake.json"))
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["model"] == "fake" and record["kb_version"] == "csf-0.3"
    assert record["cases_version"] == CASES.version
    assert record["settings"]["repeats"] == 2 and record["settings"]["temperature"] == 0
    assert record["prompts"][BASELINE_ID] == nist_comparison.BASELINE_VERSION
    assert record["prompts"]["interpret_answer"]
    assert len(record["runs"]) == 8 and {r["case_id"] for r in record["runs"]} == set(only)
    assert record["summary"][AGENT]["runs"] == 4
    out = capsys.readouterr().out
    assert "| Accuracy against the reference |" in out and str(path) in out


def test_the_script_runs_one_approach_and_refuses_unknown_cases(tmp_path, capsys):
    assert main(["--only", "nope", "--results-dir", str(tmp_path)], llm=fake()) == 2
    assert "Unknown case ids: nope" in capsys.readouterr().err

    assert main(["--repeats", "1", "--approach", "single_shot", "--only", "hcb-hardware-inventory",
                 "--results-dir", str(tmp_path)], llm=fake()) == 0
    record = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    assert {r["approach"] for r in record["runs"]} == {SINGLE_SHOT}


def test_the_document_lists_every_case_with_its_reference():
    document = (Path(__file__).resolve().parents[2] / "docs" / "testing" / "nist-baseline-comparison.md").read_text(
        encoding="utf-8"
    )
    for c in CASES.cases:
        row = (f"| `{c.id}` | {c.subcategory} | {c.question} | {c.scenario_class.replace('_', ' ')} | "
               f"{c.reference} | {c.basis.replace('_', ' ')} |")
        assert row in document, c.id
    assert f"`{CASES.version}`" in document or f"version: {CASES.version}" in document


RESULTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "testing" / "results"


@pytest.mark.parametrize("path", sorted(RESULTS_DIR.glob("*-nist-baseline-*.json")), ids=lambda p: p.name)
def test_committed_results_match_their_runs_and_the_document(path):
    # The raw runs of a real comparison (AGRC-179). The measures are recomputed from the runs, and
    # the table in the document is the one they give. A change to the cases needs a new run.
    record = json.loads(path.read_text(encoding="utf-8"))
    summary = summarize(CASES.cases, [RunResult(**r) for r in record["runs"]])
    document = (RESULTS_DIR.parent / "nist-baseline-comparison.md").read_text(encoding="utf-8")

    assert record["cases_version"] == CASES.version
    assert json.loads(json.dumps(summary)) == record["summary"]
    assert render_summary(summary) in document
    assert path.name in document
