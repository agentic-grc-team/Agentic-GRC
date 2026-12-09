# Decision Record 0005 — Gemini as an optional hosted model, for synthetic data only

Status: Accepted for synthetic data (Aligo, 2 December 2026). Gemini approved for the Beta user tests (Aligo, 7 December 2026). Real or anonymized client data is out of scope.
Date: 2026-12-02
Backlog: AGRC-201 (Confirm Aligo inputs and acceptance rules), Sprint 7
Author: Mihailo Drobnjak (Product Owner)

This record adds one hosted model to the inference boundary of [ADR 0003](0003-interview-data-governance.md). It does not change the data gates of ADR 0003 or the data policy of [ADR 0002](0002-agent-architecture-llm-data-policy.md) for client data: those still apply in full.

## Context

The interview agent runs `llama3.1:8b` through Ollama. On the Beta (UdeA VM, Tesla M10) every turn takes longer than the 10 s target: on 2026-11-26 the per-turn latency was p50 16.4 s and p95 36.6 s, with 26 of 26 turns over 10 s (`docs/ollama-setup.md`, benchmark table). Most of the time goes to reading the prompt on that GPU.

Aligo offered two options. Their Airtop 3 server is CPU-only and is now assigned to a client project, and CPU inference of the same model would not be faster than the current setup (the team measured CPU-only inference of the quantized model on the UdeA VM in Sprint 5: 3.1–3.7 tokens/s, about 40 s per model call). They also offered a Gemini API key.

ADR 0002 allows synthetic test data to go to a hosted model only if the team decides to compare against one, and ADR 0003 requires explicit transfer approval and a documented topology for any remote model. Aligo approved this use in writing on 2 December 2026:

- Ollama stays the default, and Gemini is a configurable alternative.
- Synthetic data only, both with Gemini and on the Beta.
- The API key is shared through a secure channel.
- Gemini is benchmarked first. If hosted inference is still needed after that, Aligo would provide an authenticated API endpoint rather than access to a server.

## Decisions

### 1. Provider

- The model provider is a setting. **Ollama is the default.** Gemini is used only when the deployment selects it explicitly.
- There is **no automatic switch** between providers. If the selected provider fails or times out, the existing degradation applies (deterministic fallback, draft results sent to expert review, ADR 0003). The interview never moves to another provider on its own.
- Every model decision keeps recording `model_name`, `prompt_id` and `prompt_version` in its trace, so results from Gemini and from Llama can always be told apart.

### 2. Data

- **Synthetic data only.** This covers development, the benchmark, the Beta and the guided test with Aligo. Testers follow the synthetic script in the review package.
- While Gemini is selected, `INTERVIEW_DATA_MODE` must be `synthetic`. `approved_anonymized` and `real` are refused with Gemini until a new decision record approved by Aligo covers them. That record would need at least the redaction rules of ADR 0002 (names, emails, domains and asset names removed before sending) and the external-transfer terms of ADR 0003.
- The interview screen shows that only synthetic data may be entered while a hosted model is in use. ADR 0003 notes that free text cannot be classified reliably, so this depends on the people entering it and cannot be enforced by the API.

### 3. What is sent to Gemini

Only the interview prompts are sent: the system instructions, the question text, its intent and the dialogue about that question (the agent's turns and the participant's replies). This is the input of interpretation, follow-up and clarification prompts.

The following are not sent:

- Uploaded documents and their extracted text. Passage matching (HU-12) is lexical and runs locally.
- Answers accepted from documents (HU-13). Since #99 they are left out of every model prompt.
- Microsoft 365 configuration data (HU-28).
- Reports, results, traces and checkpoints. They stay in PostgreSQL.

If a future feature sends any of these to a model, it needs its own decision.

### 4. Configuration and secrets

- Selecting Gemini requires the same explicit approvals as a remote Ollama host in `app/core/config.py`: `INTERVIEW_EXTERNAL_TRANSFER_APPROVED=true` and `INTERVIEW_TOPOLOGY_DOCUMENTED=true`, plus the API key. Settings validation fails without them, so Gemini cannot be turned on by accident. This record is the approval and the topology description those flags refer to, for synthetic data only.
- The API key is a secret. It is set only in the deployment environment on the VM, never in the repository, `.env.example`, a pull request, chat, a trace, a log or a checkpoint. It is received through the secure channel Aligo chooses. It is rotated or revoked when the project ends, or right away if it is exposed.
- Requests go over HTTPS to Google's API endpoint. The specific Gemini model and region are chosen in the benchmark and recorded in the deployment settings and the benchmark results.

### 5. Benchmark before use on the Beta

Gemini becomes the Beta's provider only after it is compared with `llama3.1:8b` on the same evaluation sets: `backend/evals/interpret_cases.yaml` and the Spanish set `backend/evals/interpret_cases_es.yaml`. The comparison uses the metrics of ADR 0003 and `docs/ollama-setup.md`:

- action accuracy and category accuracy, valid JSON output
- latency per call and per turn (p50, p95) and the share of turns over 10 s
- errors, timeouts and fallbacks
- cost per complete assessment

Acceptance criteria:

- action accuracy is not lower than Llama's on the same sets
- no invalid output that the deterministic fallback cannot handle
- most turns finish within 10 s

The results are recorded in `docs/ollama-setup.md`, or a benchmark document next to it, and shared with Aligo. If Gemini does not meet them, the Beta keeps Ollama, and Aligo's authenticated API endpoint is the next option.

## Terms of the provider

Google's [Gemini API Additional Terms of Service](https://ai.google.dev/gemini-api/terms), checked on 1 December 2026, distinguish unpaid from paid use. Content sent to unpaid services may be used to improve Google's products and may be read by human reviewers. API access counts as paid only through a Cloud project with an active billing account, and different rules apply to users in the EEA, Switzerland and the UK.

Aligo confirmed on 7 December 2026 (Francisco Muñoz) that the key belongs to a Google Cloud project linked to Aligo's corporate billing account, with billing active and a monthly spending cap. The paid-service terms therefore apply: prompts and responses are not used to improve Google's products. This does not widen the data scope: only synthetic data is sent.

## Benchmark result and use on the Beta

The benchmark of decision 5 was run on 6 December 2026 (`docs/ollama-setup.md`). `gemini-3.5-flash` met the acceptance criteria: action accuracy 100% on both evaluation sets (as `llama3.1:8b`), no invalid output, and turn latency p95 4.7 s (English) and 4.4 s (Spanish) against 36.6 s and 35.8 s for Llama, at about USD 0.002 per turn.

Aligo approved on 7 December 2026:

- **Gemini is enabled on the Beta for the user tests**, with synthetic data only (`INTERVIEW_DATA_MODE=synthetic`, enforced by the configuration checks).
- **The local model stays available.** Ollama keeps running on the Beta and can be restored at any time by setting `AGRC_LLM_PROVIDER=ollama` and restarting the API. There is still no automatic switch.
- **Every test record says which model was used** (`gemini-3.5-flash` or `llama3.1:8b`). The decision traces also record `model_name` for every model decision.
- Real or anonymized client data stays out of scope.

## Not chosen

- **Airtop 3 with Llama on CPU.** It is not available, and it would be slower than the current GPU setup.
- **Gemini as the only provider.** It would make the platform depend on an external service and on a data-transfer approval that covers only synthetic data.
- **Automatic switching from Ollama to Gemini when Ollama is slow.** Data could reach a hosted model without anyone selecting it, and results from two models would be mixed in one interview without anyone choosing it.

## Consequences

- AGRC-195 (deploying on Aligo's infrastructure) is no longer needed. AGRC-194 and AGRC-240 are limited to the authenticated API endpoint, if one is needed after the benchmark.
- A new task adds the configurable provider, the configuration checks and the notice in the interview screen. Another task runs the benchmark.
- Prompts may need model-specific tuning. A changed prompt keeps the versioning rule: a new `prompt_version`, evaluated on the same sets.

## Open items with Aligo

| Item | Needed |
| --- | --- |
| Billing | **Answered 7 December 2026:** Aligo's corporate billing account, billing active, monthly spending cap; paid-service terms apply |
| Model and region | Any preference for the Gemini model or the data region; otherwise the benchmark decides |
| Key lifecycle | Who rotates the key and when it is revoked after the project |
| Real data | Out of scope here. Using real or anonymized client data with a hosted model needs a new record approved by Aligo |
