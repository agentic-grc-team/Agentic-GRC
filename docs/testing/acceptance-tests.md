# Acceptance tests

Acceptance tests check a user story against its acceptance criteria, end to end through the HTTP API and PostgreSQL. Each test is named after its story and criterion (`test_hu04_ac1_...`), and its docstring holds the Given / When / Then text, so every result traces back to the story. Only the Supabase login is replaced by a fixed user.

Run them from `backend/` with a PostgreSQL test database configured (they are skipped without one):

```
python -m pytest tests/acceptance -v
```

CI runs them in the "Backend tests" job on every pull request.

## HU-02 / HU-03 — Organization isolation and role permissions

Stories: HU-02, as a security officer at the assessed organization, I want my answers, documents and findings to be inaccessible from any other organization. HU-03, as a platform administrator, I want each user to have a role with distinct permissions, so that the representative can answer the interview without being able to alter findings or see the agent's reasoning.

Jira: AGRC-138 · Test file: `backend/tests/acceptance/test_hu02_hu03_role_and_organization_access.py` · Existing cross-organization API tests (AGRC-67): `backend/tests/test_cross_organization_api.py`

The rules as implemented:

| Action | Consultant / administrator | Representative | Member of another organization, suspended member, no membership |
| --- | --- | --- | --- |
| Create an assessment | Yes | No (403) | No (404) |
| Open, read and answer the interview | Yes | Yes | No (404) |
| Upload evidence, list evidence and links | Yes | Yes | No (403) |
| Expert review queue, decision, review evidence | Yes | No (not in the queue, 403) | No (not in the queue, 404) |
| Reasoning traces (result trace, assessment traces, export) | Yes | No (403) | No (404) |
| Report (preview and PDF) and gap list | Yes | Yes | No (404) |

The representative reads the report and the gap list because they are written for the security officer of the assessed organization (HU-17, HU-18, HU-23).

In every test the consultant creates the assessment through the API, the representative opens the interview, answers, uploads the evidence the agent asks for through the interview and answers again, and the agent saves a draft result. The language model is replaced by a deterministic fake.

| AC | Given / When / Then | Test | Result |
| --- | --- | --- | --- |
| 1 | **Given** a consultant with an active membership in the organization, **when** a draft result of that organization waits for review, **then** the consultant sees it in the queue, opens its trace and evidence, and records a decision. | `test_access_ac1_consultant_reviews_in_own_organization` | Pass |
| 2 | **Given** a representative with an active membership in the organization, **when** they answer the interview and upload the evidence the agent asks for, **then** the answers and the evidence are saved for that organization, and the representative cannot see the review queue, record a decision, or inspect reasoning traces. | `test_access_ac2_representative_answers_and_provides_evidence_but_cannot_review` | Pass |
| 3 | **Given** two organizations, each with an assessment, interview, evidence and draft result, **when** a consultant or a representative of organization A uses organization B's identifiers, **then** every interview, evidence, finding, gap list and report request fails with no data, and nothing is written to organization B. | `test_access_ac3_no_role_reaches_another_organization[consultant]`, `[representative]` | Pass |
| 4 | **Given** an assessment whose draft the consultant has accepted, **when** the report and the gap list are requested, **then** the organization's consultant and representative get them, and a member of another organization, a suspended member and a user with no membership get no data. | `test_access_ac4_report_and_gap_list_only_for_members_of_the_organization` | Pass |

What each test checks:

1. The consultant finds the draft in the review queue, opens its trace (with the organization's id), its review evidence and the assessment traces, and accepts it.
2. The representative's two answers and the uploaded file are stored for the organization, the file is linked to the requested control, and the representative can read the interview and list the file. The draft is not in the representative's review queue; the decision, the result trace, the review evidence, the assessment traces and the trace export all return 403. The draft stays version 1 by the agent with no review.
3. For both roles of organization A: B's interview (read, status, open, answer) returns 404, through B's path and through A's path with B's assessment id. Listing B's evidence and links and uploading into B's interview return 403. B's draft is not in the queue; its decision, trace and review evidence return 404. B's gap list, report and PDF return 404 through both paths. Afterwards B has the same number of interview turns, one evidence file and no review.
4. The consultant and the representative get the report, the PDF and the gap list of their assessment. The consultant and the representative of another organization, a suspended consultant of the same organization and a user with no membership get 404 for all three.

Each test was also checked against a deliberately broken implementation (representatives allowed to read traces, report and gap list without the membership check, interview without the membership check, representatives allowed to review, evidence list without the membership check); the matching tests failed every time.

Not covered by these tests:

- Managing memberships (inviting members and choosing their role, `backend/app/api/v1/endpoints/organizations.py`) is not part of AGRC-138; that module stays at 51% coverage.
- Platform administrators are covered by the HU-04 and HU-25 tests, not here.

Recorded runs:

| Date | Where | Result |
| --- | --- | --- |
| 2026-11-19 | Local, PostgreSQL 16, all migrations | 5 passed |
| 2026-11-19 | CI (Backend tests job), PostgreSQL 16, all migrations (main after #72) | 5 passed |
| 2026-11-29 | Deployed Beta, three invited accounts (checks below) | Deployed subset checked: AC1 to AC4 pass. Full criteria covered by the automated tests (#72) |
| 2026-12-13 | Local, PostgreSQL 16, all migrations (main after #176) | 5 passed |

Checks on the deployed Beta (https://gita.udea.edu.co/agentic-grc/), 2026-11-29. These are a subset of the criteria above, checked by hand on the deployment; the full criteria, with every role and membership case, are covered by the automated tests (#72). Three new accounts were invited: a consultant and a representative of QA Test Org, and a consultant of another organization (Aligo Demo). Each one signed in in the browser, and the checks were API requests sent from that signed-in session, plus the navigation menu of each role. The consultant created the assessment "AGRC-138 deployed access check"; the representative answered its interview until the agent saved a draft result for PR.AA-03.

| AC | Check | Result |
| --- | --- | --- |
| 1 | As the consultant: the representative's draft is in the review queue, its trace and review evidence open (200), and Expert reviews is in the menu. The QA Test Org consultant accepts it in Expert reviews; it leaves the queue and the report shows PR.AA-03 as Implemented, "accepted_agent_result". (The report shows every consultant reviewer as "Aligo consultant", a fixed label in `services/reports/source.py`, not an organization.) | Pass |
| 2 | As the representative: open the interview and answer (201) until the agent saves a draft. When the agent asks for evidence on the access review question, upload a .txt file in the Interview screen and answer again: the file is stored for QA Test Org, linked to PR.AA-05, and the agent saves a draft for PR.AA-05. Creating an assessment returns 403; the decision, the result trace and the review evidence of that draft return 403; the draft is not in the representative's queue, and Expert reviews is not in the menu. | Pass |
| 3 | As the consultant of the other organization: QA Test Org is not in the organization list. Its organization, assessment list, assessment, interview, report, PDF, JSON export and gap list, creating an assessment there, and the draft's trace and decision all return 404. The review queue has only that user's own organization's items. Not checked on the Beta: the representative of another organization, a suspended member and a user with no membership. | Pass |
| 4 | As the consultant and as the representative of QA Test Org: the report and the gap list of the assessment return 200. The no-access cases for the report and gap list were checked with the other organization's consultant (AC3); a suspended member and a user with no membership were not checked on the Beta. | Pass |

## HU-04 — Create and scope a security assessment

Jira: AGRC-80 · Task: AGRC-65 · Implementation: AGRC-73, AGRC-62, AGRC-63 · Test file: `backend/tests/acceptance/test_hu04_create_and_scope_assessment.py`

| AC | Given / When / Then | Test | Result |
| --- | --- | --- | --- |
| 1 | **Given** a user has no active membership in the selected organization, **when** the user attempts to open or create an assessment for that organization, **then** access is denied and assessment data is not loaded. | `test_hu04_ac1_non_member_is_denied_and_gets_no_assessment_data` | Pass |
| 2 | **Given** an authorized organization member selects an organization, **when** the member creates an assessment, **then** the selected organization and assessment scope are shown clearly before the interview starts. | `test_hu04_ac2_scope_is_shown_before_the_interview_starts` | Pass |
| 3 | **Given** an assessment has been created with selected NIST CSF 2.0 functions or categories, **when** the member opens the assessment summary, **then** only the selected in-scope domains and controls are shown. | `test_hu04_ac3_summary_shows_only_in_scope_domains_and_controls` | Pass |
| 4 | **Given** an assessment is saved, **when** the member reopens it, **then** its assessment date and framework or knowledge-base version remain available. | `test_hu04_ac4_date_and_versions_remain_available_on_reopen` | Pass |

What each test checks:

1. A member of another organization and a suspended member get 404 with no assessment data when listing, opening, reading the scope of, or creating an assessment; no assessment is created.
2. A consultant creates an assessment; the consultant and a representative both see the organization and the scope (PR → PR.AA → PR.AA-01, PR.AA-03, PR.AA-05 with the official CSF 2.0 wording). A representative cannot create an assessment (403).
3. A control added as out of scope (DE.CM-01) is not shown; only the three in-scope controls and their function are listed. Note: the consultant does not select individual functions or categories. The scope comes from the knowledge-base version chosen in the new-assessment form (since AGRC-172: `demo-0.2` with PR.AA-01, PR.AA-03 and PR.AA-05, the default, or `csf-0.3` with the 22 subcategories), so this criterion is checked against the scope of `demo-0.2`.
4. Reopened by another member through a new client, the assessment, its scope and the assessment list all return the same start date, NIST-CSF 2.0 and KB version demo-0.2.

Each test was also checked against a deliberately broken implementation (scope without the in-scope filter, scope endpoint without the access check, no controls on creation, representatives allowed to create); the matching test failed every time.

Recorded runs:

| Date | Where | Result |
| --- | --- | --- |
| 2026-10-24 | Local, PostgreSQL 16, all migrations | 4 passed |
| 2026-11-01 | Local, PostgreSQL 16, all migrations | 4 passed |
| 2026-11-09 | CI (Backend tests job), PostgreSQL 16, all migrations (Sprint 5 main) | 4 passed |
| 2026-12-13 | Local, PostgreSQL 16, all migrations (main after #176) | 4 passed |

## HU-12 — Identify document passages relevant to controls

Story: as an Aligo consultant, I want the agent to identify which parts of an uploaded document relate to which controls, so that I can review the supporting passages without reading the entire document.

Jira: AGRC-122 · Task: AGRC-128 · Implementation: passage matching (#81, `backend/app/services/passage_matching.py`, `GET .../assessments/{id}/passage-matches`) · Test file: `backend/tests/acceptance/test_hu12_passage_matching.py` · Unit and API tests: `backend/tests/test_passage_matching.py`, `backend/tests/test_passage_matching_api.py`

In every test a consultant creates the assessment through the API, so its controls (PR.AA-01, PR.AA-03, PR.AA-05) come from the knowledge base, and the documents are uploaded through the evidence endpoint. The policy is a real two-page PDF: a cover page, then a "3. PRIVILEGED ACCESS" section that requires multi-factor authentication and a "4. FACILITIES" section about the cafeteria and the visitor log. A plain-text note about the cafeteria is uploaded next to it. Matches are computed when they are read; nothing is stored.

| AC | Given / When / Then | Test | Result |
| --- | --- | --- | --- |
| 1 | **Given** an uploaded PDF whose second page has a section on multi-factor authentication, **when** the consultant asks for the assessment's passage matches, **then** that passage is matched to PR.AA-03 with the file, the page and the section, and the location points at exactly that passage in the extracted text. | `test_hu12_ac1_relevant_passage_matched_to_control_with_file_and_page` | Pass |
| 2 | **Given** the same PDF with a facilities section, and an uploaded note about the cafeteria, **when** the consultant asks for the passage matches, **then** no passage of the facilities section and nothing from the note is proposed for any control, even though the facilities section uses the word "administrator". | `test_hu12_ac2_unrelated_passage_is_not_supporting_evidence` | Pass |
| 3 | **Given** organization A with the policy in one assessment and a copy shared by the whole organization, a second assessment of A, and an organization B, **when** a member of B, or the second assessment of A, asks for matches of A's documents, **then** B gets nothing, and A's second assessment does not reuse the first assessment's file; it only gets the shared copy. | `test_hu12_ac3_matches_stay_in_their_organization_and_assessment` | Pass |
| 4 | **Given** the uploaded documents, **when** the matches are requested again, for the whole assessment and for the policy file alone, **then** every request returns the same single match, with no duplicate passage, and nothing is written. | `test_hu12_ac4_reprocessing_creates_no_duplicates` | Pass |
| 5 | **Given** a proposed match of the policy to PR.AA-03, **when** it is read, and again after the consultant links the file to PR.AA-03, **then** the match is marked not verified both times, only `linked` changes, and the control still has no result. | `test_hu12_ac5_proposed_matches_remain_unverified` | Pass |

What each test checks:

1. The single match of the PDF is PR.AA-03 on `access-policy.pdf`, page 2, section "3. PRIVILEGED ACCESS", reference `document_span:<file id>#page=2`, with the MFA sentence as the excerpt and "multi factor authentication" among the matched terms. The character range of the locator, cut from the stored extracted text, is that sentence.
2. Two files are checked, and the only match is the MFA passage: nothing from the note, nothing from the "4. FACILITIES" section, and no excerpt with "cafeteria" or "visitor log". The facilities sentence has "administrator", a supporting term of PR.AA-03, but a supporting term alone never makes a match.
3. A member of B gets 404 for A's matches through A's path and through B's path with A's assessment id. B's own assessment checks no file, also when A's assessment file or A's shared file is asked for by id. A's second assessment gets no match for the first assessment's file, and gets the shared copy with its own file id. A's representative reads both matches of the first assessment.
4. Two reads of the whole assessment and one read for the policy file alone return the same list, with one match and no repeated (file, control, passage) entry. The organization still has no evidence link and no control result.
5. The match is `not_verified` and not linked. After the consultant links the file to PR.AA-03 (201), it is still `not_verified`, `linked` is true, every other field is the same, and PR.AA-03 still has no control result.

Each test was also checked against a deliberately broken implementation (files read without the organization filter, files read without the assessment filter, a supporting term alone making a match, the page dropped from the reference, the endpoint without the membership check, a match listed twice); the matching test failed every time.

Recorded runs:

| Date | Where | Result |
| --- | --- | --- |
| 2026-11-28 | Local, PostgreSQL 16, all migrations | 5 passed |
| 2026-12-13 | Local, PostgreSQL 16, all migrations (main after #176) | 5 passed |

## HU-13 — Confirm or correct document-derived answers

Jira: AGRC-123 · Task: AGRC-131 · Implementation: #99 and #100 · Acceptance tests: `backend/tests/acceptance/test_hu13_answer_confirmation.py` · Existing API and database tests: `backend/tests/test_answer_proposals.py`.

The acceptance tests exercise proposal generation, representative decisions and interview continuation through the API with PostgreSQL and a deterministic language model. The negative review/report check uses the database-backed services directly.

| AC | Given / When / Then | Test | Result |
| --- | --- | --- | --- |
| 1 | **Given** a document proposal, **when** the representative confirms it, **then** the approved answer and original source are retained. | `test_hu13_ac1_confirmed_answer_keeps_source_reference` | Pass |
| 2 | **Given** a proposal, **when** the representative corrects it, **then** their edited answer is saved and the original document source remains intact. | `test_hu13_ac2_corrected_answer_keeps_original_document_source` | Pass |
| 3 | **Given** a proposal, **when** rejected, **then** the control remains unanswered until the interview continues with a real participant answer. | `test_hu13_ac3_rejected_proposal_leaves_control_unanswered` | Pass |
| 4 | **Given** a document without a relevant passage, **when** proposals are generated, **then** the control remains unanswered. | `test_a_weak_or_missing_passage_leaves_the_control_unanswered` | Pass |
| 5 | **Given** evidence belonging to another organization or assessment, **when** proposals are generated or accessed, **then** that evidence is not offered or disclosed. | `test_other_organizations_and_assessments_are_never_used`, `test_a_proposal_is_not_found_through_another_organization_or_assessment` | Pass |
| 6 | **Given** a repeated generation or decision, **when** retried, **then** no duplicate proposal, answer or trace is created. | `test_generating_again_adds_no_proposal_and_no_trace`, `test_the_same_decision_can_be_retried_but_not_changed`, `test_the_database_refuses_duplicates_a_second_answer_and_other_tenants` | Pass |
| 7 | **Given** an undecided proposal, **when** the interview, review queue or report is opened, **then** it is not treated as an accepted or final answer. | `test_hu13_ac7_undecided_proposal_is_not_used_in_interview`, `test_hu13_ac7_unconfirmed_proposal_is_not_a_final_review_or_report_answer` | Pass |
| 8 | **Given** the implemented HU-13 flow, **when** automated and deployed checks run, **then** the relevant tests pass and the deployed flow is verified. | Automated suite and deployed manual validation | Deployment pending (Sprint 7) |

The confirm and correct cases also check that accepted document content is not injected into the interpretation prompt, no synthetic participant turn is created, and the resulting draft requires human review. The rejection and undecided cases check that no document source enters the result trace. Role restrictions are covered by `test_only_a_representative_can_decide` and `test_users_without_an_active_membership_get_404_and_no_content` in the existing API suite.

Recorded runs:

| Date | Where | Result |
| --- | --- | --- |
| 2026-11-30 | Original PR #101, local PostgreSQL | 5 passed; combined regression suite 125 passed |
| 2026-11-30 | Revised local tests, Python 3.13.17 | 37 passed (5 acceptance + 32 regression), 22.56 s; Ruff clean |
| 2026-12-01 | Reviewer re-validation (1fb9013, including current main) | 906 backend tests passed, none skipped; 34 acceptance tests passed; 91.95% coverage; all six deliberate mutations detected; Ruff and Alembic clean |

The reviewer identified a missing undecided-interview regression and an ineffective report assertion in the original tests. The revised tests address both; all five revised acceptance tests and 32 regression tests passed locally. The positive flow from an accepted proposal through consultant expert review to the final report, and deployed HU-13 validation, remain Sprint 7 work. The Sprint 5 Beta end-to-end test did not cover HU-13.

## HU-17 — See the gaps ordered by criticality

Story: as a security officer at the assessed organization, I want to see the gaps ordered by criticality, so that I know where to start when I cannot tackle them all.

Jira: AGRC-95 · Implementation: risk classification (#47, `backend/app/services/risk_classification.py`) and the gap list (`GET /api/v1/organizations/{organization_id}/assessments/{assessment_id}/gaps`, `backend/app/services/gaps.py`) and its screen on the Report page (`frontend/src/features/reports/GapList.jsx`) · Test file: `backend/tests/acceptance/test_hu17_gaps_ordered_by_criticality.py` · Unit tests: `backend/tests/test_risk_classification.py`, `backend/tests/test_gaps.py`

A gap is a control whose final result is partially implemented or not implemented. The final result is decided exactly as in the report (HU-21): only results confirmed by a consultant count, so the gap list and the report never disagree, and an agent draft that has not been reviewed is not a gap yet. Access is the same as for the report: active members of the organization, including its representatives (the security officers of this story), and platform administrators. Anyone else gets 404 and no data, as in HU-04 AC 1.

The classification follows Aligo's classification guide (handover `06_classification`). Priority (Critical, High, Medium, Low) belongs to the control, not to its status. Each gap carries named risks, and each risk has a fixed severity (Extreme, High, Medium, Low). The rules for PR.AA-01, PR.AA-03 and PR.AA-05 were confirmed by the PO for the Alpha and the Beta, and the rules for the 19 subcategories csf-0.3 adds were approved by the PO in AGRC-202 (rules 0.2). Aligo approved the rules with conditions on 7 December 2026 (decisions form, Q3): priorities, risks and recommendations stay provisional until a consultant confirms them in each assessment. The rule set is therefore still marked provisional (`rules_provisional: true`); a consultant confirms or changes the priority of each gap (AGRC-276, below).

In the tests the assessment is created through the API. AC 3 follows the whole flow: the representative answers in the interview, the agent saves a draft and the consultant accepts it. The other criteria give the controls their final results directly, as a consultant version would. The language model is replaced by a deterministic fake.

| AC | Given / When / Then | Test | Result |
| --- | --- | --- | --- |
| 1 | **Given** an assessment with control results, **when** the security officer views the gaps, **then** only controls whose result is partially implemented or not implemented are listed as gaps, and implemented, not applicable and not assessed controls are not. | `test_hu17_ac1_only_partially_or_not_implemented_controls_are_gaps` | Pass |
| 2 | **Given** several gaps, **when** the security officer views them, **then** they are ordered by priority (Critical first), then by their most severe risk (Extreme first), then not implemented before partially implemented, then by control code, and the order is the same every time. | `test_hu17_ac2_gaps_are_ordered_by_criticality_the_same_way_every_time` | Pass |
| 3 | **Given** a gap, **when** the security officer views it, **then** it shows its priority, its risks with their severity and the reason for the priority, it is marked as provisional while the rules are provisional, and it identifies the control result it is based on. | `test_hu17_ac3_each_gap_shows_its_classification_and_what_it_is_based_on` | Pass |
| 4 | **Given** a gap whose control has no classification rule, **when** the gaps are listed, **then** that gap is shown as not classified, without an invented priority, and the other gaps are still listed in order. | `test_hu17_ac4_a_control_without_a_rule_is_shown_as_not_classified` | Pass |
| 5 | **Given** a user without access to the organization or assessment, **when** they request the gaps, **then** access is denied and no gap data is disclosed. | `test_hu17_ac5_users_without_access_get_no_gap_data` | Pass |

What each test checks:

1. With implemented, not assessed and partially implemented results, only the partially implemented control is a gap. In a second assessment, not applicable is not a gap and not implemented is.
2. With the current rules (all three High, each with an Extreme risk), the not implemented gap comes first, then the others by control code, and a second request gives the same order. Raising one control to Critical puts it first. With equal priority, the gap whose worst risk is only High comes after the ones with an Extreme risk.
3. Before the consultant reviews the agent's draft, the list is empty and the control counts as pending. After the consultant accepts it, the gap shows the rule's priority, its risks sorted from the most severe, the reason, `rules_provisional: true` and `rule:risk-classification`, and it names the result it rests on: version 1, an accepted agent result.
4. With the rule for PR.AA-01 removed, its gap is listed last with no priority, risks or reason, and the other two gaps keep their order.
5. A consultant of another organization and a suspended consultant get 404 with no gap data. Asking with the outsider's own organization and this assessment's id also returns 404.

Each test was also checked against a deliberately broken implementation (not assessed counted as a gap, no ordering, a missing rule failing the list, no membership check, always citing version 1, unreviewed drafts counted as gaps); the matching test failed every time.

Not covered yet:

- The gap list is built from the final control results. The classification itself is not stored as a decision: every gap is traceable through the rule id and version in the response and the control result version it names. The saved gap analyses of HU-16 (`gap_analysis_runs`, AGRC-272) keep each list as it was when it was saved, and a consultant's priority review is a `finding_generated` trace (AGRC-276).
- Not assessed controls are not gaps, but they stay in the report's reviewed results, where they remain visible for human review.
- Aligo's materials give a severity for only four risks (Unauthorized access and System compromise are Extreme; Privilege escalation and Improper assignment of privileged functions are High). Since AGRC-202 a rule may also name one of the other risks in the guide when it is the one that fits the control (Unaddressed vulnerabilities, Lack of individual accountability, Lack of third-party controls oversight). Such a risk is shown with no severity ("severity pending Aligo"), never an invented one, and it does not count in the ordering: at equal priority, a gap whose risks are all unrated comes after the gaps with a rated risk. "Use of product / service" is not used, because the guide does not say what it covers. RC.RP-02 names no risk, because no risk in the list describes an outage; its reason says so.
- The gap list is shown on the Report page ("Gaps by criticality", `frontend/src/features/reports/GapList.jsx`). The page does not call `/gaps`: the report preview (`GET .../report`) carries the same list as `gap_list`, built from the same report view in the same request, so the list and the report on screen always agree. Since export version 1.5 the PDF and the JSON export include it too. Its screen tests are in `GapList.test.jsx`; the acceptance tests above check the `/gaps` API, which applies the same rules.
- A rule that names a risk outside Aligo's list is treated like a missing rule: the gap is listed as not classified instead of failing the list.
- Aligo's condition on PR.AA-03 (Q3, 7 December 2026; AGRC-278, rules and templates 0.3): an MFA gap that affects only regular, non-privileged users is Medium priority. It is read from the questions behind the accepted agent result (its trace's `combined_from`): administrators' MFA (IAM-01) implemented, the staff answer (RAC-01) partially or not implemented, and no gap in the password standard (PWD-01). The risks and their severities do not change, and the recommendation answers RAC-01 instead of IAM-01. Anything else keeps High, including a version a consultant wrote and an administrators' answer that is missing or not assessed. The tests are in `backend/tests/test_mfa_non_privileged_priority.py`. Since templates 0.4 (AGRC-251), when IAM-01 is implemented the recommendation also follows the password answer: a password-standard gap (PWD-01) gets the password recommendation, and together with a staff gap one recommendation covers both. The priority stays High in both cases. These cases are tested in `backend/tests/test_cynomi_export.py` and `backend/tests/test_e2e_export_regressions.py`.
- Consultant priority review (Q3, 7 December 2026; AGRC-276): in "Gaps by criticality", an administrator or consultant can change a gap's priority for this assessment, with a required written reason, or keep the rule's priority to confirm it (the reason is then optional). `PUT .../gaps/{control_code}/priority` takes only `priority` and `reason`; any other field, such as a severity or the risks, is rejected with 422, so severity stays the rule's. Each review is a `finding_generated` trace by the consultant (`output.kind = "priority_review"`, with the rule's priority, the previous and the new one, the reason, the result version and the rule's risks), and the newest one counts. The gap list, its order, the report preview and PDF, the roadmap, the JSON export and the Cynomi export (priority, review outcome `modified` and the reason in the note) all use it. A changed priority leads its rationale with the consultant's reason ("Changed by a consultant from High to Medium: <reason> Rule: <rule reason>"), so the recommendation's justification never pairs the new priority with the rule's reason alone. A review applies only while the gap rests on the same result version and the rule still gives the priority the consultant saw; otherwise the gap is back on the rule's priority, provisional. A gap without a review has no `priority_review` key, so the digests of reports signed before do not change. Representatives get 403, members of other organizations 404, and the demo report 409. The tests are in `backend/tests/test_gap_priority.py`, `backend/tests/test_cynomi_export.py` and `GapList.test.jsx`.
- Recommendations by risk level (Aligo's UAT change request, 11 December 2026; AGRC-281, `rule:remediation-by-risk-0.1`): in "Gaps by criticality" and in the PDF, every recommendation is listed once under the most severe rated risk of its gap (Extreme, High, Medium, Low, then "severity pending Aligo" and "no risk named"), keeping the gap list's order inside each level. It names the specific risk it mitigates, the consequence of its gap from the remediation template's `issue`, and then the risk categories the classification rule gives the gap, with their severity, which set the level. It is marked cross-cutting when its knowledge-base question is also mapped to another subcategory that is a gap in the same assessment, and it is then "also relevant to" those gaps (most are secondary, provisional csf-0.3 mappings, so it does not claim to close them) (in csf-0.3, IAM-03, the offboarding question, maps to PR.AA-01 and PR.AA-05). Without the knowledge base nothing is marked. Gaps without a recommendation are listed apart. The plan is built from the gap list, like the roadmap, and is not part of the signed snapshot. The tests are in `backend/tests/test_risk_plan.py` and `GapList.test.jsx`.

Recorded runs:

| Date | Where | Result |
| --- | --- | --- |
| 2026-11-15 | CI (Backend tests job), PostgreSQL 16, all migrations | 5 passed |
| 2026-12-13 | Local, PostgreSQL 16, all migrations (main after #176) | 5 passed |

## HU-18 — Recommend remediation with justification

Story: as a security officer at the assessed organization, I want a remediation recommendation for each gap, with the reason behind it, so that I know what to do about the gap and why.

Jira: AGRC-96 · Task: AGRC-143 · Implementation: remediation rules (#56, `backend/app/services/remediation.py`) and the recommendation on each gap of the HU-17 gap list (`backend/app/services/gaps.py`) · Test file: `backend/tests/acceptance/test_hu18_remediation_recommendations.py` · Unit tests: `backend/tests/test_remediation.py`, `backend/tests/test_gaps.py`

Each classified gap gets one recommendation, shaped like a finding in Aligo's finding data model: the issue and the target state as a matched pair, a task with ordered steps, the kind of change it needs (People, Process or Technology), a time horizon (Short, Mid or Long term), the evidence that will show the gap is closed, and a justification. The recommendation is a deterministic template per control, so the same gap always gets the same recommendation and no model call is made. The templates for PR.AA-01, PR.AA-03 and PR.AA-05 were set by the PO for the Beta, and the templates for the 19 subcategories csf-0.3 adds were approved by the PO in AGRC-202 (templates 0.2). Each answers the main csf-0.3 question mapped to its control, and its evidence to close the gap is that question's evidence examples. All of them stay marked as provisional: by Aligo's answer to Q3 (7 December 2026), recommendations are provisional until a consultant confirms them in each assessment, and there is no confirmation of a recommendation of its own yet. Access is the same as for the gap list.

The acceptance criteria were written by the PO from the story, Aligo's finding data model and Risk Remediation Plan, and the review of #56. They also cover the backlog requirement that the justification cites the control and the input that showed the gap, and that a gap without a recommendation is flagged for human review.

| AC | Given / When / Then | Test | Result |
| --- | --- | --- | --- |
| 1 | **Given** a classified gap, **when** the security officer views the gaps, **then** the gap shows a recommended task with ordered steps, the kind of change it needs (People, Process or Technology), when to do it (Short, Mid or Long term) and the evidence that will show the gap is closed. | `test_hu18_ac1_each_gap_gets_a_task_with_steps_kind_of_change_horizon_and_closing_evidence` | Pass |
| 2 | **Given** a gap that a consultant has confirmed, **when** the security officer views its recommendation, **then** it states the consequence of the gap and the target state, and a justification that cites the control, its assessed status and question, the reason for the priority, and the input that showed the gap (the reviewed result and its evidence). | `test_hu18_ac2_the_recommendation_explains_why` | Pass |
| 3 | **Given** one control that is partially implemented and one that is not implemented, **when** the security officer views their recommendations, **then** the partially implemented control gets steps that start from what is already in place, and the other gets the full steps. | `test_hu18_ac3_a_partially_implemented_control_starts_from_what_is_in_place` | Pass |
| 4 | **Given** a gap whose control has no remediation template, **when** the gaps are listed, **then** that gap is flagged for human review and shown without a recommendation, rather than an invented one, and the other gaps keep their recommendations and their order. | `test_hu18_ac4_a_gap_without_a_template_gets_no_invented_recommendation` | Pass |
| 5 | **Given** the gaps with their recommendations, **when** they are listed, **then** the recommendations are marked as provisional while the templates are provisional, and the status, priority, risks and order of the gaps are the same as without them (HU-17). | `test_hu18_ac5_recommendations_are_provisional_and_change_nothing_else` | Pass |
| 6 | **Given** a user without access to the organization or assessment, **when** they request the gaps, **then** access is denied and no recommendation is disclosed. | `test_hu18_ac6_users_without_access_get_no_recommendations` | Pass |

What each test checks:

1. With all three demo controls not implemented, every gap carries its template's task, full steps, dependency, time horizon and the KB evidence examples as the evidence that closes it; PR.AA-03 is Technology and PR.AA-05 is Mid term.
2. Through the whole flow (interview answer, agent draft, consultant acceptance), the gap's recommendation carries the template's issue and requirement, and the justification starts with the assessed status and the KB question, names the recommended task and the HU-17 priority with its reason, and ends with the input that showed the gap: result version 1 as the consultant accepted it, its explanation (a summary of the answer), and that there was no evidence at the time of the review. Files linked after the review are never cited as input (unit test).
3. PR.AA-03 partially implemented gets the shorter steps that start from what exists and a description that says so; PR.AA-05 not implemented gets the full steps.
4. With the template for PR.AA-01 removed, its gap is still classified and listed in its HU-17 place, with `remediation: null` and `remediation_needs_review: true`; the other two keep theirs and are not flagged. The Report page shows "Needs human review" on such a gap.
5. The response names `rule:remediation` and marks it provisional, and the order, statuses, priorities and risks are those of the HU-17 rules.
6. A consultant of another organization and a suspended consultant get 404, and the response contains no recommendation text.

Not covered yet:

- The gap list is computed live from the final results, so no recommendation is written to the decision trace. `build_remediation_trace` records one as `finding_generated` with `rule:remediation` once the HU-16 findings are stored.
- `estimated_effort_hours` and `improvement_score` are not given, because Aligo's materials have no values for these controls.
- The recommendations are shown on the Report page under "Remediation recommendations" (`GapList.jsx`, tests in `GapList.test.jsx`). The PDF and JSON exports do not include them, like the gap list.

Recorded runs:

| Date | Where | Result |
| --- | --- | --- |
| 2026-11-26 | Local, PostgreSQL 16, all migrations | 6 passed |
| 2026-11-29 | Local, PostgreSQL 16, all migrations, merged with main | 6 passed |

## HU-25 — Inspect reasoning traces and source references

Jira: AGRC-82 · Task: AGRC-65 · Implementation: AGRC-60 (trace view), AGRC-72 (persisted trace references) · Test file: `backend/tests/acceptance/test_hu25_inspect_reasoning_trace.py`

In every test the assessment is created through the API and a representative answers the first interview question, so the agent saves a real draft result with its decision trace. The language model is replaced by a deterministic fake.

| AC | Given / When / Then | Test | Result |
| --- | --- | --- | --- |
| 1 | **Given** an authorized administrator or expert opens a result, **when** the trace view is selected, **then** the assessment, control, result version, and organization context are identifiable. | `test_hu25_ac1_result_context_is_identifiable` | Pass |
| 2 | **Given** a trace is available, **when** the authorized reviewer opens it, **then** the view shows the trace steps and source references linked to the result. | `test_hu25_ac2_trace_steps_and_source_references_are_shown` | Pass |
| 3 | **Given** no trace exists or trace loading fails, **when** the view is opened, **then** the user sees a clear unavailable state and the system does not display a fabricated trace. | `test_hu25_ac3_no_trace_gives_an_unavailable_state_and_nothing_is_invented` | Pass |
| 4 | **Given** the user lacks access to the organization or assessment, **when** they request a trace or export, **then** access is denied and trace data is not disclosed. | `test_hu25_ac4_users_without_access_get_no_trace_data` | Pass |

What each test checks:

1. The consultant of the organization and a platform administrator open the agent's draft and see the organization (id and name), the assessment (id and title), the control (code and title), version 1 and author "agent". After the consultant corrects the draft, the trace of the new result shows version 2 and author "aligo_consultant".
2. The steps are the recorded decisions for this control in this assessment, oldest first. The decision that produced the result is among them (`status_assessed`, with the result's status), and its source reference is `interview_turn:<id>` of the representative's answer, which is stored in the same organization with the answer text.
3. A result with no linked decision returns its context, no linked decision and no steps: decisions of the other control are not borrowed. An unknown result is "not found", not an empty trace. The screen side is covered by `ReviewTrace.test.jsx`: "says clearly when no decision is linked and does not invent one", "warns when the linked decision is missing from the steps" and "shows an unavailable state on failure and retries with the latest token".
4. A consultant of another organization and a suspended consultant get 404, and the organization's representative gets 403 (HU-03), for the result trace, the assessment traces and the trace export. No response contains a trace id or the answer text. Asking with the outsider's own organization and this assessment's id returns no traces.

Each test was also checked against a deliberately broken implementation (steps not filtered by control, no access check on the result trace, representatives allowed to read traces, a fixed result version, the result's own decision left out); the matching test failed every time.

Recorded runs:

| Date | Where | Result |
| --- | --- | --- |
| 2026-11-01 | Local, PostgreSQL 16, all migrations | 4 passed |
| 2026-11-09 | CI (Backend tests job), PostgreSQL 16, all migrations (Sprint 5 main) | 4 passed |
| 2026-12-13 | Local, PostgreSQL 16, all migrations (main after #176) | 4 passed |

### Sprint 5 validation

Checked on 2026-11-09 against main after #36 (Ollama warm-up), #39 (evidence attached to controls), #40 and #43.

- The four HU-25 acceptance tests pass, and so do the 12 screen tests in `ReviewTrace.test.jsx`.
- The trace code did not change in Sprint 5. The trace endpoints (`traces.py`, `expert_reviews.py`), the trace services and schemas, and `ReviewTrace.jsx` are the same as at the end of Sprint 4. The only Sprint 5 changes in related services are two model settings in `interview_agent.py` (#36) and attaching evidence to controls in `evidence_links.py` (#39). Neither changes how traces are recorded or shown.
- All four criteria are still met as tested above.

Known limits, not covered by the criteria:

- Evidence attached to a control (#39) appears in the Expert Review evidence panel, not as a source of the agent's decision. A file becomes a step of the trace only when a consultant verifies it (an `evidence_validated` decision citing the file, AGRC-269).
- The criteria were checked by the automated tests. The browser checks below were not recorded on the deployed Beta. The HU-02/HU-03 checks on the Beta (2026-11-29) covered part of AC1 and AC4: the consultant opened the trace of a draft (200) and the representative got 403 for it.

Changes after Sprint 5 that touch the trace (the four tests above still pass, see the run of 2026-12-13):

- A confirmed or corrected document answer (HU-13) is cited by the agent's decision as a `document_span` source, next to the interview answer, and each answer proposal is an `evidence_extracted` decision citing its passage.
- The trace of a reviewed control also opens from the report ("Why?", `GET .../controls/{code}/trace`, AGRC-268), with the same access rules: administrators, consultants and platform administrators; representatives get 403 and non-members 404.

Checks for the end-to-end test on the deployed environment (one per criterion, done in the browser):

| AC | Check |
| --- | --- |
| 1 | As the consultant, open an agent draft in Expert Review and open its trace. Organization, Assessment, Control and "Result version 1 (AI draft)" are shown. After correcting the draft, the trace shows "2 (Consultant version)". |
| 2 | The trace lists the decisions for that control, oldest first, including "Status assessed", and its source points to the representative's answer. |
| 3 | A result without a linked decision shows "No recorded decision is linked to this result version." and no invented steps. |
| 4 | Signed in as the organization's representative, no trace content (steps, answer text) is shown. |
