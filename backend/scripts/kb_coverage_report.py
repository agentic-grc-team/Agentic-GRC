"""Questionnaire coverage and traceability report of a knowledge base (AGRC-181).

Run from the backend directory:
    python scripts/kb_coverage_report.py csf-0.3
    python scripts/kb_coverage_report.py csf-0.3 --write ../docs/knowledge-base/csf-0.3-coverage.md

Without --write it prints the report as Markdown. With --write it replaces the generated part of
that document (between its markers), so the document follows the question file. The exit code is 1
when the report has errors (a subcategory in scope not assessed properly), otherwise 0.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.kb_coverage import coverage_report, render_markdown, replace_generated_part  # noqa: E402
from app.services.knowledge_bases import KB_FILES, load_knowledge_base  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("kb_version", choices=list(KB_FILES))
    parser.add_argument("--write", type=Path, help="document whose generated part is replaced")
    args = parser.parse_args(argv)

    report = coverage_report(load_knowledge_base(args.kb_version))
    markdown = render_markdown(report)
    if args.write:
        document = args.write.read_text(encoding="utf-8")
        args.write.write_text(replace_generated_part(document, markdown), encoding="utf-8")
        print(f"Updated {args.write}: {len(report.errors)} errors, "
              f"{len(report.findings) - len(report.errors)} findings to review.")
    else:
        sys.stdout.write(markdown)
    return 1 if report.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
