"""AGRC-275: the report PDF in English or Spanish, with the same data."""

import ast
import string
from pathlib import Path

import pytest

from app.schemas.maturity import MATURITY_DISCLAIMER, MATURITY_LEVELS
from app.schemas.report import (
    ASSESSMENT_STATUS_LABELS,
    COMPLIANCE_DEFINITION,
    LINKED_EVIDENCE_VERIFICATION_LABELS,
    PENDING_REASON_LABELS,
    STATUS_LABELS,
    TENANT_CHECK_OUTCOME_LABELS,
    TENANT_CHECK_TITLES,
)
from app.services import remediation, risk_classification, risk_plan
from app.services.partial_coverage import PARTIAL_COVERAGE, PARTIALLY_ASSESSED_LABEL
from app.services.reports import pdf
from app.services.reports.builder import build_report_view
from app.services.reports.i18n import report_language, translate, translate_text
from app.services.reports.i18n_es import ES, TEMPLATES_ES
from app.services.roadmap import EFFORT_BY_HORIZON, NO_RECOMMENDATION, PHASE_LABELS
from tests.test_gaps import NOW, consultant_version, report_input
from tests.test_report_compliance import _final
from tests.test_reports import FIXED_DT, extract_pdf_text, make_test_report_input

PDF_SOURCE = Path(pdf.__file__).read_text(encoding="utf-8")


def pdf_literals() -> set[str]:
    """Every literal passed to _t() in the PDF renderer."""
    found = set()
    for node in ast.walk(ast.parse(PDF_SOURCE)):
        if (
            isinstance(node, ast.Call)
            and getattr(node.func, "id", None) == "_t"
            and node.args
            and isinstance(node.args[0], ast.Constant)
        ):
            found.add(node.args[0].value)
    return found


def fixed_labels() -> set[str]:
    labels = {COMPLIANCE_DEFINITION, MATURITY_DISCLAIMER, PARTIALLY_ASSESSED_LABEL, NO_RECOMMENDATION}
    for mapping in (
        STATUS_LABELS,
        ASSESSMENT_STATUS_LABELS,
        PENDING_REASON_LABELS,
        TENANT_CHECK_OUTCOME_LABELS,
        TENANT_CHECK_TITLES,
        LINKED_EVIDENCE_VERIFICATION_LABELS,
        MATURITY_LEVELS,
        PHASE_LABELS,
        EFFORT_BY_HORIZON,
        pdf.CHANGE_LABELS,
        pdf.FUNCTION_NAMES,
    ):
        labels |= set(mapping.values())
    labels |= set(risk_classification.PRIORITY_ORDER) | set(risk_classification.RISK_SEVERITIES)
    labels |= set(risk_classification.SEVERITY_ORDER)
    labels |= set(remediation.TIME_HORIZONS) | set(remediation.DEPENDENCIES)
    labels |= set(risk_plan.LEVEL_LABELS.values()) | {risk_plan.NO_RISK_NAMED}  # AGRC-281
    return labels


def template_texts() -> set[str]:
    texts = set()
    templates = list(remediation.REMEDIATION_TEMPLATES.values()) + list(remediation.CONDITION_TEMPLATES.values())
    for template in templates:
        texts |= {template.task, template.task_description, *template.how_to, *template.partial_how_to}
        texts.add(template.issue)  # AGRC-281: the specific risk a recommendation mitigates
        texts |= set(template.evidence_to_close)
    return texts


def rule_reasons() -> set[str]:
    # The non-privileged MFA reason is filled in with question codes when it is used, so it has no
    # fixed text to translate; it falls back to English.
    return {rule.reason for rule in risk_classification.CONTROL_RULES.values()}


def partial_texts() -> set[str]:
    texts = set()
    for entries in PARTIAL_COVERAGE.values():
        for entry in entries.values():
            texts |= {entry.covered, *entry.left_out}
    return texts


@pytest.mark.parametrize(
    "group", [pdf_literals, fixed_labels, template_texts, rule_reasons, partial_texts], ids=lambda f: f.__name__
)
def test_every_fixed_string_has_a_spanish_translation(group):
    missing = sorted(text for text in group() if text not in ES or not ES[text].strip())
    assert missing == []


def test_translations_keep_the_placeholders():
    fields = string.Formatter()

    def names(text):
        return {name for _, name, _, _ in fields.parse(text) if name}

    assert [key for key, value in ES.items() if names(key) != names(value)] == []


def test_english_is_the_default_and_unknown_text_falls_back():
    assert translate("Implemented") == "Implemented"
    with report_language("es"):
        assert translate("Implemented") == "Implementado"
        assert translate("Page {number}", number=3) == "Página 3"
        assert translate("Free text from a consultant") == "Free text from a consultant"
    assert translate("Implemented") == "Implemented"
    with pytest.raises(ValueError):
        with report_language("fr"):
            pass


def test_the_non_privileged_mfa_reason_is_translated_with_its_values():
    # Review of #160: this rule reason is filled in with question codes and a status, so it is
    # matched against its English template instead of looked up as it is.
    assert risk_classification.NON_PRIVILEGED_MFA_REASON in TEMPLATES_ES
    english = risk_classification.NON_PRIVILEGED_MFA_REASON.format(
        privileged="IAM-01", staff="IAM-02", staff_status="partially implemented"
    )
    assert translate_text(english) == english
    with report_language("es"):
        spanish = translate_text(english)
        assert spanish.startswith("La brecha de MFA afecta solo a usuarios regulares")
        assert "(IAM-01: implementado)" in spanish
        assert "(IAM-02: parcialmente implementado)" in spanish
        assert spanish.endswith("la prioridad es Media.")
        assert translate_text("Implemented") == "Implementado"
        assert translate_text("Free text from a consultant") == "Free text from a consultant"


def test_a_changed_priority_rationale_is_translated_with_its_rule_reason():
    # AGRC-276 (#168): the consultant's reason stays as written; priorities and the rule's reason
    # are translated.
    rule_reason = risk_classification.CONTROL_RULES["PR.AA-03"].reason
    english = f"Changed by a consultant from High to Medium: Only two test accounts. Rule: {rule_reason}"
    with report_language("es"):
        spanish = translate_text(english)
    assert spanish == f"Cambiada por un consultor de Alta a Media: Only two test accounts. Regla: {ES[rule_reason]}"


def test_templates_keep_the_placeholders():
    fields = string.Formatter()

    def names(text):
        return {name for _, name, _, _ in fields.parse(text) if name}

    assert [key for key, value in TEMPLATES_ES.items() if names(key) != names(value)] == []


def test_priority_and_severity_names_agree_in_gender():
    # "prioridad" and "severidad" are feminine, and both use these labels.
    assert [ES[name] for name in ("Critical", "Extreme", "High", "Medium", "Low")] == [
        "Crítica",
        "Extrema",
        "Alta",
        "Media",
        "Baja",
    ]


def report_view():
    data = report_input(
        **{
            "PR.AA-03": [consultant_version("partially_implemented")],
            "RS.MA-03": [consultant_version("implemented")],
            "PR.AA-01": [consultant_version("implemented")],
        }
    )
    data.assessment = data.assessment.model_copy(update={"kb_version": "csf-0.3"})
    return data, build_report_view(data, NOW)


def test_both_languages_render_the_same_data():
    from app.services.gaps import build_gap_list

    data, view = report_view()
    before = view.model_dump()
    gaps = build_gap_list(data, NOW, view=view)

    english = " ".join(extract_pdf_text(pdf.render_report_pdf(view, gap_list=gaps)).split())
    spanish = " ".join(extract_pdf_text(pdf.render_report_pdf(view, gap_list=gaps, language="es")).split())

    assert view.model_dump() == before  # rendering never changes the data
    for value in ("PR.AA-03", "RS.MA-03", "PR.AA-01", "83.3"):
        assert value in english and value in spanish
    assert "NIST CSF 2.0 Assessment Report" in english
    assert "Informe de evaluación NIST CSF 2.0" in spanish
    for title in ("4. Resultados revisados", "8. Madurez (provisional)", "9. Brechas, riesgos y remediación"):
        assert title in spanish
    assert "Parcialmente implementado" in spanish
    assert "Recomendación:" in spanish
    assert "Evaluada parcialmente" in spanish
    for english_only in ("Reviewed results", "Gaps, risks and remediation", "Recommendation:", "Page 1"):
        assert english_only not in spanish


def test_free_text_and_nist_titles_stay_as_written():
    control = _final("PR.AA-01", "implemented")
    control.versions[0].explanation = "Accounts are reviewed every quarter by the IT lead."
    view = build_report_view(make_test_report_input(controls=[control]), FIXED_DT)

    spanish = " ".join(extract_pdf_text(pdf.render_report_pdf(view, language="es")).split())

    assert "Accounts are reviewed every quarter by the IT lead." in spanish
    assert view.results[0].title in spanish
