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
The existing endpoint is therefore **not Cynomi-schema compatible**. This patch adds a
repeatable validator and makes that mismatch explicit; it does not silently change the
existing endpoint or claim that its output passes the draft schema.

Some required Cynomi fields cannot be safely derived from the current `ReportView`:

| Cynomi field | Current report data / limitation |
|---|---|
| `findings[].module` | Report results are grouped by NIST control, not interview module. |
| `issue`, `requirement`, `remediation`, `priority`, `risks` | Not present as separate fields in `FinalResult`. |
| `status` | Cynomi uses remediation progress; `control_status` in the current export describes assessment implementation. These meanings must not be conflated. |
| `framework_mapping[].justification` | Current report has the control code and title, but not a per-mapping justification or confidence. |
| `sources[]` | Current result evidence can be empty and is not equivalent to the required, non-empty provenance list for every finding. |
| `confidence` | Not included in the final report result. |
| `assessment.started_at` | Nullable in the current model; required as a date-time by this schema. |
| Maturity | The draft schema has `improvement_score_pct`, but no explicit current/target maturity fields. Aligo should confirm the intended representation. |

The next implementation step is an explicit Cynomi adapter once the team settles these
field mappings and the underlying report/evidence data is available. Keep the current
Agentic GRC JSON contract stable; a separate or versioned Cynomi export avoids breaking
consumers. Because the handover labels this schema a draft, confirm extensions and
enum semantics with Aligo before treating it as a final integration contract.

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
