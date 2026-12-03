# Knowledge base csf-0.3: the 22-subcategory MVP scope

| Field | Value |
| --- | --- |
| Story | AGRC-172: author the 22-subcategory assessment flow and the many-to-many mappings |
| Subtasks | AGRC-174 questionnaire structure and coverage · AGRC-175 many-to-many mappings · AGRC-176 validation and versioning |
| Files | Questions and mappings: `backend/app/agent/data/kb_csf_0_3.yaml` · Scope: `backend/app/services/assessment_scope.py` · Versions and checks: `backend/app/services/knowledge_bases.py` · Combining answers: `backend/app/agent/aggregation.py` |
| Status | Provisional: every mapping stays `provisional` until Aligo confirms it (section 5) |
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

| Subcategory | Questions (strongest mapping first) |
| --- | --- |
| GV.PO-01 | ISM-01, ISM-03 |
| GV.PO-02 | ISM-02, ISM-03 |
| ID.AM-01 | AST-01, AST-03 |
| ID.AM-02 | AST-02, AST-03 |
| ID.AM-05 | AST-04, DAT-02, BCM-03 |
| ID.AM-07 | DAT-01, DAT-02 |
| PR.AA-01 | IAM-03, HRM-01, ACC-01 |
| PR.AA-02 | ACC-02, ACC-01 |
| PR.AA-03 | IAM-01, RAC-01, PWD-01 |
| PR.AA-05 | IAM-02, ADS-01, IAM-03, HRM-01 |
| PR.DS-01 | END-01, CLD-01 |
| PR.DS-02 | EML-01, WEB-01 |
| PR.DS-11 | BCM-01, BCM-02 |
| DE.CM-01 | NET-01, LOG-02 |
| DE.CM-03 | LOG-01, LOG-02 |
| DE.CM-09 | END-02, EML-02, LOG-01, LOG-02 |
| RS.MA-02 | INC-01, INC-02 |
| RS.MA-03 | INC-02 |
| RS.MA-04 | INC-03 |
| RS.MA-05 | INC-04 |
| RC.RP-02 | BCM-03 |
| RC.RP-05 | BCM-04, BCM-02 |

### Combining the answers of one subcategory

When a later question in the same interview maps to a subcategory that an earlier question already
assessed, the agent proposes one status from all of those answers instead of letting the last answer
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

## 4. Validation and versioning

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

## 5. Provisional and confirmed mappings

Every csf-0.3 mapping is `provisional`, and the file is marked `is_provisional: true`. The
new-assessment form marks a provisional knowledge base as "provisional" in its Knowledge base list,
and the API returns `is_provisional` with each version.

When Aligo confirms a mapping, change it to:

```yaml
confirmation: client_confirmed
confirmed_on: 2026-12-15  # the day Aligo confirmed it
```

The file can be marked `is_provisional: false` only when every mapping is confirmed; loading refuses
it otherwise.

## 6. Using csf-0.3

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

## 7. Open items with Aligo

| Item | What is needed |
| --- | --- |
| Q1, scope | Approve the 22 subcategories and name a reviewer for the module-to-CSF mappings |
| Q2, Recover | Confirm RC.RP-02 and RC.RP-05, or defer Recover explicitly so the report does not imply coverage |
| Q3, rules | Confirm the provisional priority, risks and remediation of the 19 new subcategories (AGRC-202), the severity of the risks the guide does not rate, and a risk for an outage (RC.RP-02) |
| Combining answers | Confirm the rules in section 3, or give the rule Aligo's analysts use |
| Consistency rules | Confirm the seven rules in section 7a, and add the pairs Aligo's analysts check |

## 8. Known limitations

- **Rules and templates for the 19 new subcategories** are provisional (AGRC-202, rules and
  templates 0.2): the PO approved them, and Aligo has not confirmed them yet. Some of their risks
  have no severity from Aligo and are shown as pending, and RC.RP-02 has no risk.
- **Passage-matching terms for the 19 new subcategories.** Not written yet
  (`CONTROLS_AWAITING_TERMS`): documents get no proposed passages or answer proposals for them, and
  the passage-match response lists them in `controls_without_terms`.
- **Microsoft 365 checks** cover PR.AA-01, PR.AA-03 and PR.AA-05 only.
- **Questions from YAML only.** There is no loader for the knowledge-base tables, so a csf-0.3
  interview uses the YAML questions, which is allowed only in `synthetic` data mode. Block interviews
  need stored questions, so all 35 questions are asked in one session, which can be paused and
  resumed.
- **Combining answers works within one interview session.** A later session that answers another
  question about an already assessed subcategory does not combine with the earlier session's answers:
  its result becomes a new draft version, or only a trace once an expert has reviewed the subcategory.
- **Answers are not weighted.** A side mapping counts the same as a direct one when answers are
  combined.
- **Evaluation cases.** The labelled answers used to benchmark the model (`evals/interpret_cases.yaml`)
  are all for the demo questions; the new questions have none yet.
- **Coverage and traceability report.** The matrix in section 3 is written by hand; AGRC-181 adds the
  automated coverage and traceability checks.
