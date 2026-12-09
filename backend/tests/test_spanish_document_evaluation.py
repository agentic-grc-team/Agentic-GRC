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


def test_docx_blank_paragraphs_keep_unrelated_passages_separate(tmp_path):
    document = Document()
    paragraphs = [
        "El acceso al parqueadero requiere el carnet de la empresa.",
        "Los administradores deben cambiar la contraseña cada 90 días.",
        "La empresa usa MFA en el correo.",
    ]
    for index, paragraph in enumerate(paragraphs):
        if index:
            document.add_paragraph()
        document.add_paragraph(paragraph)
    path = tmp_path / "separate_passages.docx"
    document.save(path)

    extracted = extract_text(str(path), ".docx")
    assert extracted == "\n\n".join(paragraphs)
    matches = match_text(extracted, ["PR.AA-03"])
    assert len(matches) == 1
    assert matches[0].excerpt == paragraphs[2]
    assert matches[0].confidence == 0.55


def test_docx_tables_preserve_body_order_and_passage_boundaries(tmp_path):
    document = Document()
    before = "Los administradores deben cambiar la contraseña."
    after = "Las copias de seguridad se conservan durante un año."
    document.add_paragraph(before)
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Correo corporativo"
    table.cell(0, 1).text = "MFA habilitado."
    document.add_paragraph(after)
    path = tmp_path / "body_order.docx"
    document.save(path)

    extracted = extract_text(str(path), ".docx")
    table_text = "Correo corporativo | MFA habilitado."
    assert extracted == f"{before}\n\n{table_text}\n\n{after}"
    matches = match_text(extracted, ["PR.AA-03"])
    assert len(matches) == 1
    assert matches[0].excerpt == table_text
    assert matches[0].confidence == 0.55


def test_docx_merged_cells_are_extracted_once_per_physical_cell(tmp_path):
    document = Document()
    table = document.add_table(rows=3, cols=3)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "Horizontal"
    table.cell(0, 2).text = "Repeated"
    table.cell(1, 0).merge(table.cell(2, 0)).text = "Vertical"
    table.cell(1, 1).text = "Repeated"
    table.cell(1, 2).text = "Middle"
    table.cell(2, 1).text = "Bottom"
    table.cell(2, 2).text = "Final"
    path = tmp_path / "merged_cells.docx"
    document.save(path)

    extracted = extract_text(str(path), ".docx")
    # AGRC-273: every row is a passage of its own, separated by a blank line.
    assert extracted.split("\n\n") == [
        "Horizontal | Repeated",
        "Vertical | Repeated | Middle",
        "Bottom | Final",
    ]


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
