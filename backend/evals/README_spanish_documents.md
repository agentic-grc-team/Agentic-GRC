# Spanish document evaluation examples

`spanish_document_cases.yaml` is a small, synthetic evaluation set for the existing
deterministic document passage matcher. It covers accented and unaccented Spanish,
paragraphs, a checklist-style table, a spreadsheet-style row, and negative cases.

These cases evaluate whether a passage is topically relevant to an in-scope control. A
match does **not** show that the control is implemented: policy statements establish
intent, and evidence still needs consultant validation.

The client handover points to [INCIBE's SME security policy resources](https://www.incibe.es/empresas/herramientas/politicas)
as a genuine Spanish-language source corpus. The page does not state reuse terms, so the
original cases here are written from scratch and no source documents or copied passages
are included. If the team later adds downloaded source files for local evaluation, keep
them out of version control and record the source URL, document title, download date,
format, and checksum in the local evaluation notes.

## Evaluating real client documents

When Aligo provides representative Spanish-language documents:

1. Confirm permission to process and retain the supplied documents.
2. Store confidential originals outside version control.
3. Record the source, document format, date and SHA-256 checksum.
4. Define expected control associations before running the matcher.
5. Verify extracted text, Spanish characters, tables and source references.
6. Compare expected and actual matches, documenting false positives
   and false negatives.
7. Add anonymized or synthetic regression cases for discovered issues.
8. Run Spanish and English regression tests after any changes.

## Current limitations

- The committed evaluation corpus consists of synthetic examples.
- Current evaluation covers PR.AA-01, PR.AA-03 and PR.AA-05.
- Scanned PDFs requiring OCR are not covered.
- Complex layouts and real client documents require further validation.
- Passage matching identifies topical relevance, not compliance.
- LLM interpretation and answer-proposal quality require separate evaluation.
- Changes to extraction apply to newly processed documents; previously
  stored extracted text is not automatically regenerated.

## Regression results

Sprint 7 validation:

- Spanish evaluation: 15 passed.
- Related backend regression suite: 128 passed (15.10 seconds).
- Evidence API suite: 14 passed, including Spanish upload and provenance.
- Original Spanish characters preserved across TXT, PDF, DOCX, CSV and XLSX.
- Ruff lint: passed.
- Eight openpyxl deprecation warnings; no test failures.
- Python: 3.12.10.
- No LLM inference required for deterministic passage matching.

Related Jira issues: AGRC-208, AGRC-209 and AGRC-210.
