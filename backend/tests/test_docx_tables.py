"""AGRC-273: text inside DOCX tables is matched row by row, with its section and exact locators."""

from docx import Document

from app.api.v1.endpoints.evidence import extract_text
from app.services.answer_proposals import MIN_PROPOSAL_CONFIDENCE, proposal_text
from app.services.passage_matching import match_text, split_passages


def save(document, tmp_path, name):
    path = tmp_path / name
    document.save(path)
    return extract_text(str(path), ".docx")


def spanish_mfa_matrix(tmp_path):
    document = Document()
    document.add_heading("Autenticación multifactor", level=1)
    table = document.add_table(rows=3, cols=2)
    for row, (account, rule) in zip(
        table.rows,
        [
            ("Cuenta", "Requisito"),
            ("Administradores", "Obligatorio con llave de seguridad"),
            ("Usuarios", "Recomendado"),
        ],
    ):
        row.cells[0].text = account
        row.cells[1].text = rule
    return save(document, tmp_path, "matriz_es.docx")


def test_every_row_is_a_passage_under_the_heading_above_the_table(tmp_path):
    extracted = spanish_mfa_matrix(tmp_path)

    assert extracted.split("\n\n") == [
        "Autenticación multifactor:",
        "Cuenta | Requisito",
        "Administradores | Obligatorio con llave de seguridad",
        "Usuarios | Recomendado",
    ]
    passages = split_passages(extracted)
    assert [passage.text for passage in passages] == [
        "Cuenta | Requisito",
        "Administradores | Obligatorio con llave de seguridad",
        "Usuarios | Recomendado",
    ]
    assert {passage.section for passage in passages} == {"Autenticación multifactor"}


def test_a_spanish_table_row_is_matched_with_exact_locators_and_can_be_proposed(tmp_path):
    extracted = spanish_mfa_matrix(tmp_path)

    [match] = match_text(extracted, ["PR.AA-03"])

    row = "Administradores | Obligatorio con llave de seguridad"
    assert match.excerpt == row
    assert extracted[match.passage.char_start:match.passage.char_end] == row
    assert match.passage.section == "Autenticación multifactor"
    # The heading's core term and the row's own supporting terms: enough for an HU-13 proposal.
    assert match.confidence >= MIN_PROPOSAL_CONFIDENCE
    assert row in proposal_text("matriz_es.docx", match.passage.page, match.excerpt)


def test_a_numbered_english_raci_row_is_content_not_a_heading(tmp_path):
    document = Document()
    document.add_heading("Access management", level=2)
    table = document.add_table(rows=3, cols=3)
    rows = [
        ("#", "Owner", "Activity"),
        ("1", "IT Security", "Quarterly user access review of every system"),
        ("2", "HR", "Send the list of leavers every Friday"),
    ]
    for row, values in zip(table.rows, rows):
        for cell, value in zip(row.cells, values):
            cell.text = value
    extracted = save(document, tmp_path, "raci_en.docx")

    [match] = match_text(extracted, ["PR.AA-05"])

    row = "1 | IT Security | Quarterly user access review of every system"
    assert match.excerpt == row
    assert extracted[match.passage.char_start:match.passage.char_end] == row
    assert match.passage.section == "Access management"


def test_a_cell_with_several_paragraphs_stays_on_its_row(tmp_path):
    document = Document()
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Correo"
    cell = table.cell(0, 1)
    cell.text = "MFA obligatorio"
    cell.add_paragraph("Revisión trimestral")
    extracted = save(document, tmp_path, "celdas.docx")

    assert extracted == "Correo | MFA obligatorio / Revisión trimestral"


def test_a_long_heading_style_paragraph_is_left_as_text(tmp_path):
    document = Document()
    long_heading = (
        "Este procedimiento describe cómo se revisan los accesos de todos los usuarios de la "
        "empresa cada trimestre"
    )
    document.add_heading(long_heading, level=1)
    extracted = save(document, tmp_path, "largo.docx")

    assert extracted == long_heading
