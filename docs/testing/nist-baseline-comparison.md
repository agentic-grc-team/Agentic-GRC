# The agent against NIST's single-shot prompt

| Field | Value |
| --- | --- |
| Story | AGRC-177: compare the agent with NIST's single-shot prompt on the same corpus |
| Subtasks | AGRC-178 evaluation corpus and reference outcomes · AGRC-179 run the comparison · AGRC-180 analyse and document the results |
| Files | Cases: `backend/evals/nist_baseline_cases.yaml` · Runs and measures: `backend/app/services/nist_comparison.py` · Script: `backend/scripts/compare_nist_baseline.py` · Tests: `backend/tests/test_nist_comparison.py` |
| Status | Cases, code and tests ready; results in section 6 once the comparison has run against a real model |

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

**Different by setting:** the benchmark uses a 120-second timeout and a 600-token output limit for
both approaches. The interview's own 8-second timeout keeps a turn under the 10-second requirement on
the deployed server; on a slower machine it would only measure fallbacks.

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

Not run yet. Run from `backend/`, with Ollama running and the model pulled:

```bash
python scripts/compare_nist_baseline.py
```

Paste the printed summary here with the model, the machine, the date and the link to the results
file, then write the analysis (AGRC-180): where the agent and the single prompt disagree with the
reference and why, what the follow-up and the evidence request changed, and the cost in time.

## 7. Limitations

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
