# Spanish answer interpretation: evaluation results

| Field | Value |
| --- | --- |
| Tickets | AGRC-233 (interview answers), AGRC-234 (documents), AGRC-235 (document the results) |
| Model | `llama3.1:8b` (Ollama), `num_predict` 320, timeout 60 s |
| Prompt kept | `interpret_answer` 0.3.2, unchanged |
| Machine | M4 Mac (`mac-local`), 1 December 2026 |
| Test sets | [`interpret_cases_es.yaml`](../../backend/evals/interpret_cases_es.yaml) (35 cases), [`interpret_cases.yaml`](../../backend/evals/interpret_cases.yaml) (26 cases, English regression) |

## 1. What was evaluated

The interview is in English (questions, agent lines, knowledge base and UI), but participants at Spanish-speaking clients may answer in Spanish. This evaluation checks whether the interpreter reads those answers the same way it reads English ones.

The Spanish set has two parts:

- **26 mirror cases**: every English case, rewritten the way a Colombian participant would say it (not translated word for word), with the same id plus an `es-` prefix and the same expected labels, so both languages can be compared case by case. They cover compliant, partial, non-compliant, unsure, not-applicable, clarification, off-topic and evidence-request scenarios.
- **9 Spanish-only cases** (`es-only-`): "doble factor" for MFA, "clave" for password, "pues sí" (a plain yes), "ni idea, toca preguntarle a sistemas", a double negative ("nunca lo revisa nadie"), "se supone que sí", "depende", a clarification without a question mark, and "ahorita".

Run it from `backend/`:

```bash
python scripts/benchmark_models.py llama3.1:8b --cases evals/interpret_cases_es.yaml --machine "<name>"
```

The model is deterministic for these cases: repeated runs give the same labels, so one run per prompt is enough for accuracy (use `--repeat 3` only for latency).

## 2. Results with the current prompt (0.3.2)

Accuracy per field (share of cases where the field matches the label):

| Set | intent | category | specificity | mentions_evidence | **action** |
| --- | --- | --- | --- | --- | --- |
| Spanish (35) | 91% | 86% | 95% | 86% | **100%** |
| English (26) | 96% | 86% | 94% | 83% | **100%** |

`action` is the next step the rules take (close, follow up, ask for evidence, clarify). It is 100% in both languages: every Spanish answer leads to the same next step as its English mirror, and no control gets a different status.

Latency in Spanish (M4 Mac, 3 repeats): 6.0 / 10.6 s per call (p50 / p95), 8.4 / 11.4 s per turn, 24% of turns over 10 s. This is in line with English on the same machine (10.1 / 13.1 s per turn, 19 November 2026); answering in Spanish does not make turns slower.

### Failures

Four field errors happen in both languages and are not language related (`mfa-na-vague`, `mfa-followup-resolves-to-detailed`, `review-only-when-asked`, `offboarding-vague`). None of them changes the action.

Three are Spanish only:

| Case | Participant says | Expected | Got | Effect |
| --- | --- | --- | --- | --- |
| `es-mfa-unsure` | "La verdad no sé, eso lo maneja nuestro proveedor de TI." | intent `answer`, `unsure` | intent `off_topic` | The agent says "let's go back to the question" instead of asking who would know |
| `es-only-mfa-ni-idea` | "Ni idea, toca preguntarle a sistemas." | intent `answer`, `unsure` | intent `off_topic` | Same as above |
| `es-mfa-partial-vague` | "Más o menos, en algunos sistemas." | `partial` | `unsure` | The agent asks who would know instead of which part is missing |

In all three the action is still a follow-up, as expected, and the next answer is interpreted again, so the control's status is not affected. What changes is the wording of the follow-up: the benchmark does not score which follow-up is chosen (`missing`), so these errors do not show in the `action` column.

## 3. Prompt changes tried and rejected

Four wordings of `interpret_answer` were tried (each run as 0.3.3, then reverted). A change was accepted only if it improved Spanish without making English worse and without changing any expected status.

| Variant | Change to 0.3.2 | Spanish (intent / category / action) | English (intent / category / action) | Why rejected |
| --- | --- | --- | --- | --- |
| 0.3.2 | (current) | 91 / 86 / 100 | 96 / 86 / 100 | |
| A | "The participant may write in Spanish, English or a mix…" plus, in `intent`, "saying they do not know, that someone else handles it, or that it does not apply to them is an 'answer', never 'off_topic'" | 97 / 83 / 97 | 96 / 86 / 96 | Breaks the action of `es-only-offboarding-depende` and English `mfa-followup-reveals-gap` (a detailed partial read as vague, so the agent asks again instead of closing) |
| B | In `unsure`: "including 'someone else handles it' (intent 'answer')", plus "The participant may answer in Spanish: apply the same definitions to what they mean." | 97 / 90 / 100 | 96 / **82** / 100 | Fixes the three Spanish failures, but `review-evidence-refused` goes from `yes` to `partial` in both languages: "we keep no written record" would downgrade an implemented control |
| C | B plus "A reply to a request for evidence (they cannot share it, will send it later, keep no record) does not change the category they already gave." | 97 / 86 / 97 | 96 / 82 / 100 | Worse than B: `es-review-yes-detailed` is read as `partial` and closes; `mentions_evidence` drops to 71% / 67% |
| D | Only the Spanish sentence from B | 91 / 90 / 100 | 96 / 86 / 100 | Does not fix "no sé" / "ni idea", and `es-review-evidence-refused` goes from `yes` to `partial` |

Conclusions:

- The clause that fixes "no sé" (B) is the same one that makes the model downgrade a "yes" when the participant then says there is no written record. With an 8B model, adding a definition moves other answers too.
- Telling the model the participant may answer in Spanish (D) does not help on its own: the model already understands Spanish, and the extra sentence still changed one status.
- Keeping 0.3.2 means three follow-ups are worded less well in Spanish. Any of the variants would mean a control's status can change. The first is the smaller risk, because a consultant reviews every result anyway and the status is still decided by the participant's later answers.

## 4. Known language limitations

- **"I don't know" in Spanish can be read as off-topic.** The agent then repeats the question instead of asking who would know. The participant can answer again; after the follow-up limit the question closes for human review.
- **The agent replies in English.** Questions, follow-ups and explanations stay in English even when the participant writes in Spanish (`_ROLE` asks for plain English). A Spanish interview needs translated questions in the knowledge base and a language setting for the prompts.
- **Summaries are in English.** `summary` paraphrases the participant in English, so the consultant reads an English summary of a Spanish answer; `key_quote` stays literal, in Spanish.
- **Labels cover Colombian Spanish.** Idioms from other regions ("vale", "ahora mismo" for "soon", "ordenador") are not in the set.
- **Documents:** a passage that describes a control without any of its terms is not matched (section 5), and proposal texts are an English template around the Spanish quote ("Our política.pdf states: "…"").
- **Not scored:** the follow-up type (`missing`).

## 5. Spanish documents (AGRC-234)

Documents reach the interview in two steps: the passage matcher (HU-12) finds the passages about each control, and HU-13 turns a match with confidence 0.65 or more into a proposal the representative confirms, corrects or rejects. Neither step uses the language model, so this part is measured with a labelled set and tests, not the benchmark.

**Matcher.** [`backend/evals/passage_cases_es.yaml`](../../backend/evals/passage_cases_es.yaml) had 35 Spanish policy passages when `lexical-0.2` was measured: 18 about PR.AA-01, PR.AA-03 or PR.AA-05, and 17 that must match nothing, including traps such as "permisos de vacaciones", "retiro de cesantías", "retiro de personal" for severance, "recertificación de competencias" and equipment "dado de baja".

| Matcher | Relevant passages found | Wrong matches |
| --- | --- | --- |
| `lexical-0.1` | 9 / 18 | 2 / 17 |
| `lexical-0.2` (#112) | 17 / 18 | 0 / 17 |
| `lexical-0.3`, csf-0.3 terms | 54 / 55 | 0 / 41 |
| `lexical-0.4`, Spanish contractions and SOC | 59 / 60 | 0 / 46 |

`lexical-0.2` allows a plural on every word of a term (Spanish pluralises the whole phrase: "deshabilitar las cuentas") and adds the missing Spanish phrasings. Details and the ambiguous words are in [`design/hu12-passage-matching.md`](../design/hu12-passage-matching.md). The one miss describes MFA without naming it ("un código que llega a su celular").

`lexical-0.3` adds terms for the 19 subcategories csf-0.3 adds. The set grows to 80 passages: 37 about the new controls, and 9 more that must match nothing ("escalada de privilegios", "el respaldo de la gerencia", a URL with "https", a phishing drill, an uptime monitoring service). One former trap, "Las copias de seguridad se revisan cada mes", is now a PR.DS-11 passage. Each passage is matched against all 22 controls of csf-0.3 and must match exactly its expected controls, so a term that also catches another control is noticed. The demo results are unchanged: 17 of 18 found, none of the old traps matched.

The review of #121 added 16 more passages that must match nothing, all about the same practice outside IT and security: an approved vacation policy, a travel-expenses review, a fixed-asset and an air-conditioning inventory, escalation to the sales manager, a person who is someone's "backup", an occupational accident report, patient triage, debt collection ("recuperación de cartera"), Google Analytics, the health-and-safety policy and its committee, customer-service incidents and an office back to normal operation after a refurbishment. Before the fix, all 16 matched; with the context words of `lexical-0.3` (see `docs/design/hu12-passage-matching.md`) none does. Three older traps now also name the security context ("vulnerabilidades de ciberseguridad", a database project) so they still test the terms themselves. The 96-passage set gives 54 of 55 found and 0 of 41 wrong matches. A second check of #121 added one more ("un backup que aprueba las solicitudes … en el sistema de recursos humanos"): the 97-passage set gives 54 of 55 found and 0 of 42 wrong matches.

`lexical-0.4` adds 5 passages that must match (incidents escalated "al CISO", "al oficial de seguridad", "al gerente de TI"; firewall logs in the plural, one of them from a SOC) and 4 that must match nothing (a supplier's SOC 2 report, a price that "se escala al índice", two customer complaints escalated to a supervisor). Before the change, the 5 new security passages were missed. The 106-passage set gives 59 of 60 found and 0 of 46 wrong matches; the one miss is still the MFA passage that never names MFA.

**Proposals and interview** (`backend/tests/test_spanish_documents.py`, PostgreSQL):

- A Spanish policy gives a proposal per relevant control, with the literal excerpt (accents kept), page, section and `document_span` reference, marked `not_verified` and `intent`.
- Unrelated text and a single weak mention ("El banco ofrece doble factor", 0.55) give no proposal.
- The representative can confirm, correct in Spanish and reject a proposal; no decision sets a control status.
- In the interview, an accepted Spanish answer is shown as written before its question and never reaches a model prompt, so it cannot change how the participant's reply is read.

Document extraction of Spanish files (accents in TXT, PDF, DOCX, CSV and XLSX, DOCX tables) is covered by #109 (AGRC-208).

## 6. Where the runs are

Result files are written to `backend/evals/results/` and are not committed (`.gitignore`). The runs behind this document, on `mac-local`:

| Variant | Spanish | English |
| --- | --- | --- |
| 0.3.2 | `20261201-115156` | `20261119-193012` (M4 Mac) |
| A | `20261201-115803` | `20261201-120209` |
| B | `20261201-120756` | `20261201-121205` |
| C | `20261201-123256` | `20261201-175415` |
| D | `20261201-190141` | `20261201-190556` |

The latency of the C runs (16–20 s per turn) is higher because the machine was busy; compare accuracy, not latency, across variants.
