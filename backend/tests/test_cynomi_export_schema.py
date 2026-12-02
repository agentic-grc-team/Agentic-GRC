"""Contract checks for the draft Cynomi assessment export schema."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from app.schemas.report import REPORT_EXPORT_FORMAT, REPORT_EXPORT_VERSION
from scripts.validate_cynomi_export import load_schema, main, validate_payload


BACKEND_DIR = Path(__file__).resolve().parents[1]
SCHEMA_PATH = BACKEND_DIR / "schemas" / "cynomi" / "assessment_export_schema_v0.json"
VALID_FIXTURE_PATH = BACKEND_DIR / "evals" / "cynomi_assessment_export_valid.json"


def test_handover_schema_is_valid_draft_2020_12():
    schema = load_schema(SCHEMA_PATH)

    Draft202012Validator.check_schema(schema)


def test_example_export_matches_handover_schema():
    schema = load_schema(SCHEMA_PATH)
    payload = json.loads(VALID_FIXTURE_PATH.read_text(encoding="utf-8"))

    assert validate_payload(payload, schema) == []


def test_validator_reports_nested_paths_for_invalid_exports():
    schema = load_schema(SCHEMA_PATH)
    payload = json.loads(VALID_FIXTURE_PATH.read_text(encoding="utf-8"))
    del payload["findings"][0]["sources"]
    payload["assessment"]["scope_subcategories"] = ["PR.AA-INVALID"]

    errors = validate_payload(payload, schema)

    assert any("$.findings[0]" in error and "sources" in error for error in errors)
    assert any("scope_subcategories" in error for error in errors)


def test_validator_checks_rfc3339_date_time_format():
    schema = load_schema(SCHEMA_PATH)
    payload = json.loads(VALID_FIXTURE_PATH.read_text(encoding="utf-8"))
    payload["assessment"]["started_at"] = "yesterday"

    errors = validate_payload(payload, schema)

    assert any("started_at" in error and "date-time" in error for error in errors)


def test_existing_report_export_envelope_is_not_cynomi_schema_compatible():
    schema = load_schema(SCHEMA_PATH)
    current_export = {
        "export_format": REPORT_EXPORT_FORMAT,
        "export_version": REPORT_EXPORT_VERSION,
        "report": {"organization": {}, "assessment": {}, "results": []},
    }

    errors = validate_payload(current_export, schema)
    root_errors = " ".join(error for error in errors if error.startswith("$:"))

    assert "schema_version" in root_errors
    assert "organization" in root_errors
    assert "assessment" in root_errors
    assert "findings" in root_errors


def test_cli_exit_codes_and_error_order(tmp_path, capsys):
    valid = tmp_path / "valid.json"
    valid.write_text(VALID_FIXTURE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    assert main([str(valid)]) == 0
    assert "Valid against" in capsys.readouterr().out

    payload = json.loads(valid.read_text(encoding="utf-8"))
    del payload["organization"]
    del payload["assessment"]
    invalid = tmp_path / "invalid.json"
    invalid.write_text(json.dumps(payload), encoding="utf-8")
    assert main([str(invalid)]) == 1
    output = capsys.readouterr().out
    assert output.index("assessment") < output.index("organization")

    malformed = tmp_path / "malformed.json"
    malformed.write_text("{", encoding="utf-8")
    assert main([str(malformed)]) == 2
    assert "Could not load" in capsys.readouterr().err

    non_utf8 = tmp_path / "non_utf8.json"
    non_utf8.write_bytes(bytes([255]))
    assert main([str(non_utf8)]) == 2
    assert "Could not load" in capsys.readouterr().err
