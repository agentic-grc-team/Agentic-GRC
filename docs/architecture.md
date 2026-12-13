# Architecture and technical overview

How the Agentic GRC prototype is built at the end of Sprint 7 (13 December 2026), for a developer who joins the project. It
explains the parts of the system, how a request flows through them, and how login, organization
isolation and roles work, what the data model and the JSON export look like, and how to add a
framework or knowledge-base version. Details that already have their own document are linked, not repeated.

| Topic | Document |
|---|---|
| Run the backend locally, environment variables | [`backend/README.md`](../backend/README.md) |
| Run the frontend locally, build under a sub-path | [`frontend/README.md`](../frontend/README.md) |
| Interview agent: graph, rules, fallbacks | [`backend/app/agent/README.md`](../backend/app/agent/README.md) |
| Local Ollama setup, the optional Gemini provider and model benchmarks | [`ollama-setup.md`](ollama-setup.md) |
| Install on the university VMs | [`deployment-vm.md`](deployment-vm.md) |
| Operate the VMs: logs, restarts, backups, recovery | [`runbook-vm.md`](runbook-vm.md) |
| Decisions: framework scope, agent and LLM, data governance, hosted model | [`decisions/`](decisions/) |
| Reasoning trace schema, agent–backend contract, passage matching, answer proposals, contradictions, maturity | [`design/`](design/) |
| Knowledge base csf-0.3: scope, questions, mappings, open items | [`knowledge-base/csf-0.3.md`](knowledge-base/csf-0.3.md) |
| Questionnaire coverage and traceability, deviations from Aligo's methodology | [`knowledge-base/csf-0.3-coverage.md`](knowledge-base/csf-0.3-coverage.md) |
| Microsoft 365 test tenant: app registration and configuration | [`m365-tenant-setup.md`](m365-tenant-setup.md) |
| Signed report versions (Ed25519) and certificate signing (PAdES, CMS) | [`report-signing.md`](report-signing.md), [`report-certificate-signing.md`](report-certificate-signing.md) |
| Cynomi-shaped JSON export and its schema check | [`cynomi-json-export.md`](cynomi-json-export.md) |
| Acceptance tests traced to user stories | [`testing/acceptance-tests.md`](testing/acceptance-tests.md) |
| Spanish answer interpretation: results and limitations | [`testing/spanish-evaluation.md`](testing/spanish-evaluation.md) |
| The agent compared with NIST's single-shot prompt | [`testing/nist-baseline-comparison.md`](testing/nist-baseline-comparison.md) |
| Dependency audits and secret scanning | [`testing/security-maintenance.md`](testing/security-maintenance.md) |
| Code style and formatting rules | [`coding-standards.md`](coding-standards.md) |

## 1. System overview

A consultant from Aligo creates an assessment for a client organization. A representative of that
organization answers a conversational interview and uploads the evidence the agent asks for. The
agent proposes a status for each in-scope NIST CSF 2.0 control; the consultant accepts, modifies
or rejects each proposal; the report and the gap list are built from the confirmed results. A
consultant can also collect a few identity settings from a Microsoft 365 test tenant as evidence,
finalize and sign the report, and export it as JSON or in a Cynomi-shaped format.

```mermaid
flowchart LR
    browser["Browser<br/>React app"]
    supabase["Supabase Auth<br/>(login only)"]
    nginx["nginx"]
    api["FastAPI backend<br/>/api/v1"]
    agent["Interview agent<br/>LangGraph"]
    ollama["Ollama<br/>llama3.1:8b (default)"]
    gemini["Gemini API<br/>(optional, synthetic data only)"]
    graph["Microsoft Graph<br/>(M365 test tenant, read-only)"]
    smtp["SMTP relay<br/>(invitation emails)"]
    db[("PostgreSQL<br/>data, traces,<br/>agent checkpoints")]
    files[("Evidence files<br/>on disk")]

    browser -- "sign in" --> supabase
    browser -- "HTTPS + bearer token" --> nginx
    nginx --> api
    nginx -- "/supabase/ (Beta only)" --> supabase
    api -- "verify token" --> supabase
    api --> agent
    agent --> ollama
    agent -. "AGRC_LLM_PROVIDER=gemini" .-> gemini
    api -. "MS365_DATA_MODE=graph" .-> graph
    api --> smtp
    api --> db
    agent -- "checkpoints" --> db
    api --> files
```

On the Beta the request path is: university proxy → nginx `:80` → API `127.0.0.1:8000` → the
model, and PostgreSQL on the database VM. The model is Ollama on `127.0.0.1:11434` on the same VM,
or the Gemini API when `AGRC_LLM_PROVIDER=gemini`; Aligo approved Gemini for the Beta user tests,
with synthetic data only ([ADR 0005](decisions/0005-hosted-model-synthetic-data.md)). There is no
automatic switch between the two. Section 9 has the deployment.

## 2. Frontend

- **Stack:** React 19 and Vite, plain JavaScript (no TypeScript). Tests use Vitest and Testing
  Library.
- **Structure:** `frontend/src/App.jsx` holds the navigation rail and switches between the
  workspaces in `frontend/src/features/`: `organizations`, `assessments`, `interviews`,
  `expertReviews` and `reports`. Each feature has its own `api.js` for its backend calls. Signed-out
  visitors see the landing page in `features/landing` (what the product does and the sign-in form).
- **Login:** the Supabase JS client in `frontend/src/auth/` signs the user in (email and password,
  optionally Google) and keeps the session in the browser tab. Every API call sends the Supabase
  access token as a bearer token.
- **Navigation by role:** the rail hides Client onboarding and Expert reviews for a representative.
  This is only for usability; the backend enforces the rules (section 8).
- **Base path:** built with `VITE_BASE_PATH=/agentic-grc/` for the Beta, so assets, routes and the
  API base follow the sub-path ([`frontend/README.md`](../frontend/README.md)).

## 3. Backend

- **Stack:** Python 3.13 (the CI version), FastAPI, SQLAlchemy 2, Alembic, psycopg 3, Pydantic,
  LangGraph, ReportLab for the PDF report, pyHanko and `cryptography` for report signatures,
  pdfplumber, python-docx and pandas with openpyxl for text extraction, httpx for Microsoft Graph and Gemini,
  jsonschema for the Cynomi export check.
- **Structure** (`backend/app/`):

  | Folder | Contents |
  |---|---|
  | `api/v1/endpoints/` | HTTP routes, one module per area |
  | `services/` | Business logic: assessments, interviews, evidence, answer proposals, contradictions, expert reviews, reports (`services/reports/`), gaps, risk classification, remediation, maturity, report signing, Cynomi export, Microsoft 365 collection and checks (`services/m365/`) |
  | `agent/` | The interview agent ([README](../backend/app/agent/README.md)) |
  | `security/` | Token verification, identity mirror, review access checks |
  | `db/` | SQLAlchemy models and the database session |
  | `core/` | Settings read from the environment |

- **API areas** (all under `/api/v1`):

  | Area | Routes |
  |---|---|
  | Account | `GET /auth/me`, `POST /auth/accept-invitation` |
  | Organizations and invitations | `/organizations`, `/organizations/{org}`, `/organizations/{org}/invitations`, `/organizations/{org}/members` (list, change, remove), `/organizations/me/invitations`, `/organizations/invitations/{invitation}/accept` |
  | Assessments | `/organizations/{org}/assessments`, `.../{assessment}`, `.../scope`, `.../controls` |
  | Interview | `.../{assessment}/interview`, `.../interview/status`, `.../interview/turns` |
  | Evidence | `/evidence/` (upload, list), `/evidence/links`, `/evidence/{id}/controls` (link, unlink), `.../{assessment}/evidence-items` |
  | Document passages and answer proposals | `.../{assessment}/passage-matches`, `.../answer-proposals`, `.../answer-proposals:generate`, `.../answer-proposals/{proposal}/decision` |
  | Contradictions | `.../{assessment}/contradictions` |
  | Microsoft 365 | `.../{assessment}/tenant-snapshots` (collect, list), `.../tenant-snapshots/{snapshot}`, `.../tenant-checks` |
  | Expert review | `/expert-reviews/pending`, `/expert-reviews/reviewed`, `/expert-reviews/{result}/trace`, `.../evidence`, `.../evidence/{file}/file`, `.../evidence/{file}/verification`, `.../decision` |
  | Reasoning traces | `.../{assessment}/traces`, `.../traces/export`, `.../controls/{code}/trace` |
  | Report | `.../{assessment}/report`, `.../report.pdf`, `.../report.json`, `.../report/finalize`, `.../report/signature`, `.../report/signature/{report}/revoke`, `.../report/signature/{report}/json.zip`, `.../roadmap.csv`, `.../comparison`, `.../comparison/candidates`, `.../posture-trend`, `.../export/cynomi.json` |
  | Gaps | `.../{assessment}/gaps`, `.../gaps/runs`, `.../gaps/regenerate`, `.../gaps/{code}/priority` |
  | Report verification (no sign-in) | `/reports/verify/{report}` (read, upload a PDF to check) |
  | Other | `/health`, `/reference-data/industry-sectors`, `/reference-data/organization-sizes`, `/reference-data/knowledge-bases` |

  The interactive API documentation is at `/docs` when the backend runs.

## 4. Interview agent and data

- **The model interprets, code decides.** The agent is a LangGraph state machine. The model
  (Ollama with `llama3.1:8b` by default, or Gemini when `AGRC_LLM_PROVIDER=gemini`) turns a
  free-text answer into structured fields and words the follow-up questions; Python rules in
  `agent/rules.py` choose the next step and the control status. If the model fails or times out,
  keyword fallbacks keep the interview going and the result goes to human review. Every model
  decision records `model_name` in its trace. Details and reasons:
  [agent README](../backend/app/agent/README.md),
  [ADR 0002](decisions/0002-agent-architecture-llm-data-policy.md),
  [ADR 0005](decisions/0005-hosted-model-synthetic-data.md).
- **Answers across questions and sessions:** a control that several questions map to gets a
  combined result (`rule:combined_answers`), and a new session skips the questions earlier sessions
  answered and uses those answers (AGRC-172, AGRC-228, AGRC-260). Two answers of one session that
  cannot both be true, by a consistency rule in the knowledge base, are recorded as a
  `contradiction_detected` decision and sent to human review (HU-07,
  [design](design/hu07-answer-contradictions.md)).
- **Pause and resume:** the agent's state is saved by the LangGraph Postgres checkpointer, one thread
  per interview session, in the `agentic_grc_private` schema. An interview can stop and continue
  later.
- **Human in the loop:** every result the agent writes is a draft. It reaches the report only after
  a consultant accepts or modifies it in Expert review.
- **Explainability:** each decision of the agent and each review is stored as a reasoning trace
  ([trace schema](design/trace-schema.md)). Traces, results and reviews are append-only: database
  triggers reject `UPDATE`, `DELETE` and `TRUNCATE` on `decision_traces`, `decision_trace_sources`,
  `control_results` and `control_result_reviews`. A change is a new version, never an edit.
- **Database:** PostgreSQL. During development it is a Supabase project; on the Beta it is
  PostgreSQL 18 on the database VM. The schema is managed by Alembic (`backend/migrations/`).
- **Evidence files:** stored on the backend host's disk (on the Beta in
  `/var/lib/agentic-grc/uploaded_evidence`); the database keeps their metadata and their links to
  controls. Allowed types: PDF, TXT, DOCX, CSV, XLSX.
- **Document passages:** the text of each file is extracted on upload (PDF pages are kept apart,
  and each row of a Word table is its own passage). When a consultant opens Expert review, the
  passages that mention an in-scope control are proposed next to it, with the file, page or section
  and the matched terms. Matching is lexical (`lexical-0.5`, English and Spanish terms for all 22
  csf-0.3 controls), computed when it is read and never stored; a proposed passage is always marked
  `not_verified` ([design](design/hu12-passage-matching.md)).
- **Answer proposals (HU-13):** a passage above the threshold becomes a proposed answer to an
  interview question. It is not an answer until the representative confirms or corrects it; then the
  agent uses it and cites the passage as a `document_span` source, and the result keeps
  `evidence_pending` until a consultant verifies it ([design](design/hu13-evidence-answer-proposals.md)).
- **Verified files:** in Expert review a consultant can mark a linked file as verified for a result,
  or withdraw that, each as an `evidence_validated` trace (AGRC-269). The report lists each linked
  file as verified or not verified.
- **Contradictions between sources (HU-14):** for each in-scope control, the interview, the
  documents and the Microsoft 365 checks are compared when the list is requested (nothing is stored),
  and a disagreement is shown to the consultant in Expert review, next to the HU-07 contradictions
  ([design](design/hu14-contradictions.md)).
- **Microsoft 365 evidence (HU-28):** a consultant starts a collection from the assessment. The
  backend reads the tenant through Microsoft Graph with a read-only app (`MS365_DATA_MODE=graph`), or
  uses a built-in sample (`sample`), stores a dated snapshot, and runs four checks: MFA required for
  all users and MFA registration (PR.AA-03), the number of Global Administrators (PR.AA-05) and
  accounts inactive for 90+ days (PR.AA-01). The results are evidence only; they never set a control
  status ([setup](m365-tenant-setup.md)).
- **Data allowed:** `INTERVIEW_DATA_MODE` is `synthetic` by default. Real organizational data is
  blocked until the approvals in [ADR 0003](decisions/0003-interview-data-governance.md) are in
  place.

## 5. Data model

All tables are defined in `backend/app/db/models.py` (30 tables) and created by the Alembic
migrations in `backend/migrations/versions/`. Every table that holds an organization's data (all except
`users`, the reference lists and the knowledge-base tables) has an `organization_id` column, which is what the isolation checks in section 8 filter on.

| Group | Tables | What they hold |
|---|---|---|
| Users and organizations | `users`, `organizations`, `organization_memberships`, `organization_invitations`, `industry_sectors`, `organization_sizes` | Local user rows (the `id` is the Supabase account id), organizations, one membership (role and status) per user and organization, invitations, and the reference lists for sector and size |
| Knowledge base | `frameworks`, `framework_versions`, `framework_elements`, `kb_versions`, `interview_blocks`, `assessment_modules`, `questions` | The NIST CSF 2.0 catalog (functions, categories and the 106 subcategories, loaded by `python -m app.cli import-csf`), and questions grouped into modules and blocks, under a KB version of a framework version. A KB version is `draft`, `published` or `retired`; only a published one is used for interviews |
| Interview | `assessments`, `assessment_participants`, `assessment_sessions`, `session_participants`, `interview_turns` | An assessment (framework, framework version and KB version are stored on it), who takes part, interview sessions and each question–answer turn |
| Results | `assessment_controls`, `control_results`, `control_result_reviews` | The controls in scope of an assessment; versioned results per control (`version_no`, `based_on_result_id`, `author_actor` = `agent` or `aligo_consultant`, status, explanation, evidence references); review outcomes (`accepted`, `modified`, `rejected`) |
| Evidence | `evidence_files`, `evidence_control_links`, `evidence_answer_proposals` | Metadata and extracted text of uploaded files (the file itself is on disk), which file is linked to which control, and the answers proposed from documents (HU-13) |
| Microsoft 365 | `tenant_configuration_snapshots`, `tenant_check_results` | Dated snapshots of the settings read from the tenant, and the result of each check on a snapshot |
| Reports | `gap_analysis_runs`, `signed_reports` | Gap analyses saved when an assessment is completed and when a consultant regenerates them (HU-16), and finalized, signed report versions with their digests, signatures and status (`active` or `revoked`) |
| Traces | `decision_traces`, `decision_trace_sources` | The reasoning trace of each agent decision and each human decision, and the sources it used |

A result is never edited. The agent writes a result; a consultant's modification is a new version
that points to the one it replaces (`based_on_result_id`), and the review row records which version
the review produced (`resulting_result_id`). In the report, the version with the highest
`version_no` decides the state of each control. The tables
`control_results`, `control_result_reviews`, `decision_traces` and `decision_trace_sources` are
append-only (section 4).

The LangGraph checkpoints of paused interviews are not in these tables. The checkpointer keeps them
in its own tables in the `agentic_grc_private` schema.

## 6. Report and JSON export format

The report endpoints are under `/api/v1/organizations/{organization}/assessments/{assessment}`:

| Endpoint | Returns |
|---|---|
| `GET .../report` | The report preview shown in the app: the report plus the gap list |
| `GET .../report.pdf` | The PDF, as `agentic-grc-report-{assessment_id}.pdf`: the newest active signed version, or the current unsigned PDF when there is none |
| `GET .../report.json` | The structured export, as `agentic-grc-report-{assessment_id}.json` |
| `POST .../report/finalize`, `GET .../report/signature`, `POST .../report/signature/{report}/revoke` | Finalize and sign a completed report as an immutable version, read the signature state (including whether the signed PDF is out of date), revoke a version with a reason ([`report-signing.md`](report-signing.md)) |
| `GET .../report/signature/{report}/json.zip` | A certificate-signed version's JSON and its detached CMS signature ([`report-certificate-signing.md`](report-certificate-signing.md)) |
| `GET .../export/cynomi.json` | The Cynomi-shaped export, checked against Aligo's draft schema ([`cynomi-json-export.md`](cynomi-json-export.md)) |
| `GET .../roadmap.csv` | The remediation roadmap of the reviewed gaps, one row per action, quick wins first (AGRC-274) |
| `GET .../comparison`, `.../comparison/candidates`, `.../posture-trend` | This assessment compared with an earlier completed one of the organization, and the compliance and maturity trend over the completed assessments |

Every finalized version is signed with Ed25519, and the public page `/verify-report/{report}` (API
`/reports/verify/{report}`, no sign-in) tells whether an uploaded PDF is valid, modified or revoked.
With `REPORT_CERTIFICATE_SIGNING_REQUIRED=true` the PDF also carries a PAdES signature with an X.509
certificate representing Aligo (a self-signed test certificate for the project), so Acrobat can
check it, and the JSON gets a detached CMS signature with the same certificate (AGRC-279).

`report.pdf` and `report/finalize` take `?language=en|es` (AGRC-275, default `en`). Spanish changes only the fixed text: labels, section titles, status, priority and risk names, the remediation templates, the rules' reasons and the partial-coverage notes (catalog in `app/services/reports/i18n_es*.py`). The data is the same in both. Free text (answers, consultant explanations, Microsoft 365 findings) and NIST subcategory titles stay as written. A report signed in Spanish records `"language": "es"` in its signed snapshot, so its digest differs from the English one. Verification is unchanged and shows the language. Each language has its own signed versions: `report.pdf?language=xx` serves the newest active signed PDF in that language, or an unsigned draft if there is none, and signing in one language does not revoke the other. `report/signature?language=xx` describes the PDF in that language (`latest`, `active`, `is_outdated`) and lists in `signed_languages` every language with an active signed PDF, so the report screen never shows a signature that the download in the selected language would not carry. Rule reasons filled in with values (the PR.AA-03 condition for non-privileged users) are matched against their English template and rebuilt in Spanish (`TEMPLATES_ES`). The JSON export and the preview stay in English.

The PDF and JSON include the preview's reviewed gap analysis (risk classification and preliminary remediation). The JSON schema is
defined by the Pydantic models in `backend/app/schemas/report.py`:

```text
ReportExport
├─ export_format: "agentic-grc.assessment-report"
├─ export_version: "1.7"            (1.5 gap_list; 1.6 verified files; 1.7 partially assessed)
├─ gap_list: GapList                 (rules and remediation versions and whether they are provisional,
│                                   reviewed gaps with priority, risks, remediation, evidence,
│                                   priority_review when a consultant changed or confirmed the
│                                   priority (AGRC-276), and pending_controls)
├─ comparison: null, or this assessment compared with an earlier one (?compare_with=<assessment>)
└─ report: ReportView
   ├─ organization: id, name, sector, size
   ├─ assessment: id, title, framework ("NIST CSF 2.0"), kb_version, status,
   │              started_at, completed_at
   ├─ generated_at, is_demo_data
   ├─ scope[]: code, title                         (sorted by code)
   ├─ results[]: FinalResult                       (sorted by code)
   │   code, title, control_status, status_label, basis, reviewed_by, reviewed_at,
   │   explanation, not_assessed_reason, evidence_pending, maturity_current, maturity_target,
   │   partial_assessment (null, or what a one-question subcategory covers and leaves out),
   │   evidence[]: source_type, reference, excerpt, nature
   │   linked_evidence[]: id, file_name, file_type, size_bytes, sha256, uploaded_at, linked_at,
   │                      added_after_review, verification, verification_label, verified_at
   ├─ pending[]: code, title, reason, reason_label (sorted by code)
   ├─ exclusions[]: code, title, justification, reviewed_by, reviewed_at
   ├─ summary: controls_in_scope, finalized, pending, final_with_evidence_pending,
   │           partially_assessed, coverage_pct, status_counts, compliance
   ├─ tenant_evidence: null, or the newest Microsoft 365 snapshot of the assessment
   │   snapshot_id, collected_at, source, source_label, tenant_name,
   │   checks[]: check_id, title, control_code, outcome, outcome_label, summary,
   │             settings[]: reference, excerpt          (sorted by control code)
   └─ maturity: current/target levels and gaps, or explicit insufficient information
```

Allowed values:

- `control_status`: `implemented`, `partially_implemented`, `not_implemented`, `not_assessed`,
  `not_applicable`. A control marked `not_applicable` in review is listed under `exclusions`, not
  `results`.
- `basis`: `accepted_agent_result` (the consultant accepted the agent's result) or
  `consultant_version` (the consultant wrote a new version).
- `pending[].reason`: `awaiting_review`, `rejected_awaiting_new_version`,
  `modified_awaiting_consultant_version`, `no_result`.
- `evidence[].source_type`: `interview_turn`, `document_span`, `tenant_configuration`,
  `prior_phase_evidence`; `evidence[].nature`: `intent`, `implementation`, `attestation`.
- `linked_evidence[].verification`: `not_verified` or `verified` (a consultant verified the file for
  this result, AGRC-269).
- `summary.coverage_pct` is finalized controls divided by controls in scope, times 100, rounded to
  one decimal. `summary.status_counts` always has the keys `implemented`, `partially_implemented`,
  `not_implemented` and `not_assessed`.

`tenant_evidence.checks[].outcome` is `pass`, `fail` or `not_available`. These results are evidence for their subcategory; they never set a control status. The snapshot's user lists stay out of the report.

When the newest active signed version has a certificate-signed JSON and no `compare_with` is given,
`report.json` returns exactly those signed bytes instead of the live data (AGRC-279). With
`compare_with` it returns the live data with the comparison.

Only reviewed results reach the report and gap list; drafts never do. Linked files appear with their metadata
and SHA-256 hash, never with their extracted text. Version 1.1 added `results[].linked_evidence`; a change that removes or renames a field should
raise `export_version` again.

## 7. Adding a framework or a knowledge-base version

The database can hold several frameworks and KB versions (section 5). The application supports one
framework, NIST CSF 2.0, and two KB versions: `demo-0.2` (3 subcategories, the default for new
assessments) and `csf-0.3` (the 22-subcategory MVP scope, [documented here](knowledge-base/csf-0.3.md)).
Each assessment keeps the version it was started with, and the interview and the answer proposals
load the questions of that version. Adding a version is a code change, not only a data change.
These are the places to touch:

1. **Questions.** Write the KB file in the format of `backend/app/agent/data/kb_csf_0_3.yaml`:
   `kb_version`, `title`, `is_provisional`, `language_code`, the topical `modules` with their
   audience `block`, and per question a `code`, `module`, `text`, `intent`, `detail_needed`,
   `clarification`, `evidence_examples` and `mappings` (`node_code`, `justification`, `confidence`,
   `confirmation`, `confirmed_on`). Register the file in `KB_FILES` in
   `backend/app/services/knowledge_bases.py`. Loading refuses a file whose `kb_version` differs from
   its registration or that maps to a code missing from the NIST CSF 2.0 catalog, and the interview
   refuses a language other than `en`. `AGRC_KB_PATH` is a development override that replaces only
   the version written in that file.
2. **Questions in the database.** If the KB version exists in `kb_versions` with its modules and
   questions, the interview uses those rows, matched to the YAML by question `code`. The repository
   has no script that loads a KB into these tables; they have to be filled by hand or by a new
   script. Without rows, the interview falls back to the YAML questions, which is allowed only in
   `synthetic` data mode.
3. **Controls in scope.** Add the version and its control codes to `KB_SCOPES` in
   `backend/app/services/assessment_scope.py`; a test checks that they are exactly the codes the
   questions map to. The titles come from the NIST CSF 2.0 catalog
   (`backend/app/data/nist_csf_2_0/core.csv`), so nothing is copied. `KB_SCOPES` also decides which
   values of `kb_version` the API accepts when an assessment is started, and
   `GET /api/v1/reference-data/knowledge-bases` offers the registered versions to the new-assessment
   form. `DEFAULT_KB_VERSION` is in `backend/app/schemas/assessments.py`.
4. **Per-control tables.** Each control needs an entry in three tables keyed by control code:
   `CONTROL_TERMS` in `services/passage_matching.py` (passage matching, HU-12),
   `CONTROL_RULES` in `services/risk_classification.py` (risk priority, HU-17) and
   `REMEDIATION_TEMPLATES` in `services/remediation.py` (recommendations, HU-18). A control without
   an entry still works in the interview and the report, but it gets no proposed passages, its gaps
   are listed as unclassified, and it gets no recommendation. Tests require an entry for every
   control in a KB scope, except the controls listed in `CONTROLS_AWAITING_TERMS` and
   `CONTROLS_AWAITING_RULES` in `assessment_scope.py`. Today both lists are empty: every control has
   its rule and template since AGRC-202, and its passage-matching terms since matcher `lexical-0.3`.
5. **A framework other than NIST CSF 2.0.** `start_assessment` in `services/assessments.py` stores
   `framework_code="NIST-CSF"` and `framework_version="2.0"` for every assessment, and the report
   model has `"NIST CSF 2.0"` as the framework name. Both have to change, together with the
   function and category titles in `assessment_scope.py` and the catalog check in
   `knowledge_bases.py`.
6. **Tests.** Add tests for the new scope and rules next to the existing ones in `backend/tests/`,
   and run the full suite (section 10).

The real knowledge base (backlog item E0-03) is expected to replace the YAML files; moving the
per-control tables and the framework name into the database would turn steps 3–5 into data changes.

## 8. Authentication, organization isolation and roles

### Login

Supabase Auth is the identity provider; the backend issues no tokens of its own.

1. The browser signs in with Supabase and gets an access token.
2. Each API request carries the token. The backend checks it with Supabase's user endpoint
   (`/auth/v1/user`) and loads the matching application user (`public.users`). An invalid token
   returns 401.
3. Public sign-up is off. A new user joins through an invitation: an organization administrator
   invites by email, sent through the configured SMTP server, and the link is single-use, stored
   only as a SHA-256 hash and valid for seven days. Where email is blocked, an `in_app` invitation is
   accepted from the workspace after signing in
   ([`backend/README.md`](../backend/README.md#organizations-and-invitations)).

On the Beta two things differ ([`deployment-vm.md`](deployment-vm.md)):

- The university proxy only allows the browser to call its own origin, so nginx forwards
  `/agentic-grc/supabase/` to Supabase.
- The database is not a Supabase project, so `auth.users` is a stand-in table. With
  `AUTH_MIRROR_LOCAL_IDENTITIES=true` the backend writes a minimal row there for a user Supabase has
  already verified (`backend/app/security/local_identity.py`). The row grants nothing: memberships,
  roles and admin rights are still checked in `public`.

### Roles

| Role | Where it is stored | Meaning |
|---|---|---|
| Platform administrator | `users.is_platform_admin` | Operates the platform; can see every organization |
| Administrator | `organization_memberships.role` | Manages one organization and invites its members |
| Consultant | `organization_memberships.role` | Aligo consultant: runs assessments and reviews the agent's results |
| Representative | `organization_memberships.role` | Person at the assessed organization: answers the interview and provides evidence |

A membership is `active` or `suspended`; a suspended membership counts as no membership.

### What each role can do

| Action | Consultant / administrator | Representative | No active membership in the organization |
|---|---|---|---|
| Create an assessment | Yes | No (403) | No (404) |
| Open, read and answer the interview | Yes | Yes | No (404) |
| Upload evidence, list evidence and links, link and unlink files | Yes | Yes | No (403) |
| Expert review: queue, decision, review evidence | Yes | No (403, not in the queue) | No (404, not in the queue) |
| Reasoning traces and trace export | Yes | No (403) | No (404) |
| Report (preview, PDF, JSON), gap list, roadmap, comparison and trend | Yes | Yes | No (404) |
| Proposed document passages, list answer proposals | Yes | Yes | No (404) |
| Generate answer proposals | Consultant yes, administrator no (403) | Yes | No (404) |
| Confirm, correct or reject an answer proposal | No (403) | Yes | No (404) |
| Contradictions, evidence items, Microsoft 365 snapshots and checks | Yes | No (403) | No (404) |
| Verify a linked file, change or confirm a gap's priority, save a new gap analysis | Yes | No (403) | No (404) |
| Cynomi export | Yes | No (403) | No (404) |
| Finalize and sign, revoke a signed version | Yes; with certificate signing on, only a consultant can sign, and revoking stays open to administrators and consultants | No (403) | No (404) |
| Invite members, edit the organization | Administrator only | No | No |

Checking a signed PDF on the public verification page needs no sign-in.

A platform administrator passes these checks without a membership, with these exceptions:
uploading, listing, linking and unlinking evidence, reading proposed passages and answer proposals
need an active membership, as for everyone else, and certificate signing needs an active consultant
membership. Revoking a signed version follows the usual rule, so a platform administrator can revoke
without a membership.

### How isolation is enforced

- **In the API, on every request.** Each route looks up the caller's active membership in the
  organization the resource belongs to and, where needed, checks the role. An assessment, result or
  trace of another organization is not returned even when its id is known, including when it is
  put under the caller's own organization in the URL.
- **404 instead of 403 for outsiders.** A user with no membership gets the same answer as for an
  organization or assessment that does not exist, so nothing about it leaks. A member with the
  wrong role gets 403. The evidence routes are the exception: they answer outsiders with 403.
- **In the database, for references.** Composite foreign keys tie rows to their organization: for
  example, a trace can only point to an assessment, or to another trace, of the same organization
  and assessment.
- **Row-level security** is enabled on the application tables with no policies. It does not
  implement the isolation above; that is done by the API.

The rules are verified by `backend/tests/test_cross_organization_api.py` and the HU-02/HU-03
acceptance tests, listed with their results in
[`testing/acceptance-tests.md`](testing/acceptance-tests.md#hu-02--hu-03--organization-isolation-and-role-permissions).

## 9. Deployment

The Beta runs on two university VMs, reached through a bastion:

| VM | Runs |
|---|---|
| `agentic-grc` (app, Tesla M10 GPU) | nginx, the FastAPI backend and Ollama, as systemd services |
| `db-agentic-grc` (database) | PostgreSQL 18 and a nightly `pg_dump` |

Public URL: <https://gita.udea.edu.co/agentic-grc/>. Installation is in
[`deployment-vm.md`](deployment-vm.md); operation, backups and recovery are in
[`runbook-vm.md`](runbook-vm.md). Secrets stay in `/etc/agentic-grc/backend.env` on the app VM and
are never committed: the Supabase keys, the report signing key and certificate password, and, when
they are used, the Gemini API key and the Microsoft 365 client secret
([`deploy/vm/backend.env.example`](../deploy/vm/backend.env.example) lists most settings without
values; the signing settings are in [`report-signing.md`](report-signing.md) and
[`report-certificate-signing.md`](report-certificate-signing.md)). The certificate bundle itself is
kept outside the repository, readable only by the backend service account.

## 10. Tests and CI

### Running the tests

| Suite | Where | Command | Needs |
|---|---|---|---|
| Backend: unit, integration, acceptance | `backend/` | `python -m pytest` | Python venv; PostgreSQL for the database tests |
| Backend lint | `backend/` | `ruff check .` | – |
| Models match migrations | `backend/` | `alembic check` | PostgreSQL with all migrations applied |
| Frontend tests | `frontend/` | `npm test` | `npm ci` |
| Frontend lint and formatting | `frontend/` | `npm run lint`, `npm run format:check` | `npm ci` |
| Frontend build | `frontend/` | `npm run build` | `npm ci` |
| Model accuracy and latency (not in CI) | `backend/` | `python scripts/benchmark_models.py llama3.1:8b --repeat 3 --machine "<name>"` | Ollama with the model ([`ollama-setup.md`](ollama-setup.md)) |

Without a PostgreSQL test database the database tests, including every acceptance test, are
**skipped**, not failed; the result line shows how many. To run them locally, point the `DB_*`
variables of [`backend/README.md`](../backend/README.md) at a throwaway database, load
`backend/tests/sql/supabase_auth_stub.sql`, run `alembic upgrade head`, and set
`AGRC_COMMITTING_DB_TESTS=1` so the one test that commits data runs too. Never point the tests at
the shared Supabase project or the Beta database.

### What CI checks

GitHub Actions (`.github/workflows/ci.yml`) runs two jobs on every pull request and on every push
to `main`. Both are required to merge: `main` is protected, needs one approving review, and the
branch must be up to date with `main`.

| Job | Steps |
|---|---|
| Backend tests | PostgreSQL 16 service, Ruff, Supabase auth stub, `alembic upgrade head`, `alembic check`, all tests with coverage; the job fails below 85% coverage of `app/` (`backend/.coveragerc`) |
| Frontend tests and build | `npm ci`, ESLint, Prettier check of the changed files, Vitest, production build |

Two more workflows run as separate checks, outside the two required ones: Gitleaks scans the Git
history for secrets on every pull request and push to `main` (`secret-scan.yml`), and `npm audit` and
`pip-audit` check the dependencies when a dependency file changes and once a week
(`security-audit.yml`, [`testing/security-maintenance.md`](testing/security-maintenance.md)).

### What the suites cover

Counts from `main` on 13 December 2026 (after #176), run locally with the CI steps.

| Suite | Tests | Covers |
|---|---|---|
| Backend | 2180 passed and 1 expected failure, coverage 95% | API routes, services and the database: assessments, interview, evidence and links, answer proposals, contradictions, Microsoft 365 checks, expert review, reports, signing, exports, gaps, risk classification, remediation, maturity, passage matching, traces, organizations and login |
| of which agent | 226 (`tests/agent/`) | Graph steps, decision rules, combined answers, consistency rules, the interview flow with a fake model, model settings for Ollama and Gemini; the rules are also checked against the labelled answers in `evals/` |
| of which acceptance | 34 (`tests/acceptance/`) | HU-02/HU-03, HU-04, HU-12, HU-13, HU-17, HU-18 and HU-25, one test per acceptance criterion ([list](testing/acceptance-tests.md)) |
| Frontend | 583 in 44 files | The screens and their API calls: landing and sign-in, assessments, interview, evidence upload, expert review (trace, evidence, proposed passages, contradictions), report, gaps, signatures and exports, organizations and invitations, navigation by role |

The expected failure is a known miss of passage matching, kept as a strict `xfail` in
`tests/test_spanish_documents.py`: the passage names none of the control's terms.

Least covered backend modules: the command-line tool (`app/cli.py`) 42%, the interview endpoints
71%, Supabase token verification (`app/security/supabase.py`) 74%, the organization endpoints 75%,
the auth endpoints 77% and the current-user dependency (`app/security/auth.py`) 79%. 72 modules are
fully covered.

The frontend has no coverage gate. The real model is never called in CI: the agent tests use a fake
model, and the model's accuracy and latency are measured separately with the benchmark script.

## 11. Known limitations and unfinished functionality

- **Response time.** The non-functional requirement is at most 10 s per interview turn. With the
  local model it is not met: in the benchmark on the Beta VM (Tesla M10) on 6 December 2026,
  `llama3.1:8b` took 16.9 s per turn at the median and 36.6 s at p95, and every turn was over 10 s.
  `gemini-3.5-flash` met it in the same benchmark (p95 4.7 s in English and 4.4 s in Spanish), and
  Aligo approved it for the Beta user tests, for synthetic data only
  ([`ollama-setup.md`](ollama-setup.md), [ADR 0005](decisions/0005-hosted-model-synthetic-data.md)).
  The proxy and nginx allow 120 s per request.
- **Knowledge base.** csf-0.3 covers the 22-subcategory scope Aligo approved (Q1) with 35 questions.
  Its module-to-subcategory mappings stay provisional until the reviewer Aligo named confirms them,
  and new assessments start with the 3-question demo version unless csf-0.3 is chosen. Its other
  limits are listed in [`knowledge-base/csf-0.3.md`](knowledge-base/csf-0.3.md#9-known-limitations).
- **Provisional rules.** The risk priorities and severities (HU-17) and the remediation templates
  (HU-18) are still marked provisional (`RULES_PROVISIONAL = True`). Aligo approved the
  classification rules with conditions (Q3): the PR.AA-03 MFA condition is applied (AGRC-278), and
  a consultant can change a gap's priority with a written reason, or confirm it, in each assessment
  (AGRC-276). Risks and recommendations have no confirmation of their own, and risks that Aligo has
  not rated are shown without a severity (AGRC-202). The rules' decisions are not stored as traces:
  each gap names the rule id and version and the result version it rests on, and only a
  consultant's priority review is a trace.
- **Passage matching.** Lexical only: a passage that describes a practice without naming any of its
  terms is not found. On Aligo's three Spanish test documents (Q8), 5 of the 13 expected
  subcategories got a proposed passage ([design](design/hu12-passage-matching.md)). Tables nested in
  a table cell and text in headers, footers and text boxes are not extracted, and files without page
  breaks (DOCX, TXT, CSV, XLSX, older PDFs) have no page, only a section and a character range.
- **Microsoft 365.** Four checks, for PR.AA-01, PR.AA-03 and PR.AA-05 only. In `graph` mode one
  tenant is configured, and only the organization linked to it (`MS365_ORGANIZATION_ID`) can read it. Connecting the deployed app to Aligo's test
  tenant is AGRC-159 ([`m365-tenant-setup.md`](m365-tenant-setup.md)). The checks are evidence and
  never set a control status.
- **Cynomi export.** It follows Aligo's draft v0 schema, which Aligo confirmed as the Sprint 7
  acceptance contract. The schema has no field for maturity, and importing the file into Cynomi
  itself was outside the agreed scope, so it has not been tried
  ([`cynomi-json-export.md`](cynomi-json-export.md)).
- **Report signing.** The certificate is a self-signed test certificate, trusted by hand in Acrobat,
  and no timestamp authority or long-term validation is configured
  ([`report-certificate-signing.md`](report-certificate-signing.md)).
- **Report language.** The PDF is in English or Spanish; the preview and the JSON export are in
  English only.
- **Synthetic data only.** Real organizational data stays blocked until the approvals in
  [ADR 0003](decisions/0003-interview-data-governance.md) are in place, and Gemini is refused for
  anything but synthetic data.
- **Backups.** The nightly dump covers the database, not the evidence files on the app VM; they are
  backed up by hand ([`runbook-vm.md`](runbook-vm.md#evidence-files)).
- **Deployment is manual.** CI does not deploy; changes reach the Beta by following the redeploy
  steps in [`deployment-vm.md`](deployment-vm.md).
- **Login depends on Supabase.** Sign-in needs the Supabase project to be reachable, through the
  nginx proxy on the Beta.
