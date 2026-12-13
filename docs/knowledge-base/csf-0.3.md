# Knowledge base csf-0.3: the 22-subcategory MVP scope

| Field | Value |
| --- | --- |
| Story | AGRC-172: author the 22-subcategory assessment flow and the many-to-many mappings |
| Subtasks | AGRC-174 questionnaire structure and coverage · AGRC-175 many-to-many mappings · AGRC-176 validation and versioning |
| Files | Questions and mappings: `backend/app/agent/data/kb_csf_0_3.yaml` · Scope: `backend/app/services/assessment_scope.py` · Versions and checks: `backend/app/services/knowledge_bases.py` · Combining answers: `backend/app/agent/aggregation.py` · Coverage and traceability: `backend/app/services/kb_coverage.py` |
| Status | Scope approved by Aligo (section 8). Provisional: every mapping stays `provisional` until the reviewer Aligo named confirms it (section 6) |
| Default version | `demo-0.2` stays the default for new assessments until the Product Owner decides; csf-0.3 is chosen when the assessment is created |

## 1. Scope

csf-0.3 assesses 22 NIST CSF 2.0 subcategories in 7 categories and all 6 functions. The categories
are the six focus areas named in the decisions form for Aligo (Q1), plus Incident Recovery Plan
Execution, which the team proposes for Recover (Q2). The three demo subcategories are part of the
scope, so the demo questions, rules and remediation templates keep working.

| Function | Category | Subcategories |
| --- | --- | --- |
| Govern | GV.PO Policy | GV.PO-01, GV.PO-02 |
| Identify | ID.AM Asset Management | ID.AM-01, ID.AM-02, ID.AM-05, ID.AM-07 |
| Protect | PR.AA Identity Management, Authentication, and Access Control | PR.AA-01, PR.AA-02, PR.AA-03, PR.AA-05 |
| Protect | PR.DS Data Security | PR.DS-01, PR.DS-02, PR.DS-11 |
| Detect | DE.CM Continuous Monitoring | DE.CM-01, DE.CM-03, DE.CM-09 |
| Respond | RS.MA Incident Management | RS.MA-02, RS.MA-03, RS.MA-04, RS.MA-05 |
| Recover | RC.RP Incident Recovery Plan Execution | RC.RP-02, RC.RP-05 |

The official wording of each subcategory comes from the NIST CSF 2.0 catalog
(`backend/app/data/nist_csf_2_0/core.csv`, AGRC-173). Neither the question file nor the scope repeats
it, so the catalog is the only source of the wording that assessments store and reports print.

## 2. How the questions are organized

The interview follows Aligo's methodology (handover, `02_assessment_process` and
`07_cynomi_data_model`): NIST CSF 2.0 is the reporting axis, not the interview axis.

- **Topical modules.** The 35 questions belong to 16 of Aligo's topical modules. The agent asks them
  module by module, in the order of Aligo's audience blocks, so the people who can answer a block
  answer its questions together.
- **Single-fact questions in business language.** Each question asks about one practice. It also
  carries what the agent needs to follow up: the `intent`, the `detail_needed` to close it, a plain-language
  `clarification` and `evidence_examples`. The questions are written for this project from the NIST
  CSF 2.0 subcategories and their Implementation Examples (26 February 2024); none is taken from
  Aligo's licensed question library.
- **Codes.** New questions are coded by module (`ACC`, `ADS`, `PWD`, …). The three demo questions keep
  their codes (`IAM-01` to `IAM-03`) and their wording, so the traces, remediation templates and
  evaluation cases that cite them stay valid.

| Block | Who answers (Aligo) | Modules (questions) |
| --- | --- | --- |
| A. Identity, access, workstation | IT / Infrastructure | Access (5), Active Directory (1), Passwords and Secrets (1), Remote Access (1), Endpoints and Mobile Devices (2), Email and Messages (2) |
| B. Infrastructure, servers, cloud | IT / Infrastructure, managed-service provider | Cloud Security (1), On-Premises Network (1), Website and Web Application (1) |
| C. Detection, response, data, privacy | IT / Security, privacy owner | Logging and Monitoring (2), Incident Response (4), Data Protection (2) |
| D. Governance, risk, compliance, continuity | IT leadership, Legal/Compliance, Operations | Information Security Management (3), Business Continuity (4) |
| E. People, culture, assets, physical | HR, Facilities, IT | Human Resources (1), Asset Management (4) |

Block F (development and AI) has no module in this scope.

## 3. Many-to-many mappings

Every question maps to one or more subcategories, and every subcategory is informed by one or more
questions. A mapping records the subcategory (`node_code`), a `justification` that says why the answer
informs it, a `confidence` and whether Aligo has confirmed it (`confirmation`, `confirmed_on`).

- 47 mappings: 11 questions map to more than one subcategory, and 18 subcategories are informed by
  more than one question.
- Every subcategory has at least one direct mapping (confidence 0.75 or more). A side mapping
  (0.6 to 0.7) records that an answer also says something about a related outcome.

The full matrix, both ways (subcategory to questions and question to subcategories), is generated
from the question file in [csf-0.3-coverage.md](csf-0.3-coverage.md), section 2, and a test keeps it
in step with the file (AGRC-181).

### Combining the answers of one subcategory

When a later question of the assessment maps to a subcategory that an earlier question already
assessed, in the same session or an earlier one (section 4), the agent proposes one status from all of those answers instead of letting the last answer
replace the earlier ones (`backend/app/agent/aggregation.py`). The rules are conservative and
provisional until Aligo confirms them:

1. Answers that agree give that status.
2. Only implemented, partially implemented and not implemented answers decide the status: implemented
   needs all of them to be implemented, not implemented needs all of them to be not implemented, and
   anything else is partially implemented.
3. A not applicable or not assessed answer does not change the status of the other answers, but it is
   named in the reason and the result goes to human review. An unanswered question is never counted
   as compliant or as non-compliant.
4. With no assessing answer: not applicable if every answer is not applicable, otherwise not assessed.
5. Answers that differ always go to human review. Answers that cannot both be true are recorded
   as contradictions by HU-07, from the consistency rules in section 7a.

The combined result is recorded with rule `rule:combined_answers` (version 0.1.0). Its trace lists
each question's status and reason (`combined_from`), cites the turns of every answer and the
accepted documents about that subcategory, and its confidence is the lowest of the answers. An
accepted document answer only counts for its own subcategory: it is not cited for, and does not
send to review, another subcategory of the same question. Each question still closes with its own result in the
agent's state, so nothing an answer said is lost.

Aligo's condition on the scope (section 8, Q1): a subcategory should not get a status from one
narrow question, and if only part of it was covered, the report should mark it as partially
assessed and say what was left out. The rules above still give the status; since AGRC-277 a result
of one of the four subcategories that rest on one question is marked "Partially assessed", with
what the question covers and what it leaves out (`backend/app/services/partial_coverage.py`,
section 9).

## 4. Question selection and completion (AGRC-228)

- **Order and scope.** A session asks the questions module by module, in the order above. A question
  is asked only if it maps to at least one in-scope subcategory, and its result covers only its
  in-scope subcategories.
- **No repeated questions.** A new session of the same assessment (another representative, or a
  restart) leaves out the questions an earlier session already closed with an answer, and starts with
  the first one still open. A question closed as not assessed (the participant did not know, or only
  replied off topic) is asked again, because another participant may know. When every question has an
  answer, opening a new session is refused with 409 ("Every interview question of this assessment has
  already been answered"). The questions left out are kept in the session's state
  (`skipped_question_codes`), so it can be paused and resumed like any other.
- **Earlier answers are combined, not replaced (AGRC-260).** A new session starts with the answers
  earlier sessions gave to the questions it leaves out, taken from their checkpoints: each question's
  own status and the turns and documents behind it. A question of the new session about a
  subcategory an earlier session already assessed combines with that answer (section 3), exactly as
  within one session, so a "no" after another participant's "yes" gives partially implemented and goes
  to human review instead of replacing it. Answers from earlier sessions count as given first. Their
  turns are cited by their saved ids (`interview_turn:<uuid>`), because turn numbers only mean
  something inside their own session; an answer whose turns were never saved is left out rather than
  cited wrongly.
- **Accepted documents, once.** An answer the representative accepted from a document (HU-13) is
  shown with one question of the session only: the one that maps to its subcategory most strongly
  (the earliest on a tie). The other questions about that subcategory do not repeat it; their result
  is combined with that answer and cites the document (section 3).
- **Completion.** A session ends after its last question. The assessment moves to awaiting review when
  every in-scope subcategory has a result (`assessment_status.py`), whichever session produced it.
- **Prompts.** Unchanged (`interpret_answer` 0.3.2, `generate_follow_up` 0.3.0, `clarify_question`
  0.4.0). Each prompt reads one question, its intent and the detail it needs, never its mappings, so a
  question that informs several subcategories is interpreted like any other. The labelled answers in
  [`backend/evals/interpret_cases_csf.yaml`](../../backend/evals/interpret_cases_csf.yaml) cover the
  csf-0.3 questions with more than one mapping (8 of the 11).

Results with `llama3.1:8b` (M4 Mac, 1 December 2026, 15 cases):

| intent | category | specificity | mentions_evidence | action |
| --- | --- | --- | --- | --- |
| 100% | 77% | 60% | 100% | 87% |

Two answers get a wrong status: "someone checks the alerts every morning, but nobody at night"
(LOG-02) and "staff sign the policy, but we never check it is followed" (ISM-03) are read as "no"
instead of "partial". Several csf-0.3 questions ask two things at once, so an answer that covers
only one of them is more common than with the demo questions. Two more are read as vague, so the
agent asks one follow-up it did not need.

A wording that adds "or only part of what the question asks is done ('X, but not Y')" to the
definition of partial fixed both status errors, left the English set unchanged case by case, but
changed one status in the Spanish set (`es-review-evidence-refused`, "yes" read as "partial" after
"we keep no written record"). It was rejected, by the same rule as in
[`testing/spanish-evaluation.md`](../testing/spanish-evaluation.md): a prompt change must not change
any expected status. Every result goes to an Aligo consultant, who sees the participant's words in the
trace.

## 5. Validation and versioning

A knowledge base is loaded by the version of the assessment, so an assessment started with
`demo-0.2` keeps its questions when csf-0.3 is added. Loading refuses a file that:

- declares another `kb_version` than the one it is registered for (`KB_FILES` in `knowledge_bases.py`);
- maps to a code that is not a NIST CSF 2.0 subcategory in the catalog (for example `PR.AA-07`, or
  the CSF 1.1 code `PR.IP-10`);
- has a malformed code, a mapping without a justification, the same subcategory twice in one
  question or duplicate question codes, or, when it declares its modules, a question in an
  undeclared module or a module without questions;
- marks a mapping `client_confirmed` without `confirmed_on`, or `provisional` with it;
- is marked `is_provisional: false` while a mapping is still provisional.

The tests check, among others, that each version's scope equals the subcategories its questions map
to, that the titles come from the catalog, that the modules and their order follow Aligo's blocks,
that every subcategory has a direct mapping, and that a csf-0.3 interview combines a later answer
with an earlier one (in `backend/tests/`: `test_knowledge_bases.py`, `test_assessment_scope.py`,
`agent/test_knowledge_base_schema.py`, `agent/test_combined_answers.py` and
`test_interviews_csf_e2e.py`).

**Versioning rule.** Results and traces record the `kb_version`. Once assessments use csf-0.3,
changing a question or the subcategory of a mapping needs a new version (`csf-0.4`), registered
next to the old one. Confirming a mapping only changes its `confirmation` and `confirmed_on`, so it
can be done in csf-0.3.

## 6. Provisional and confirmed mappings

Every csf-0.3 mapping is `provisional`, and the file is marked `is_provisional: true`. The
new-assessment form marks a provisional knowledge base as "provisional" in its Knowledge base list,
and the API returns `is_provisional` with each version.

When the reviewer Aligo named for the module-to-CSF mappings (section 8, Q1) confirms a mapping,
change it to:

```yaml
confirmation: client_confirmed
confirmed_on: 2026-12-15  # the day Aligo confirmed it
```

The file can be marked `is_provisional: false` only when every mapping is confirmed; loading refuses
it otherwise.

## 7. Using csf-0.3

- **New assessment.** In Assessments, choose "NIST CSF 2.0 MVP scope" under Knowledge base before
  creating the assessment, or send `"kb_version": "csf-0.3"` to
  `POST /api/v1/organizations/{organization_id}/assessments`.
  `GET /api/v1/reference-data/knowledge-bases` lists the versions, the default and their counts.
- **Default.** `DEFAULT_KB_VERSION` in `backend/app/schemas/assessments.py` is `demo-0.2`. Making
  csf-0.3 the default is a one-line change once the Product Owner decides.
- **Agent CLI.** With `AGRC_KB_PATH` set to `app/agent/data/kb_csf_0_3.yaml`,
  `python scripts/run_interview.py --only BCM-01` asks csf-0.3 questions in the terminal, without the
  backend. In the backend, `AGRC_KB_PATH` replaces only the version written in that file.

## 7a. Consistency rules (HU-07)

`consistency_rules` lists answers that need another answer to hold: if the participant says the
first question is implemented or partially implemented, but every required question answered in
the same interview is not implemented, the agent records a contradiction for review. The PO approved
seven rules on 3 December 2026, provisional until Aligo confirms them:

| Rule | If this is in place… | …this must be too |
| --- | --- | --- |
| `policy-acknowledged-needs-policy` | ISM-03 staff acknowledge the policy, compliance is checked | ISM-01 |
| `policy-reviewed-needs-policy` | ISM-02 the policy is reviewed on a schedule | ISM-01 |
| `inventory-reconciled-needs-inventory` | AST-03 inventories are checked against reality | AST-01 or AST-02 |
| `assets-ranked-needs-inventory` | AST-04 assets are ranked by criticality | AST-01 or AST-02 |
| `restore-tested-needs-backups` | BCM-02 restores are tested | BCM-01 |
| `mfa-for-everyone-covers-administrators` | RAC-01 MFA for all users outside the office | IAM-01 |
| `alerts-watched-need-alerting` | LOG-02 alerts are watched every day | LOG-01, NET-01 or END-02 |

## 8. Aligo's answers and open items

Aligo answered the review package (Q1 to Q8) in December 2026. What it decided for this knowledge
base, and what is still open:

| Item | Aligo's answer | Still open |
| --- | --- | --- |
| Q1, scope | The 22 subcategories are approved, none added, and the topical modules are confirmed. Aligo named a reviewer for the module-to-CSF mappings. Condition: a subcategory should not get a status from one narrow question; if only part of it was covered, the report marks it as partially assessed and says what was left out | Every mapping stays provisional until the reviewer confirms it (section 6). The condition is applied since AGRC-277 (section 9); what each marked subcategory leaves out is the team's reading until the reviewer confirms it |
| Q2, Recover | RC.RP-02 and RC.RP-05 are confirmed, with interview topics (recovery order, who starts recovery and on what criteria, checks before a restored system goes back into service, the last real recovery or exercise) and expected evidence | Two topics are asked only in part ([csf-0.3-coverage.md](csf-0.3-coverage.md), section 4) |
| Q3, rules | The classification rules are approved, and the labels of PR.AA-01, PR.AA-03 and PR.AA-05 (High priority, Unauthorized access as Extreme) are correct. Conditions: an MFA gap that affects only regular, non-privileged users is Medium priority; a consultant may change a priority within an assessment with a written reason kept in the trace, but never a severity; priorities, risks and recommendations stay provisional until a consultant confirms them in each assessment | The MFA condition is applied since rules 0.3 (AGRC-278, section 9). A consultant can change a gap's priority with a written reason, or confirm it, in each assessment since AGRC-276. Risks and recommendations have no confirmation of their own yet. Aligo gave no severity for the risks the guide does not rate and no risk for an outage (RC.RP-02) |
| Combining answers | No answer on the rules in section 3; the Q1 condition applies to them | The rules stay provisional. The Q1 condition marks the result instead of changing these rules (section 3) |
| Consistency rules | Not covered by Aligo's answers | Confirm the seven rules in section 7a, and add the pairs Aligo's analysts check |

## 9. Known limitations

- **Rules and templates for the 19 new subcategories** are still marked provisional (rules 0.3,
  templates 0.4). Aligo approved the classification rules with conditions (section 8, Q3). The MFA
  condition is applied (AGRC-278): a PR.AA-03 gap is Medium when the interview shows MFA for
  administrator accounts (IAM-01 implemented) and the gap is in the staff answer (RAC-01), with no
  password-standard gap (PWD-01); a version a consultant wrote, or an unclear answer, keeps High.
  Since templates 0.4 (AGRC-251), when administrators use MFA the PR.AA-03 recommendation targets
  the gap that is left: the password standard (PWD-01), or the password standard and staff MFA
  together. The priority stays High in both cases.
  Since AGRC-276 a consultant can change a gap's priority with a written reason, or confirm it, in
  each assessment; the severity stays the rule's. Risks and recommendations have no confirmation of
  their own yet. Some of the risks have no severity from Aligo and are shown as pending, and RC.RP-02
  has no risk.
- **One narrow question.** Four subcategories rest on one question each (RS.MA-03, RS.MA-04,
  RS.MA-05, RC.RP-02; [csf-0.3-coverage.md](csf-0.3-coverage.md), section 3). Since AGRC-277,
  following Aligo's condition on the scope (section 8, Q1), a result of these four that makes a
  claim (implemented, partially or not implemented) is marked "Partially assessed" in expert
  review, the report preview, the PDF, the JSON export and the Cynomi export, with what the
  question covers and what it leaves out. The status itself is still given. What each one leaves
  out is the team's reading of the NIST Implementation Examples and Aligo's Recover topics (Q2),
  provisional until the reviewer Aligo named confirms it. A new question for these subcategories
  needs a new version (`csf-0.4`, section 5).
- **Passage-matching terms are lexical.** The matcher (`MATCHER_VERSION` in
  `backend/app/services/passage_matching.py`) has English and Spanish terms for all 22
  subcategories, so documents get proposed passages and answer proposals for them. A passage that
  describes a practice without naming any of its terms is not found (see
  `docs/design/hu12-passage-matching.md`). On Aligo's three Spanish test documents (Q8, kept out of
  this repository) it proposes passages for 5 of the 13 expected subcategories, none for the draft
  incident procedure; the design document gives the result and its causes.
- **Microsoft 365 checks** cover PR.AA-01, PR.AA-03 and PR.AA-05 only.
- **Questions from YAML only.** There is no loader for the knowledge-base tables, so a csf-0.3
  interview uses the YAML questions, which is allowed only in `synthetic` data mode. Block interviews
  need stored questions, so all 35 questions are asked in one session, which can be paused and
  resumed.
- **Consistency rules are checked within one interview session.** Since AGRC-228 a new session
  skips the questions earlier sessions answered, and the rules ignore a question the session does
  not ask, so a rule whose questions were answered in different sessions is not checked. This
  follows the PO decision of 3 December 2026 (same session only). A required question an earlier
  session answered as in place still makes the rule hold (AGRC-260).
- **Answers are not weighted.** A side mapping counts the same as a direct one when answers are
  combined.
- **Evaluation cases.** `evals/interpret_cases_csf.yaml` covers 8 of the 11 multi-mapping questions with
  15 answers; the other csf-0.3 questions are only covered by the rules tests.
- **"X, but not Y" answers.** The model can read an answer that covers only one of the things a
  question asks as "no" instead of "partial" (section 4), so the proposed status is more severe than
  the answer. The consultant reviewing the result can correct it; a larger model or a question split in two would
  avoid it.
- **Coverage and traceability.** [csf-0.3-coverage.md](csf-0.3-coverage.md) has the generated matrix,
  the review of its findings (four subcategories rest on one question, six justifications cite no
  Implementation Example, seven questions ask two things), the deviations from Aligo's methodology
  and the limits of the checks (AGRC-181).
