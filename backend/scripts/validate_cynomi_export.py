"""Validate a JSON file against Aligo's draft Cynomi assessment export schema.

Run from the backend directory:
    python scripts/validate_cynomi_export.py path/to/export.json
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError


SCHEMA_PATH = (
    Path(__file__).resolve().parents[1]
    / "schemas"
    / "cynomi"
    / "assessment_export_schema_v0.json"
)


def load_schema(schema_path: Path = SCHEMA_PATH) -> dict[str, Any]:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return schema


def _format_path(path: list[Any]) -> str:
    formatted = "$"
    for part in path:
        if isinstance(part, int):
            formatted += f"[{part}]"
        elif isinstance(part, str) and part.isidentifier():
            formatted += f".{part}"
        else:
            formatted += f"[{json.dumps(part, ensure_ascii=False)}]"
    return formatted


def validate_payload(payload: Any, schema: dict[str, Any] | None = None) -> list[str]:
    """Return schema errors in stable path order; an empty list means valid."""
    active_schema = schema if schema is not None else load_schema()
    validator = Draft202012Validator(active_schema, format_checker=FormatChecker())
    errors = sorted(
        validator.iter_errors(payload),
        key=lambda error: (
            tuple(str(part) for part in error.absolute_path),
            error.message,
        ),
    )
    return [
        f"{_format_path(list(error.absolute_path))}: {error.message}"
        for error in errors
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("json_file", type=Path, help="JSON export file to validate")
    parser.add_argument(
        "--schema",
        type=Path,
        default=SCHEMA_PATH,
        help=f"Schema file (default: {SCHEMA_PATH})",
    )
    args = parser.parse_args(argv)

    try:
        payload = json.loads(args.json_file.read_text(encoding="utf-8"))
        schema = load_schema(args.schema)
    except (OSError, json.JSONDecodeError, SchemaError) as exc:
        print(f"Could not load input or schema: {exc}", file=sys.stderr)
        return 2

    errors = validate_payload(payload, schema)
    if errors:
        print(f"Invalid against {args.schema}:")
        for error in errors:
            print(f"- {error}")
        return 1

    print(f"Valid against {args.schema}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
