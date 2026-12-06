# Ollama Setup and Benchmark Guide

Guide for setting up, configuring, and benchmarking Ollama for the Agentic GRC interview agent.

## 1. What runs where

For the default demo setup, Ollama runs on the backend host at `http://127.0.0.1:11434`.
The backend sends interview prompts to the endpoint configured by `AGRC_OLLAMA_HOST`.
With the loopback default, inference runs on the backend host and prompts are not sent to a hosted LLM provider. Assessment answers, transcripts, results, and LangGraph checkpoints are persisted to the configured PostgreSQL/Supabase database, which may be remote. If `AGRC_OLLAMA_HOST` points to a remote model host, interview content is sent to that endpoint; remote endpoints require HTTPS, explicit transfer approval, and a documented topology. These settings do not anonymize the content.

## 2. Installation

### Windows
1. Download the Windows installer from [ollama.com](https://ollama.com).
2. Run the installer. Ollama will start and run in the background (visible in the system tray).
3. Open `cmd` or PowerShell and pull the default model:
   ```cmd
   ollama pull llama3.1:8b
   ```
4. Verify that Ollama is running and the model is available:
   ```cmd
   ollama list
   curl http://127.0.0.1:11434/api/tags
   ```
   In PowerShell, type `curl.exe` instead of `curl` (in Windows PowerShell, `curl` is an alias for `Invoke-WebRequest`).

### macOS
1. Download the macOS application from [ollama.com](https://ollama.com) or install via Homebrew:
   ```bash
   brew install ollama
   ```
2. Start Ollama and pull the default model. With the app, open Ollama from Applications. With Homebrew, start it as a background service first:
   ```bash
   brew services start ollama
   ollama pull llama3.1:8b
   ```
3. Verify that the model is ready:
   ```bash
   ollama list
   curl http://127.0.0.1:11434/api/tags
   ```

## 3. Settings

Every runtime setting can be configured in `backend/.env` (or via environment variables). The settings read by `backend/app/core/config.py` are:

| Variable | Default | Description |
|---|---|---|
| `AGRC_OLLAMA_HOST` | `http://127.0.0.1:11434` | Endpoint where Ollama listens for API requests. |
| `AGRC_OLLAMA_API_KEY` | not set | Bearer token for a remote model host (see "Remote model host"). Not needed locally. |
| `AGRC_LLM_MODEL` | `llama3.1:8b` | Ollama model identifier to use. |
| `AGRC_LLM_TIMEOUT_S` | `8` | Timeout per call in seconds (keeps the turn under the 10 s NFR). Set to `15` for the demo and `40` on the Tesla M10 VM (see `docs/deployment-vm.md`). |
| `AGRC_LLM_RETRIES` | `1` | Number of retries on malformed structured output. |
| `AGRC_LLM_KEEP_ALIVE` | `30m` | Duration to keep the model loaded in memory between turns. |
| `AGRC_LLM_NUM_PREDICT` | `320` | Maximum token cap for generated outputs to constrain latency (32 to 2048). |
| `AGRC_MAX_FOLLOW_UPS` | `3` | Maximum adaptive follow-up questions per control before closing (HU-06). |
| `AGRC_KB_PATH` | `None` (`backend/app/agent/data/kb_demo.yaml` in the scripts) | Development override: a YAML knowledge-base file. The backend uses it only for assessments of the `kb_version` written in the file; the scripts load it instead of the demo file. |

### Remote model host

Local development keeps the default: Ollama on `http://127.0.0.1:11434`, with no key. To use a model on another machine, the backend checks its settings at startup, before `/health` answers, and refuses to start unless all of these are set:

- `AGRC_OLLAMA_HOST` is an `https://` URL without credentials in it.
- `AGRC_OLLAMA_API_KEY` is set to a non-blank value (an empty or whitespace-only value counts as not set). Ollama has no authentication of its own, so the remote host must put it behind a reverse proxy that checks `Authorization: Bearer <key>` and rejects other requests. The backend sends this header on every call.
- `INTERVIEW_EXTERNAL_TRANSFER_APPROVED=true` and `INTERVIEW_TOPOLOGY_DOCUMENTED=true`, because interview answers leave the backend host.

The scripts (`benchmark_models.py`, `run_interview.py`) do not load the backend settings, so the model client itself also refuses any non-loopback host that is not `https://`, before it sends a request.

Keep the key in `backend/.env` or in the host's secret store, never in the repository. Check the connection with `python -m app.cli warm-up-model`; it prints the host but never the key.

If the remote model is slow or unreachable, each call fails after `AGRC_LLM_TIMEOUT_S` and the interview continues with the keyword fallback: those answers get low confidence and go to expert review. Network latency adds to every turn, so measure it with the benchmark (section 5) on the real host before a demo.

### Hosted model: Gemini (ADR 0005)

[ADR 0005](decisions/0005-hosted-model-synthetic-data.md) allows Gemini as an alternative to Ollama, **for synthetic data only**. Ollama stays the default, and the backend never switches provider on its own: if Gemini fails or times out, the turn uses the keyword fallback, as with Ollama.

| Variable | Default | Description |
|---|---|---|
| `AGRC_LLM_PROVIDER` | `ollama` | `gemini` sends the interview prompts to the Gemini API. |
| `GEMINI_API_KEY` | none | The key from Aligo. Only in the deployment environment (`/etc/agentic-grc/backend.env` on the VM), never in the repository, a pull request or chat. |
| `AGRC_GEMINI_MODEL` | `gemini-3.5-flash` | The Gemini model, chosen with the benchmark (section 5). |
| `AGRC_GEMINI_THINKING_LEVEL` | `low` | How much the model reasons before answering (`minimal`, `low`, `medium`, `high`); empty keeps the model's own default. More reasoning means more latency and more tokens. |
| `AGRC_GEMINI_MAX_OUTPUT_TOKENS` | `2048` | Room for the JSON answer plus the reasoning tokens, which count against the same limit. |

`AGRC_LLM_TIMEOUT_S` and `AGRC_LLM_RETRIES` apply to Gemini too. The backend refuses to start with `AGRC_LLM_PROVIDER=gemini` unless `GEMINI_API_KEY` is set, `INTERVIEW_EXTERNAL_TRANSFER_APPROVED=true`, `INTERVIEW_TOPOLOGY_DOCUMENTED=true` and `INTERVIEW_DATA_MODE=synthetic`. While a hosted model is in use (Gemini, or a remote Ollama host), the interview screen tells participants to enter synthetic data only.

The key travels in the `x-goog-api-key` header over HTTPS. Error messages and traces keep only the HTTP status code, never the key or the response body. Traces record `model_name`, so Gemini and Llama results can be told apart; for Gemini, `model_timings` has token counts (including `thinking_tokens`) but no durations, because the API reports none.

`python -m app.cli warm-up-model` prints the selected Gemini model and exits: there is nothing to load.

## 4. Alpha demo checklist

- Run on the MacBook Air M4, never on a CPU-only laptop.
- In `backend/.env`, set `AGRC_LLM_TIMEOUT_S=15`, so a slow call (p95 ≈ 11 s) does not fall back to keywords.
- Run `ollama serve` (or open the Ollama app), then run `python -m app.cli warm-up-model` from `backend/` just before the demo.
- After running database migrations, run `python -m app.cli init-interview-checkpointer` once on the demo database.
- **Create a fresh assessment for every demo run.** A restarted session can get stuck (#28 review).
- Show draft results with the consultant account; representatives should not see them yet.
- Keep the laptop plugged in to AC power.

## 5. Benchmark

To measure accuracy and latency across multiple runs and record hardware metrics:

### Execution
Run the benchmark script from the `backend/` directory with the virtual environment activated:
```bash
cd backend
python scripts/benchmark_models.py llama3.1:8b --repeat 3 --machine "<name>"
```
Add `--cases evals/interpret_cases_es.yaml` to run the Spanish answers instead; results are in [`testing/spanish-evaluation.md`](testing/spanish-evaluation.md).

To compare with Gemini (ADR 0005), name the model `gemini/<model>`; Ollama and Gemini models can run in the same command. The key comes from `GEMINI_API_KEY` in the environment, or `--env-file` reads only the `GEMINI_API_KEY` and `AGRC_GEMINI_*` lines of a file:
```bash
python scripts/benchmark_models.py llama3.1:8b gemini/gemini-3.5-flash --machine "<name>" \
  --env-file /etc/agentic-grc/backend.env
```
The cases are synthetic, so nothing else is sent. For Gemini the output also gives tokens per turn (input, output, reasoning): multiply them by the model's price per token for the cost per assessment. Cold load and the prompt-reading/generation split show as N/A or 0, because the API reports only token counts.

### Reading the output
The script outputs:
- **Per-field accuracy**: Accuracy on `intent`, `category`, `specificity`, `mentions_evidence`, and resulting `action` against labelled evaluation cases (first run).
- **p50 / p95 per call**: Median and 95th percentile latency for individual model invocations.
- **p50 / p95 per turn**: Turn latency, including follow-up generation or clarification calls when triggered (evidence requests use zero-cost templates).
- **Turns over 10 s**: Count and percentage of turns exceeding the 10-second non-functional requirement (HU-05 NFR).
- **Cold load**: Initial model load time into memory in milliseconds.
- **Failed**: Count of invalid structured outputs or network errors.

The benchmark also outputs a Markdown row that can be pasted directly into the table below, and saves full results to `backend/evals/results/<timestamp>-<model>.json`.

### Results

| Date | Machine | Model | Prompt version | p50/p95 per call | p50/p95 per turn | Turns over 10 s | Cold load | Evaluation / Notes |
|---|---|---|---|---|---|---|---|---|
| 2026-10-22 | HP laptop (CPU only) | llama3.1:8b | 0.3.0 (df6285e) | 22042 / 36075 ms | 34017 / 47654 ms | 24 (100%) | 24436 ms | not suitable |
| 2026-11-15 | UdeA VM, Tesla M10 (Vulkan) | llama3.1:8b | 0.3.0 | 13961 / 34327 ms | 19154 / 36932 ms | 24 (100%) | 4 ms | |
| 2026-11-26 | UdeA VM, Tesla M10 (Vulkan), `OLLAMA_NUM_PARALLEL=1` | llama3.1:8b | 0.3.2 | 14221 / 34653 ms | 16384 / 36605 ms | 26 (100%) | 12 ms | |
| 2026-11-26 | UdeA VM, Tesla M10 (Vulkan), `OLLAMA_NUM_PARALLEL=2` | llama3.1:8b | 0.3.2 | 14289 / 34908 ms | 16969 / 60063 ms | 26 (100%) | 4951 ms | first 2 cases cold after an Ollama restart (one timeout, the 60 s turn) |
| | MacBook Air M4 16GB | llama3.1:8b | 0.3.0 | | | | | (to be filled after demo Mac run) |
| 2026-12-06 | UdeA VM, Tesla M10 (Vulkan) | llama3.1:8b | 0.3.2 | 14010 / 34640 ms | 16923 / 36594 ms | 26 (100%) | 14 ms | same run as the Gemini row below; action 100%, category 86%, intent 96% |
| 2026-12-06 | UdeA VM (calls go to Google) | gemini/gemini-3.5-flash, thinking `low` | 0.3.2 | 1039 / 3755 ms | 1733 / 4749 ms | 0 (0%) | N/A | ADR 0005 benchmark, English set: action 100%, category 95%, intent 100%, 0 failed |
| 2026-12-06 | UdeA VM, Tesla M10 (Vulkan) | llama3.1:8b | 0.3.2 | 14119 / 35837 ms | 19753 / 35837 ms | 35 (100%) | 5 ms | Spanish set; action 100%, category 86%, intent 91% |
| 2026-12-06 | UdeA VM (calls go to Google) | gemini/gemini-3.5-flash, thinking `low` | 0.3.2 | 1430 / 3306 ms | 2100 / 4441 ms | 0 (0%) | N/A | ADR 0005 benchmark, Spanish set: action 100%, category 97%, intent 100%, 0 failed |

**Gemini against llama3.1:8b (ADR 0005), 2026-12-06.** Both evaluation sets (`interpret_cases.yaml`, 26 English cases, and `interpret_cases_es.yaml`, 35 Spanish cases; prompt 0.3.2), one run each, from the UdeA VM. Against the three acceptance criteria of [ADR 0005](decisions/0005-hosted-model-synthetic-data.md), Gemini meets all of them in both languages:

| Criterion | Set | llama3.1:8b (Tesla M10) | gemini-3.5-flash | Met |
|---|---|---|---|---|
| Action accuracy not lower than Llama's | English | 100% | 100% | yes |
| | Spanish | 100% | 100% | yes |
| No invalid output the fallback cannot handle | both | 0 failed | 0 failed | yes |
| Most turns within 10 s | English | 0 of 26 (p95 36.6 s) | 26 of 26 (p95 4.7 s) | yes |
| | Spanish | 0 of 35 (p95 35.8 s) | 35 of 35 (p95 4.4 s) | yes |

Gemini was also better on intent (English 100% vs 96%, Spanish 100% vs 91%) and category (95% vs 86%, 97% vs 86%), and equal on specificity and evidence mention. In both languages both models missed `followup-resolves-to-detailed` (evidence mention) and `review-only-when-asked` (category); Llama also read three vague Spanish answers (`es-mfa-unsure`, `es-mfa-na-vague`, `es-only-mfa-ni-idea`) as off-topic, which Gemini did not. It used about 645 input and 145 output tokens per turn, with almost no reasoning tokens (0 in English, 6 per turn in Spanish) at thinking level `low`. At the paid-tier price of USD 1.50 per million input tokens and USD 9.00 per million output tokens (checked on 2026-12-06), that is about USD 0.002 per turn, or roughly USD 0.15 for a 35-question assessment at two turns per question. Still to do before switching the Beta: Aligo's confirmation of the billing tier (ADR 0005, open items).

A shorter-output interpret prompt (0.4.0: word limits on `summary`, `key_quote` and `rationale`) was tried on 2026-10-24 and reverted, because action accuracy fell to 22/24. Both misses were MFA cases (`mfa-partial-detailed`, `mfa-followup-resolves-to-detailed`), and MFA is the first question of the demo. The alpha keeps the 0.3.0 prompt.

A narrower variant (0.3.1: a 12-word limit on `rationale` only, the one free-text field with no guidance) was tried on 2026-11-13 on the M4 Mac, 3 runs, and reverted. Action accuracy fell to 23/24 in every run (`offboarding-no-process` became `partial` → follow-up instead of `no` → close) and category accuracy fell from 86% to 76%. It only cut `interpret_answer` output from 115 to 99 tokens (p50), and the turn time varied more between runs of the same prompt than between prompts. Conclusion: with llama3.1:8b, changing the free-text field guidance changes how it classifies, so output length is not a safe latency lever.

The benchmark prints where the time goes ("Where the time goes" section, also in the results JSON): on the M4 Mac, generation is 88–89% of call time and prompt reading 11%, so shorter prompts would barely help there. On slower hardware (e.g. the Tesla M10), run the benchmark before choosing a lever.

On the UdeA VM (Tesla M10, Vulkan) the picture is different: prompt reading takes about 38% of call time and varies a lot between calls; `generate_follow_up` reads about 186 input tokens but takes 10 s at p50 (19.5 s at p95). `OLLAMA_NUM_PARALLEL=2` (2026-11-26) gives the same latency and accuracy as 1 for a single interview once the model is warm, and leaves room for two interviews at once, so the VM keeps 2. The KV cache grows from 512 MB to 1 GB (GPU memory 5.7 of 8 GB, all 33 layers still on the GPU). The benchmark runs cases one at a time, so it cannot show the gain for parallel interviews. Why prompt reading is slow on the M10 is still open: the prompt cache not being reused is one hypothesis, but 186 tokens should not take 10 s even without a cache.

## 6. Troubleshooting

- **Connection refused (`ConnectionError` / `Failed to connect`)**:
  Ollama is not running. Start the Ollama application or service (`ollama serve`).
- **Model not found (`model 'llama3.1:8b' not found`)**:
  The model has not been downloaded yet. Run `ollama pull llama3.1:8b`.
- **Slow first turn**:
  The model was unloaded from memory. Run `python -m app.cli warm-up-model` before starting, and check that `AGRC_LLM_KEEP_ALIVE` is set (default: `30m`).
- **Every turn falls back to heuristic keyword matching**:
  The per-call timeout is too low for the hardware. Increase `AGRC_LLM_TIMEOUT_S` (e.g. `15`).
- **The backend does not start: "A remote interview model requires ..."**:
  `AGRC_OLLAMA_HOST` points to another machine. Either set the missing setting named in the message (see "Remote model host") or point it back to `http://127.0.0.1:11434`.
- **Every answer returns 409 after a restart**:
  Use a fresh assessment for every demo run. A restarted session can get stuck.
- **Security warning**:
  **Do not expose Ollama on `0.0.0.0`** or on a shared/public network. Ollama provides no authentication or authorization out of the box. Keep it bound to `localhost` (`127.0.0.1`).
