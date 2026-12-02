# NIST CSF 2.0 Core: source of `core.csv`

`core.csv` is the canonical list of NIST CSF 2.0 Core outcomes used by Agentic GRC (AGRC-173):
6 functions, 22 categories and 106 subcategories (GV 31, ID 21, PR 22, DE 11, RS 13, RC 8).

## Source

- **File:** `CSF 2.0 Organizational Profile Template_v1.0.xlsx`, published by NIST. A copy ships with
  Aligo's handover in `04_policy_documents/nist_sp1353_halverston/`.
- **SHA-256:** `a76c3cbdad385ef85e7afb1feb9a3d9e10db6635fb534a6fd1c2615282c10ba8`
- **Sheet / columns:** `Current and Target Profile`, columns `CSF Outcome (Function, Category, or Subcategory)`
  and `CSF Outcome Description`, in the sheet's row order.

Function and category **names** (for example "Organizational Context") are not in that sheet. They come
from NIST CSWP 29, Appendix A, and match `CSF_FUNCTIONS` and `CSF_CATEGORIES` in
`app/services/assessment_scope.py`.

## How it was extracted

- One row per outcome, in the template's order (`sort_order` 1 to 134).
- `level` is `function`, `category` or `subcategory`, from the shape of the code.
- `parent_code` is the function for a category and the category for a subcategory.
- `description` is the template's text with runs of whitespace collapsed to one space
  (the PR.AA row has a double space in the original). No other wording changes.

## What is not included

- The three CSF 1.1 rows (`PR.IP-10` to `PR.IP-12`) and the ten `EX.*` rows of the third-party 119-row
  maturity workbook. They are not CSF 2.0 (see Aligo's `01_nist_csf_template/README.md` and ADR 0001).
- Implementation examples and informative references. They are in NIST's CSF 2.0 Reference Tool export
  and can be added later as extra columns without changing the codes.

## Updating

Replace `core.csv` with a new extraction, update this file, and run `python -m app.cli import-csf`.
The import is idempotent: unchanged rows are left alone and changed wording is updated in place.
