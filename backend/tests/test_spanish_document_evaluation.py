"""Spanish document extraction and passage-matching evaluation examples."""

import csv
from pathlib import Path

import pytest
import yaml
from docx import Document
from openpyxl import Workbook
from reportlab.pdfgen import canvas

from app.api.v1.endpoints.evidence import extract_text
from app.services.passage_matching import match_text


BACKEND_DIR = Path(__file__).resolve().parents[1]
CASES_PATH = BACKEND_DIR / "evals" / "spanish_document_cases.yaml"


def _load_cases():
    return yaml.safe_load(CASES_PATH.read_text(encoding="utf-8"))["cases"]


def _write_case_file(case, directory):
    extension = ".docx" if case["format"].startswith("docx") else f".{case['format']}"
    path = directory / f"{case['id']}{extension}"

    if case["format"] == "txt":
        path.write_text(case["text"], encoding="utf-8")
    elif case["format"] == "pdf":
        document = canvas.Canvas(str(path))
        document.drawString(72, 720, case["text"])
        document.save()
    elif case["format"] in {"docx", "docx_table"}:
        document = Document()
        if case["format"] == "docx":
            document.add_paragraph(case["text"])
        else:
            cells = case["text"].split(" | ")
            table = document.add_table(rows=1, cols=len(cells))
            for cell, value in zip(table.rows[0].cells, cells):
                cell.text = value
        document.save(path)
    elif case["format"] == "xlsx":
        workbook = Workbook()
        sheet = workbook.active
        for line in case["text"].splitlines():
            sheet.append(line.split(" | "))
        workbook.save(path)
    elif case["format"] == "csv":
        with path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["Política", "Descripción"])
            writer.writerow(["Conservación", case["text"]])
    else:
        raise AssertionError(f"Unsupported evaluation format: {case['format']}")

    return path


@pytest.mark.parametrize("case", _load_cases(), ids=lambda case: case["id"])
def test_spanish_evaluation_examples_match_their_expected_controls(tmp_path, case):
    file_path = _write_case_file(case, tmp_path)
    extracted = extract_text(str(file_path), file_path.suffix)
    matches = match_text(extracted, ["PR.AA-01", "PR.AA-03", "PR.AA-05"])
    actual = sorted({match.control_code for match in matches})

    assert actual == sorted(case["expected_control_codes"]), case["id"]


def test_spanish_docx_checklist_table_is_extracted_and_searchable(tmp_path):
    document = Document()
    document.add_paragraph("Procedimiento de baja de usuarios")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Responsable"
    table.cell(0, 1).text = "Acción"
    row = table.add_row().cells
    row[0].text = "Recursos Humanos"
    row[1].text = "Notificar a TI para revocar el acceso y deshabilitar la cuenta."
    file_path = tmp_path / "procedimiento_es.docx"
    document.save(file_path)

    extracted = extract_text(str(file_path), ".docx")
    matches = match_text(extracted, ["PR.AA-01", "PR.AA-03", "PR.AA-05"])

    assert "Recursos Humanos" in extracted
    assert "deshabilitar la cuenta" in extracted
    assert any(match.control_code == "PR.AA-01" for match in matches)


@pytest.mark.parametrize("file_format", ["txt", "pdf", "docx", "csv", "xlsx"])
def test_spanish_extraction_preserves_original_characters(tmp_path, file_format):
    original = (
        "Autenticaci\u00f3n, revisi\u00f3n, contrase\u00f1a, "
        "configuraci\u00f3n y protecci\u00f3n."
    )
    case = {
        "id": "spanish_unicode",
        "format": file_format,
        "text": original,
    }

    file_path = _write_case_file(case, tmp_path)
    extracted = extract_text(str(file_path), file_path.suffix)

    assert original in extracted
