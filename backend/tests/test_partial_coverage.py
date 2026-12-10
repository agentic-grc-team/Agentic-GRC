"""AGRC-277: subcategories a knowledge base assesses only in part are marked "Partially assessed"."""

import pytest

from app.schemas.report import ReportExport
from app.services.kb_coverage import coverage_report
from app.services.knowledge_bases import load_knowledge_base
from app.services.partial_coverage import PARTIAL_COVERAGE, PARTIALLY_ASSESSED_LABEL, partial_coverage
from app.services.reports.builder import build_report_view
from app.services.reports.pdf import render_report_pdf
from tests.test_report_compliance import _final
from tests.test_reports import FIXED_DT, extract_pdf_text, make_test_report_input

ONE_QUESTION = ("RS.MA-03", "RS.MA-04", "RS.MA-05", "RC.RP-02")


@pytest.mark.parametrize("kb_version", sorted(PARTIAL_COVERAGE))
def test_every_subcategory_that_rests_on_one_question_is_listed(kb_version):
    report = coverage_report(load_knowledge_base(kb_version))
    single = {finding.subject: finding for finding in report.findings if finding.check == "single_question"}

    assert set(PARTIAL_COVERAGE[kb_version]) == set(single)
    by_code = {item.code: item for item in report.subcategories}
    for code, partial in PARTIAL_COVERAGE[kb_version].items():
        assert partial.code == code
        assert partial.questions == tuple(question.code for question in by_code[code].questions)
        assert partial.covered and partial.left_out


def test_the_csf_0_3_entries_are_the_four_aligo_was_told_about():
    assert sorted(PARTIAL_COVERAGE["csf-0.3"]) == sorted(ONE_QUESTION)
    assert any("RTO/RPO" in item for item in PARTIAL_COVERAGE["csf-0.3"]["RC.RP-02"].left_out)


def test_only_a_status_that_claims_something_is_marked():
    assert partial_coverage("csf-0.3", "RS.MA-03", "implemented") is not None
    assert partial_coverage("csf-0.3", "RS.MA-03", "not_implemented") is not None
    assert partial_coverage("csf-0.3", "RS.MA-03", "not_assessed") is None
    assert partial_coverage("csf-0.3", "PR.AA-03", "implemented") is None
    assert partial_coverage("demo-0.2", "RS.MA-03", "implemented") is None


def view_for(kb_version="csf-0.3"):
    data = make_test_report_input(
        controls=[
            _final("RS.MA-03", "implemented"),
            _final("RC.RP-02", "partially_implemented"),
            _final("RS.MA-05", "not_assessed"),
            _final("PR.AA-03", "implemented"),
        ]
    )
    data.assessment = data.assessment.model_copy(update={"kb_version": kb_version})
    return build_report_view(data, FIXED_DT)


def test_the_report_marks_the_results_and_says_what_was_left_out():
    view = view_for()
    results = {result.code: result for result in view.results}

    marked = results["RS.MA-03"].partial_assessment
    assert marked.label == PARTIALLY_ASSESSED_LABEL
    assert marked.questions == ["INC-02"]
    assert "Ex3" in marked.left_out[0]
    assert results["RC.RP-02"].partial_assessment is not None
    # The status stays: the mark says what it rests on.
    assert results["RS.MA-03"].control_status == "implemented"
    assert results["RS.MA-05"].partial_assessment is None  # not assessed makes no claim
    assert results["PR.AA-03"].partial_assessment is None
    assert view.summary.partially_assessed == 2


def test_another_knowledge_base_version_is_not_marked():
    view = view_for("demo-0.2")
    assert all(result.partial_assessment is None for result in view.results)
    assert view.summary.partially_assessed == 0


def test_the_pdf_and_the_json_carry_the_mark():
    view = view_for()

    text = " ".join(extract_pdf_text(render_report_pdf(view)).split())
    # The detail block is a paragraph, so its text is not interleaved with other table columns.
    assert "Partially assessed. Based on INC-02, which covers:" in text
    assert "Left out:" in text
    assert "RTO/RPO" in text

    exported = ReportExport(report=view).model_dump(mode="json")
    assert exported["export_version"] == "1.7"
    results = {result["code"]: result for result in exported["report"]["results"]}
    assert results["RC.RP-02"]["partial_assessment"]["questions"] == ["BCM-03"]
    assert results["PR.AA-03"]["partial_assessment"] is None
