# Interview agent

First vertical slice of the Agentic GRC agent (E0-04 / E0-06, HU-05, HU-06, HU-08):
a conversational interview over 3 identity-and-access questions, in English,
with adaptive follow-ups, deterministic status rules and a decision trace for every step.
By default, inference runs through Ollama on the backend host. Interview answers, transcripts, results, and checkpoints are still persisted to the configured PostgreSQL/Supabase database, which may be remote. A remote `AGRC_OLLAMA_HOST` receives interview content and requires HTTPS, explicit transfer approval, and a documented topology.

The agent lives in `backend/app/agent/` and the interview API runs it through
`app/services/interview_agent.py`. Commands below run from the `backend/` folder.

## Quick start

```bash
# 1. Ollama (https://ollama.com) running locally, plus the default model
ollama pull llama3.1:8b

# 2. Python 3.11+, from the backend/ folder
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Agent tests (no Ollama and no database needed: they use a fake LLM)
pytest tests/agent

# 4. Talk to the agent
python scripts/run_interview.py --only IAM-01   # type /quit to stop

# 5. Compare models on the labelled cases (accuracy + latency p50/p95)
ollama pull qwen2.5:7b
python scripts/benchmark_models.py qwen2.5:7b llama3.1:8b
```

Settings (env vars): `AGRC_LLM_MODEL` (default `llama3.1:8b`, see the decision record),
`AGRC_OLLAMA_HOST`, `AGRC_LLM_TIMEOUT_S` (default 8), `AGRC_LLM_RETRIES` (default 1, invalid output only),
`AGRC_MAX_FOLLOW_UPS` (default 3), `AGRC_KB_PATH` (the scripts' knowledge-base file, default
`data/kb_demo.yaml`). The backend reads the same names through `app/core/config.py`.

## Design: the LLM interprets, code decides

```
START → ask_question → wait_for_answer → interpret ─┬─ clarify ───┐
             ▲                                      ├─ follow_up ─┤→ wait_for_answer
             └──── (next question) ── close_control ←─ close ─────┘ → END
```

| Piece | File | Role |
|---|---|---|
| Interpretation | `prompts.py`, `llm.py` | LLM returns an `AnswerInterpretation` validated by Pydantic (Ollama `format` = JSON schema, temperature 0). It always sees the **whole dialogue on the current question**, so follow-ups accumulate. |
| Decision | `rules.py` | Pure Python. Picks clarify / follow-up / close, *what* is missing (scope, evidence, gap, justification…) and the status. Each branch has a `rule_id` stored in the trace. Same input → same decision. |
| Phrasing | `prompts.py` | The LLM only writes the wording of follow-ups and clarifications, citing what the participant said. |
| Degradation | `fallback.py`, `prompts.FALLBACK_FOLLOW_UPS` | If Ollama fails or times out: keyword interpretation (confidence 0.3) and template questions. The interview never stops, but a fallback interpretation never closes a control on its own (see the rules below). |
| Pause / resume | `graph.py` | `interrupt()` + a checkpointer keyed by `thread_id` (HU-09). The backend uses the Postgres checkpointer (`app/services/langgraph_checkpointer.py`, thread = interview session id); the CLI uses `MemorySaver`. |
| Traces | `trace.py` | Each decision is added to the graph state (`traces`) and the backend writes it to `decision_traces`. Fields follow the AGRC-15 trace schema (`decision_type`, `control_ids`, `sources`, `prompt_id`/`prompt_version`, `kb_version`, `output`, `rationale`, `confidence`, `requires_human_review`) plus `latency_ms` and `fallback_used`. |

Rules worth discussing with the team / Aligo (`rules.py`):

- A plain "no" closes as `not_implemented` without a follow-up (HU-06).
- A "yes" closes as `implemented` only with scope described, and only after one evidence request.
  Evidence is requested once per question, whatever the later answers look like, and even when the
  follow-up budget is used up; if the answer is still vague after that, the agent asks for the missing
  detail instead. Evidence stays pending: an answer is an attestation, not proof.
- The evidence request is a template built from the knowledge-base `evidence_examples`, not an LLM call,
  so that turn costs one model call instead of two.
- The rule does not use the model's `mentions_evidence` flag, which is only measured: `llama3.1:8b` got it
  right in 5 of 6 labelled cases with prompt v0.3.0, a sample too small to rely on.
- Every result is preliminary (`is_preliminary: true`) until an expert reviews it, and carries the confidence
  and the mapped control ids.
- After 3 follow-ups an unsupported "yes" closes as `not_assessed` + human review — never as compliant.
- `not_applicable` requires a justification (HU-08).
- An interpretation with confidence < 0.5 (always the case for the keyword fallback) never sets a status:
  the agent asks one focused clarification, and if the answer is still unclear it closes as
  `not_assessed` with human review.

## Knowledge base

Each knowledge-base version is one YAML file in `app/agent/data/`, registered in
`app/services/knowledge_bases.py`; an assessment's interview loads the file of the assessment's
`kb_version`. Both versions are **provisional**:

- `kb_demo.yaml` (`demo-0.2`, the default): 3 questions mapped to PR.AA-01/03/05.
- `kb_csf_0_3.yaml` (`csf-0.3`): 35 questions in 16 of Aligo's topical modules for the 22-subcategory
  MVP scope, with many-to-many mappings ([scope, mappings and open items](../../../docs/knowledge-base/csf-0.3.md)).

The files mirror the `questions` + `question_control_mappings` tables of the DB schema, so swapping
them for the real KB (E0-03) only changes the loader. In the backend, `AGRC_KB_PATH` replaces only
the version written in that file; the scripts load the file it names.

When a later question maps to a subcategory that an earlier question of the assessment already
assessed (in this session, or in an earlier one: `earlier_answers` in `initial_state`, AGRC-260), `close_control` proposes one status from all of those answers (`aggregation.py`, rule
`rule:combined_answers`) instead of letting the last answer replace the earlier ones.

## Evaluation set

`evals/interpret_cases.yaml`: 20 labelled answers (vague yes, partial, unsure,
clarification, off-topic, multi-turn…). `tests/agent/test_rules.py` checks the labels are
consistent with the rules; `scripts/benchmark_models.py` measures each model against them.
Note: quote `"yes"` / `"no"` in YAML, otherwise they load as booleans.

Prompts, knowledge bases and evaluation cases are in English (`language_code: en` in each KB).
To add another language, translate the KB files, `prompts.py` and the eval cases together.

## Not in this slice (next steps)

Linking uploaded evidence documents to agent results (E3). Contradictions between answers of the same
interview (HU-07) are detected by `consistency.py` from the knowledge base's `consistency_rules`; see
`docs/design/hu07-answer-contradictions.md`.
