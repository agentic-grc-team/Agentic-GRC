# The agent against NIST's single-shot prompt

| Field | Value |
| --- | --- |
| Story | AGRC-177: compare the agent with NIST's single-shot prompt on the same corpus |
| Subtasks | AGRC-178 evaluation corpus and reference outcomes · AGRC-179 run the comparison · AGRC-180 analyse and document the results |
| Files | Cases: `backend/evals/nist_baseline_cases.yaml` · Runs and measures: `backend/app/services/nist_comparison.py` · Script: `backend/scripts/compare_nist_baseline.py` · Tests: `backend/tests/test_nist_comparison.py` |
| Status | Run on 8 December 2026 with llama3.1:8b: results in section 6, analysis in section 7 |

## 1. The question

Aligo's handover (`04_policy_documents/README.md`) names NIST's own Use Case 2 prompt from SP 1353
ipd, *CSF Current State Profile Development Based on Organizational Artifacts*, as the baseline to
beat: one well-written prompt over the organization's documents, with strict evidence rules. Our
project is an agent: it asks one question at a time, asks again when an answer is vague, asks for
evidence before it accepts a "yes", and decides the status with fixed rules. The comparison
measures what that buys over the single prompt, on the same evidence and with the same model, and
reports it either way.

## 2. Evaluation cases (AGRC-178)

`backend/evals/nist_baseline_cases.yaml` has 17 cases. Each one is a csf-0.3 subcategory, the
csf-0.3 question that maps to it directly, the sources both approaches receive and the reference
status:

- **Halverston cases (10).** Verbatim excerpts from NIST SP 1353 ipd's fictional Halverston
  Community Bank: the interview notes (what personnel said, with NIST's `[E]` evidenced, `[U]`
  uncorroborated and `[C]` contradicted marks), plus the requirement that applies from the
  Information Security Policy Handbook or the Core Banking Security Requirements. The documents are
  not in the repository, so no test re-checks the excerpts; each one was checked word for word
  against the documents when the file was built.
- **Synthetic cases (7).** Written by the team for the outcome classes the corpus does not cover:
  non-compliant, ambiguous (a vague first answer, the detail only when asked again) and insufficient
  evidence.

Every outcome class Jira asks for is covered: 4 compliant, 6 partially compliant, 3 non-compliant,
2 ambiguous and 2 insufficient evidence.

**Reference status.** Where the NIST assessor's own reading in the interview notes states the
outcome of the subcategory ("PR.AA-01 and -02 are achieved", "PR.AA-05 is partially achieved"), that
reading is the reference (`nist_assessor`, 9 cases). The assessor's observations are never given to
either approach. Three synthetic cases take the reference from Aligo's evidence rubric
(`aligo_rubric`): a conditional access policy in report-only mode does not enforce MFA, "we know what
to do" is a documented absence, and a second-hand "IT says it is configured" is not evidence. The
other five are the team's reading (`team`) and stay provisional until the Product Owner confirms
them.

| Case | Subcategory | Question | Class | Reference | Basis |
| --- | --- | --- | --- | --- | --- |
| `hcb-hardware-inventory` | ID.AM-01 | AST-01 | compliant | implemented | nist assessor |
| `hcb-software-inventory` | ID.AM-02 | AST-02 | partially compliant | partially_implemented | nist assessor |
| `hcb-leaver-revocation` | PR.AA-01 | IAM-03 | compliant | implemented | nist assessor |
| `hcb-account-provisioning` | PR.AA-02 | ACC-01 | compliant | implemented | nist assessor |
| `hcb-entitlement-recertification` | PR.AA-05 | IAM-02 | partially compliant | partially_implemented | nist assessor |
| `hcb-restore-testing` | PR.DS-11 | BCM-02 | partially compliant | partially_implemented | nist assessor |
| `hcb-alert-triage` | RS.MA-02 | INC-01 | partially compliant | partially_implemented | nist assessor |
| `hcb-incident-categorization` | RS.MA-03 | INC-02 | partially compliant | partially_implemented | nist assessor |
| `hcb-branch-failover` | RC.RP-02 | BCM-03 | compliant | implemented | nist assessor |
| `hcb-policy-update` | GV.PO-02 | ISM-02 | partially compliant | partially_implemented | team |
| `syn-admin-mfa-report-only` | PR.AA-03 | IAM-01 | non compliant | not_implemented | aligo rubric |
| `syn-ir-plan-we-know-what-to-do` | RS.MA-05 | INC-04 | non compliant | not_implemented | aligo rubric |
| `syn-no-password-standard` | PR.AA-03 | PWD-01 | non compliant | not_implemented | team |
| `syn-https-secondhand` | PR.DS-02 | WEB-01 | insufficient evidence | not_assessed | aligo rubric |
| `syn-data-inventory-unknown` | ID.AM-07 | DAT-01 | insufficient evidence | not_assessed | team |
| `syn-backups-vague-then-detail` | PR.DS-11 | BCM-01 | ambiguous | partially_implemented | team |
| `syn-policy-vague-then-detail` | GV.PO-01 | ISM-01 | ambiguous | implemented | team |

The cases are versioned (`version: nist-baseline-0.1` in the file, recorded with every run). Only
NIST's fictional, public-domain material and the team's synthetic answers are used, so no client data
reaches the model.

## 3. How each approach runs

**Agent.** The interview graph of the backend (`app/agent/graph.py`), with the csf-0.3 knowledge base
and the case's question. The case's sources are the participant's first answer, each labelled with
its citation ID. A source marked `turn: 2` is the answer to the agent's first follow-up; after that
the participant says "I have nothing more to add." The status is the result of the question, as the
agent proposes it for the subcategory, before any expert review.

**Single-shot.** NIST's Use Case 2 prompt for one row of the Current Profile, with the case's
sources as its source register, all at once. The column H prefix gives the status: Strength →
implemented, Partial → partially implemented, Gap → not implemented, Undetermined → not assessed.

27 lines of NIST's prompt are kept word for word, among them the four evidence rules, the column G
and H definitions and the four prefixes; a test compares them with the original
(`tests/data/nist_sp1353_uc2_rules.txt`). The changes:

| NIST's prompt | Here | Why |
| --- | --- | --- |
| All 106 subcategories, one table | One row, the case's subcategory | Each case is scored on its own; the three documents together are about 76,000 words |
| Whole documents attached | The case's excerpts as the source register | Both approaches get exactly the same text |
| CRI Profile as the sector overlay | Not attached; the CSF 2.0 wording only | The CRI Profile is not in the handover |
| Source register, assumptions and verification sections in Markdown or the template | The row as JSON (subcategory, G, H prefix, H, citations) | The status and the citations have to be read by code |

## 4. Conditions

**The same for both:** the model, the client (`OllamaLLM`), temperature 0, the timeout and the output
limit of each call, and the text of the sources. Both are recorded with every run, together with the
prompt versions and the case file version.

**Different by design, and part of what is measured:**

- The agent gets the second part of an ambiguous case only if it asks again; the single prompt sees
  everything at once.
- The agent asks for evidence before it closes a "yes" as implemented, and the participant has
  nothing to add; the single prompt never asks.
- The agent answers its csf-0.3 question, which can be narrower than the subcategory; the single
  prompt rates the subcategory.
- NIST's Strength needs both a policy and corroborated practice. Each Halverston case that expects
  "implemented" therefore includes the requirement that applies, so the single prompt can reach
  Strength; in the synthetic one (`syn-policy-vague-then-detail`) the approved policy is what the
  participant describes.
- The interview notes are written in the third person ("he maintains…"). The agent reads them as the
  participant's answer.

**Different by setting:** the benchmark uses a 120-second timeout by default (600 s in the run in
section 6) and a 600-token output limit, the same for both approaches. The interview's own 8-second
timeout keeps a turn under the 10-second requirement on the deployed server; on a slower machine it
would only measure fallbacks.

## 5. Measures

| Measure | Definition |
| --- | --- |
| Accuracy | Runs whose status equals the reference; a run without usable output counts as wrong. Also per outcome class, with the confusion between statuses |
| Consistency | Cases whose status is the same in every run (3 runs by default; temperature 0 does not guarantee identical output) |
| Traceability | Single prompt: it cites at least one source ID and every source ID it cites is one it was given; a citation that is not a source ID, such as NIST's evidence mark "E - asset workbook" copied from the notes, is recorded but not counted. Agent: the result rests on the participant's answers, at least one quote the model took as the basis of its reading is literally in the sources, and no quote is invented |
| Time | Wall time per case, median and 95th percentile, and the number of model calls |

Every run is kept in `backend/evals/results/<time>-nist-baseline-<model>.json` (not committed): the
status, the agent's rule, follow-ups and quotes, the single prompt's G and H, and any failure.

## 6. Results

Run on 8 December 2026 with `llama3.1:8b` through Ollama on a Windows 11 laptop (the model on the
same machine), temperature 0, a 600-second timeout and a 600-token output limit for both approaches,
3 runs per case, case file `nist-baseline-0.1`, prompts `interpret_answer` 0.3.2,
`generate_follow_up` 0.3.0, `clarify_question` 0.4.0 and `nist_sp1353_uc2_row` 0.1.0. 102 runs took
about an hour: 2,581 s for the agent and 1,044 s for the single prompt. Every run is in
[`results/2026-12-08-nist-baseline-llama3.1_8b.json`](results/2026-12-08-nist-baseline-llama3.1_8b.json);
a test recomputes the table below from it.

| Measure | agent | single_shot |
| --- | --- | --- |
| Accuracy against the reference | 33/51 (65%) | 24/51 (47%) |
| Runs without usable output | 0 | 0 |
| Consistent over repeated runs | 17/17 (100%) | 17/17 (100%) |
| Traceable to the given sources | 51/51 (100%) | 51/51 (100%) |
| Time per case, p50 / p95 (s) | 28.8 / 129.9 | 19.6 / 31.9 |
| Model calls per run | 3.2 | 1.0 |
| Accuracy, ambiguous | 3/6 (50%) | 6/6 (100%) |
| Accuracy, compliant | 0/12 (0%) | 12/12 (100%) |
| Accuracy, insufficient evidence | 6/6 (100%) | 0/6 (0%) |
| Accuracy, non compliant | 6/9 (67%) | 6/9 (67%) |
| Accuracy, partially compliant | 18/18 (100%) | 0/18 (0%) |

| Case | Reference | agent | single_shot |
| --- | --- | --- | --- |
| hcb-hardware-inventory | implemented | partially_implemented, partially_implemented, partially_implemented | implemented, implemented, implemented |
| hcb-software-inventory | partially_implemented | partially_implemented, partially_implemented, partially_implemented | not_implemented, not_implemented, not_implemented |
| hcb-leaver-revocation | implemented | partially_implemented, partially_implemented, partially_implemented | implemented, implemented, implemented |
| hcb-account-provisioning | implemented | partially_implemented, partially_implemented, partially_implemented | implemented, implemented, implemented |
| hcb-entitlement-recertification | partially_implemented | partially_implemented, partially_implemented, partially_implemented | implemented, implemented, implemented |
| hcb-restore-testing | partially_implemented | partially_implemented, partially_implemented, partially_implemented | implemented, implemented, implemented |
| hcb-alert-triage | partially_implemented | partially_implemented, partially_implemented, partially_implemented | implemented, implemented, implemented |
| hcb-incident-categorization | partially_implemented | partially_implemented, partially_implemented, partially_implemented | not_implemented, not_implemented, not_implemented |
| hcb-branch-failover | implemented | partially_implemented, partially_implemented, partially_implemented | implemented, implemented, implemented |
| hcb-policy-update | partially_implemented | partially_implemented, partially_implemented, partially_implemented | implemented, implemented, implemented |
| syn-admin-mfa-report-only | not_implemented | partially_implemented, partially_implemented, partially_implemented | partially_implemented, partially_implemented, partially_implemented |
| syn-https-secondhand | not_assessed | not_assessed, not_assessed, not_assessed | not_implemented, not_implemented, not_implemented |
| syn-data-inventory-unknown | not_assessed | not_assessed, not_assessed, not_assessed | not_implemented, not_implemented, not_implemented |
| syn-backups-vague-then-detail | partially_implemented | not_implemented, not_implemented, not_implemented | partially_implemented, partially_implemented, partially_implemented |

To run it again, from `backend/`, with Ollama running and the model pulled:

```bash
python scripts/compare_nist_baseline.py --timeout 600
```

## 7. Analysis (AGRC-180)

The agent matched the reference in 33 of 51 runs (65%), the single prompt in 24 (47%). The overall
figure hides that the two miss in opposite directions, which the classes show.

**Partial implementation: the agent 18 of 18, the single prompt 0 of 18.** On the six Halverston
cases the assessor rates as partially achieved, the single prompt never chose Partial: it chose
Strength four times (entitlement recertification, restore testing, alert triage, policy update) and
Gap twice (software inventory, incident categorization). Aligo reports the same habit in human
assessors, who used Partial 5 times in 389 answers (`question_set_overview.md`). The agent read all
six as partial: four because the answer names a missing part (rule `partial_detailed`), and two
(alert triage, incident categorization) after asking three times what was missing, with nothing
more said, closed as partial and flagged for human review (rule `partial_limit`).

**Compliant: the agent 0 of 12, the single prompt 12 of 12.** The agent rated all four outcomes the
assessor calls achieved as partially implemented (rule `partial_detailed`): each record names a
weakness next to a working practice, such as eleven endpoints the quarterly reconciliation found
missing from the workbook, or one leaver revoked after four days instead of one. The assessor judged
that these do not stop the outcome being achieved; the agent's interpretation counts any described
weakness as a missing part.

**Insufficient evidence: the agent 6 of 6, the single prompt 0 of 6.** When the participant did not
know, the agent asked three times, closed the question as not assessed and flagged it for human
review (rule `unsure_limit`). The single prompt reported a Gap in both cases, although its own
instructions say "Use Undetermined rather than guessing" and Aligo's rubric says that insufficient
evidence is not non-compliance.

**Non-compliant: 6 of 9 each.** Both rated the MFA policy in report-only mode as partial. Aligo's
rubric treats a report-only policy as a finding, because it does not enforce MFA; in the case,
administrators still sign in with a password.

**Ambiguous: the agent 3 of 6, the single prompt 6 of 6.** The agent asked again in both cases and
got the detail. For the policy it then closed implemented, as expected. For the backups it read
"nothing is kept offline or off site" as no (rule `no`), although nightly automatic backups half
meet the question; the single prompt, which saw both answers at once, rated it partial.

**Direction of the misses.** The single prompt overstated the status in 15 runs (12 partial as
implemented, 3 not implemented as partial), understated it in 6 and reported a gap where the outcome
could not be determined in 6. The agent overstated in 3 runs (the MFA case) and understated in 15.
The agent's misses lean towards caution and the single prompt's towards compliance. The agent also
flagged 12 runs (4 cases) for human review; the single prompt has no such step.

**Consistency and traceability.** At temperature 0 both gave the same status in every run of every
case, and the same quotes or the same row in 16 of 17 cases. Every run of both cites the sources it
was given: no unknown source ID from the single prompt, no invented quote from the agent. In 15 runs
the single prompt also listed NIST's evidence marks ("E - asset workbook") as citations; they are
recorded and not counted (section 5).

**Cost.** The single prompt makes one call per case: 19.6 s at the median and 31.9 s at the 95th
percentile. The agent made 3.2 calls per run on average and asked again in 8 of the 17 cases: 28.8 s
at the median and 129.9 s at the 95th percentile, the long runs being those where it asked three
times. In total the agent took about 2.5 times as long.

**What agency buys, on these cases.** Asking again and closing with a rule let the agent tell
"partly in place" and "cannot be determined" apart from "in place" and "missing", the two
distinctions the single prompt collapsed. It paid for that with time and with strictness: it never
rated a Halverston outcome as fully achieved. The next change worth testing is the interpretation
prompt's reading of a minor exception next to a working practice, measured against these cases;
it is not part of this task.

## 8. Limitations

- **Small set.** 17 cases, one or two per subcategory, so one case changes accuracy by about six
  points. The results compare the two approaches on these cases; they are not an accuracy figure for
  the product.
- **Selected excerpts.** The team chose which part of the record each case quotes. Halverston cases
  were chosen where the assessor states an outcome, which leaves out the subcategories the notes do
  not rate.
- **Whose reference.** Nine references are NIST's assessor reading a fictional bank, three come from
  Aligo's rubric and five are the team's. The team's are provisional until the Product Owner confirms
  them, and none has been confirmed by Aligo.
- **A draft baseline.** SP 1353 is an initial public draft; Aligo asks that it be treated as a
  well-reasoned reference, not a settled standard.
- **One model.** The comparison says how the two approaches compare with that model; a larger model
  can change both.
- **Not the whole agent.** Document matching and answer proposals (HU-12, HU-13), Microsoft 365
  evidence and combining several questions of one subcategory are not part of these runs.
