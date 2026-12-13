# Cynomi assessment export: contract check

The Aligo handover supplies `backend/schemas/cynomi/assessment_export_schema_v0.json`,
a Draft 2020-12 **draft v0** schema intended as a starting point for discussion. The
sample payload in `backend/evals/cynomi_assessment_export_valid.json` is synthetic and
exists only to exercise the schema validator.

Run the validator from `backend/`:

```bash
python scripts/validate_cynomi_export.py path/to/export.json
```

Exit code `0` means the file matches the schema, `1` means schema errors were found,
and `2` means the input or schema could not be loaded. Date-time format checks are
enabled.

## Current compatibility result

The existing `GET .../report.json` endpoint exports the Agentic GRC `ReportExport`
contract (`export_format`, `export_version`, and `report`). The handover schema instead
requires root fields `schema_version`, `organization`, `assessment`, and `findings`.
The report endpoint is therefore **not Cynomi-schema compatible**, by design.
The report export stays as it is. The Cynomi-shaped export is a separate endpoint (AGRC-205).

## The Cynomi export (AGRC-205)

`GET /api/v1/organizations/{organization_id}/assessments/{assessment_id}/export/cynomi.json`
(`backend/app/services/cynomi_export.py`). Administrators and consultants of the organization, and
platform administrators, can download it; representatives get 403 and non-members 404. A draft
assessment is refused with 409. Like the report, it uses only final reviewed results, so the two
never disagree. Its tests validate every export against the schema above.

**One finding per in-scope control with a final result**, as in Aligo's exports, where fulfilled
tasks are findings too. Cynomi's `status` is remediation progress, not the control status:

| Control status | `status` | Why |
|---|---|---|
| Not implemented | `Not started` | |
| Partially implemented | `Not started` | The platform does not track remediation, so the remaining work has not started as far as we know. `In progress` would mix the control's state with remediation progress. |
| Implemented | `Fulfilled` | |
| Not applicable | `Not applicable` | It keeps the files linked to the control, marked when they were linked after the review, as in the report. |
| Not assessed, or no final result yet | not a finding | Cynomi has no status for "we could not determine this", and Aligo asks not to mix it with non-compliance. Listed in `extensions.x_agentic_grc.not_assessed` and `extensions.x_agentic_grc.pending`. |

Where each field comes from:

| Cynomi field | Source |
|---|---|
| `organization.name`, `sector` | The organization. `size_employees` and `country` are left out: the size is stored as a range and the country is not stored. |
| `assessment.*` | The assessment. `started_at` falls back to its creation time; `participants` is not exported yet. |
| `findings[].id` | `<assessment id>/<control code>`, stable across exports. |
| `module` | The module of the control's main knowledge-base question (the question its HU-18 template answers). |
| `statement`, `issue`, `requirement`, `remediation.task`, `description`, `how_to`, `dependency` | The HU-18 template of the control. A partially implemented control gets the steps that start from what exists. When an Aligo condition changes the gap (see `priority`), the template of that condition, as in the gap list. |
| `priority`, `risks` | The HU-17 rule of the control, for every status, because priority does not depend on status. Aligo's conditions on the rules are applied as in the gap list (AGRC-278): a PR.AA-03 gap of an accepted agent result is Medium when the interview shows MFA for administrators (IAM-01 implemented) and the gap in the staff answer (RAC-01), with no other gap behind it; its recommendation is then MFA for all staff. A consultant's version keeps the rule's priority. A risk without a severity from Aligo is exported without `severity`. |
| `framework_mapping` | The control, with the justification and confidence of its main question's mapping. |
| `sources` | The sources of the agent decision behind the result (for a consultant version, the decision the consultant reviewed), and the files linked to the control before the review. Interview answers are cited by reference only, without their text (ADR 0003). |
| `confidence` | The agent's confidence for an accepted agent result; 1.0 for a consultant version, because a person set the status. |
| `review` | `accepted` or `modified`, with the consultant's comment. |
| `requires_human_review` | The agent's original review flag, retained after a consultant accepts or modifies the result. Evidence still awaiting validation is recorded separately in `extensions.x_agentic_grc.evidence_pending_by_finding`. |
| `evidence` | Only what is known: `documented_absence` when the organization stated in the interview that the practice is not in place (the agent decision behind the result read it from an answer and also concluded not implemented; a consultant who sets not implemented against a different agent decision is making a judgment, so no evidence state is given), and `not_requested` when the interview asked for no evidence and no file was linked. A linked file a consultant verified in expert review (AGRC-269) is `provided_sufficient`, validated by `aligo_consultant`, when the control is implemented or partially implemented. A file nobody verified is never given a verdict: it is a source, and it is listed in `extensions.x_agentic_grc.unverified_evidence` as `not_verified`. A verified file of a control with another status stays in that list, marked `verified`, since "sufficient" would contradict the result. |
| `contradictions` | The HU-14 contradictions of the control, with both references. |
| `remediation.estimated_effort_hours`, `solutions`, `improvement_score_pct` | Left out. No values exist, and none are invented. |

`extensions.x_agentic_grc` is an extension block: the export version, the rule versions and
whether they are provisional, the status mapping, the original control status of every finding
(`control_status_by_finding`, so partially and not implemented stay apart), evidence pending for
every finding (`evidence_pending_by_finding`), the Aligo conditions
that changed a finding's priority, with the reason (`aligo_conditions`), the findings whose subcategory is only partially assessed, with what was left out (`partially_assessed`, AGRC-277), the controls that are pending, not assessed or
could not be exported (with the reason), the unverified files, and the schema fields that are left
out. Aligo approved additional fields under `extensions` for the Sprint 7 acceptance contract.

The schema accepts an export with no findings, so a valid file is not necessarily complete. The
tests also check the export's own rules: every final result is a finding or is listed with a
reason, every finding has at least one source, and no interview answer is quoted.

Aligo confirmed this schema as the Sprint 7 acceptance contract and allowed additional data under
`extensions`. The schema has no field for current and target maturity; import into Cynomi itself is
outside the agreed acceptance scope.

## Validation scope

The draft schema validates the syntax of NIST CSF subcategory identifiers,
not their membership in the official NIST CSF 2.0 catalog. Semantic validation
against the authoritative catalog and the selected assessment scope should
be handled separately by the export adapter.

## Adapter follow-up

Schema validation alone does not establish a complete export: even
`"findings": []` passes this draft schema. The adapter must check that
expected gaps have findings and that each finding has usable sources.

Relevant data exists outside `ReportView`: HU-17 supplies gap priorities
and risks; HU-18 supplies remediation; the knowledge base supplies mapping
justification and confidence; traces and #106 supply source references;
#117 supplies contradictions; and #118 supplies maturity. The adapter
must join and validate these inputs rather than infer missing values.


### AGRC-251 E2E corrections

Combined interview traces list sources for the whole control without attributing each source to
its question. They therefore do not establish `documented_absence` for a particular evidence
requirement. The export retains those sources and the reviewed control status, but omits the
absence verdict. Single-question not-implemented traces retain their existing absence mapping.
This also applies when a consultant keeps the aggregate not-implemented status.

Remediation rules 0.4 select recommendations independently of the priority condition. For an
accepted agent PR.AA-03 result with implemented administrator MFA, an assessed password-standard
gap gets a password recommendation. An additional staff MFA gap adds staff remote/cloud MFA
steps. The same selector feeds the report gap list and the Cynomi finding. Priorities, risk
severities, implementation statuses, and consultant-version classification rules are unchanged.
Verified administrator MFA evidence keeps its administrator MFA requirement even when the
recommendation targets password standards. The new fixed recommendation text has Spanish entries.
