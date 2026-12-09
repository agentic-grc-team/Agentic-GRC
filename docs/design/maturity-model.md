# Maturity model (AGRC-190 to AGRC-193)

Status: **provisional**. The model version is `rule:maturity-0.1`. The scale comes from Aligo, but the derivation rules and the default target are team assumptions until Aligo confirms them.

## Scale

Aligo's five levels come from the handover: `01_nist_csf_template/README.md` and `06_classification/classification_guide.md` §7. They are an industry convention. **NIST does not define per-subcategory maturity**, and CSF Tiers are a different concept. The report says this next to every maturity figure.

| Level | Name | Source |
|---|---|---|
| 0 | Not performed | **Provisional extension**: there is no level for a practice that does not exist |
| 1 | Performed | Aligo |
| 2 | Documented | Aligo |
| 3 | Managed | Aligo |
| 4 | Quantitatively Managed | Aligo |
| 5 | Optimizing | Aligo |

Control status and maturity remain separate scales and separate columns, as ADR 0001 and the trace schema say. A level uses the reviewed status *and* the evidence. The status alone never sets a level.

## Current maturity

These rules are provisional. They are implemented in `app/services/maturity.py`.

1. **Only final reviewed results count.** A final result is an accepted agent result or a consultant version, the same as for the compliance figure.
2. **A level set by a consultant always wins** (`control_results.maturity_current`).
3. Otherwise the level climbs only as far as the evidence supports:

| Level | Needs |
|---|---|
| 0 Not performed | The final status is *Not implemented* |
| 1 Performed | *Implemented* or *Partially implemented*. Partial never goes higher, because the practice does not cover the scope. |
| 2 Documented | *Implemented*, and a document of the organization supports it: an HU-13 document answer the representative **confirmed or corrected**, an HU-12 passage from a file **attached to that subcategory**, or a linked file a consultant verified. Negated passages never count. An unconfirmed match from an unattached file does not count: a lexical hit like "we plan to introduce MFA next year" must not make a control Documented in the client report. |
| 3 Managed | *Documented*, plus all of these: the practice is verified independently (a passing Microsoft 365 check, or a linked file a consultant **verified** in expert review), no evidence is pending, and the HU-14 detector found no contradiction. Linking a file never counts as verification, whoever linked it: linking attaches a file, it does not verify it. |
| 4–5 | Only set by a consultant. They need measurement and continuous-improvement evidence that the assessment does not collect. |

4. Each level comes with its reasons, step by step, and the trace references of the evidence used.
5. A contradiction or pending evidence also sets `requires_review`.

## Target maturity

- The target is the consultant's target on the final result (`control_results.maturity_target`).
- If the consultant didn't set one, the **provisional default is 3 Managed** (`DEFAULT_TARGET_LEVEL`), marked `provisional_default`. Aligo should confirm the target-setting rule, for example per sector, per profile priority or per subcategory.

## Gap

The gap is `max(target − current, 0)`, over subcategories that have a level.

## Subcategories without a level

| State | When | Level | In the averages |
|---|---|---|---|
| `not_applicable` | Final exclusion | None | No |
| `insufficient_information` | Final result *Not assessed*, with no consultant level | None | No |
| `pending_review` | No final result yet | None | No |

So missing information never looks like a low score. The model doesn't depend on the number of subcategories in scope: it works on whatever the assessment has. The csf-0.3 MVP has 22.

## Setting levels in expert review

When a consultant **modifies** a result in expert review, they can set the current and the target level (1–5) on the new consultant version. The `human_review` trace records both levels.

When a consultant **accepts** a result (AGRC-270), they can also set either level. The agent version stays unchanged: the levels are stored on the review (`control_result_reviews.maturity_current` / `maturity_target`, migration 0022) and recorded in the `human_review` trace output. The report uses them as the consultant's levels (basis `consultant`). A level left on the default keeps the rule or the default target.

- The editor starts from the reviewed version's levels and only sends the ones the consultant changes. A level the request leaves out keeps the reviewed version's value.
- Choosing "Derive by rule" or "Default target" over a saved level sends `null`, which clears it, so the rule or the default target applies again.
- Any level is allowed with any status: the consultant decides. The editor warns when a *Not implemented* result gets level 2 or higher, and asks for the reason in the review comment.
- A not applicable result has no maturity.
- Level 0 is never stored. The database scale is 1–5, and 0 only comes from the rule.

## Verifying linked files (AGRC-269)

In expert review, a consultant or administrator can **verify** a file linked to the control after reading it, with an optional note (up to 500 characters). The link keeps who verified it and when (migration 0023). The evidence items report it as `expert_verified`, the report shows "Verified by Aligo" instead of "Not yet verified by Aligo" (export version 1.6), and the rule counts it as documenting and verifying the practice. A verification can be withdrawn. Both actions are `evidence_validated` traces, so the history stays even after a withdrawal. Unlinking the file removes its verification. Verifying is not possible once the assessment is completed. A verified file is also the requested evidence received: when the agent's result asked for evidence (`evidence_pending`), a file linked to the control and verified by a consultant closes that request in the report, so an accepted result can reach 3 Managed. A linked file nobody verified does not close it.

## Where it shows

- `ReportView.maturity` in the preview, `report.maturity` in the JSON export (export version **1.4**), and section **"8. Maturity (provisional)"** in the PDF. The comparison section is now 9.
- Each subcategory has: current, target and gap with labels, the basis (consultant or rule) and the target basis, `requires_review`, the reasons and the references. The summary has counts per state, the averages over assessed subcategories, the number below target, and the averages per CSF function.

## Posture dashboard (AGRC-271)

- The report preview has a **Security posture (provisional)** section with two charts. The first shows the average current vs target maturity per CSF function, from `maturity.by_function`, with the same numbers in a table next to it. The second shows compliance and the maturity averages across the organization's earlier completed assessments (up to 5) and the current one.
- The trend comes from `GET {assessment}/posture-trend`, with the same access as the report. Each point is read from that assessment's own report view, so nothing new is stored. A figure that is unavailable is shown as "Not available", never as 0.
- The PDF shows the per-function chart and table in section 8, labelled "provisional, not a NIST rating".

## Known limitations

- "Documented" still relies on a person: the representative confirming a document answer, or a member attaching the file to the subcategory. Nobody checks that the document is a formal, approved and current policy. The evidence rubric says approval and currency matter, and the system can't check either.
- Independent verification is a passing Microsoft 365 check (three checks so far) or a linked file a consultant verified. Verification applies to a whole linked file; a passage or an interview answer cannot be verified on its own yet.
- Findings that explain the gap (classification guide §7) are not linked yet.
