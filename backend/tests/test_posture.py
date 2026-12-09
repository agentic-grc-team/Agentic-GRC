"""AGRC-271: posture by CSF function and the trend across assessments, from the report's own numbers."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.services.reports.builder import build_report_view
from app.services.reports.pdf import _function_chart, render_report_pdf
from app.services.reports.posture import MAX_EARLIER, build_posture_trend, trend_point
from tests.test_report_comparison import (
    BASE,
    PREVIOUS_ID,
    _current_input,
    _previous_input,
    two_assessments,
)
from tests.test_report_compliance import _final
from tests.test_reports import (
    FIXED_DT,
    KNOWN_ASSESSMENT_ID,
    NON_MEMBER_ORG_ID,
    client,
    extract_pdf_text,
    isolate_dependency_overrides,
    make_test_report_input,
)


def view_of(*controls, completed_at=None, title="Assessment"):
    data = make_test_report_input(controls=list(controls))
    data.assessment = data.assessment.model_copy(
        update={"id": uuid4(), "title": title, "status": "completed", "completed_at": completed_at or FIXED_DT}
    )
    return build_report_view(data, FIXED_DT)


def test_a_point_uses_the_report_figures():
    view = view_of(_final("PR.AA-01", "implemented"), _final("PR.AA-02", "not_implemented"))

    point = trend_point(view, is_current=True)

    assert point.compliance_pct == view.summary.compliance.value_pct == 50.0
    assert point.average_current == view.maturity.average_current
    assert point.average_target == view.maturity.average_target
    assert point.assessed == view.maturity.assessed == 2
    assert point.is_current is True


def test_an_unavailable_figure_is_none_not_zero():
    point = trend_point(view_of(_final("PR.AA-01", "not_applicable")), is_current=False)

    assert point.compliance_pct is None
    assert point.average_current is None
    assert point.assessed == 0


def test_the_trend_is_oldest_first_with_the_current_assessment_last():
    current = view_of(_final("PR.AA-01", "implemented"), title="Now")
    earlier = {
        index: view_of(
            _final("PR.AA-01", "not_implemented"),
            completed_at=FIXED_DT - timedelta(days=30 * index),
            title=f"Earlier {index}",
        )
        for index in range(1, MAX_EARLIER + 3)
    }
    ids = list(earlier)  # most recent first, as the candidates are listed
    views = {index: earlier[index] for index in ids}
    views[2] = None  # an assessment that cannot be read is skipped

    trend = build_posture_trend(uuid4(), current, ids, lambda index: views[index])

    titles = [point.title for point in trend.points]
    assert titles == ["Earlier 5", "Earlier 4", "Earlier 3", "Earlier 1", "Now"]
    assert [point.is_current for point in trend.points] == [False] * 4 + [True]
    assert "NIST does not define maturity levels" in trend.disclaimer


def test_no_earlier_assessment_gives_only_the_current_point():
    trend = build_posture_trend(uuid4(), view_of(_final("PR.AA-01", "implemented")), [], lambda _: None)
    assert [point.is_current for point in trend.points] == [True]


def test_the_api_trend_matches_each_report(two_assessments):
    response = client.get(f"{BASE}/posture-trend")
    assert response.status_code == 200
    points = response.json()["points"]

    assert [point["assessment_id"] for point in points] == [str(PREVIOUS_ID), str(KNOWN_ASSESSMENT_ID)]
    previous = build_report_view(_previous_input(), FIXED_DT)
    current = build_report_view(_current_input(), FIXED_DT)
    assert points[0]["compliance_pct"] == previous.summary.compliance.value_pct
    assert points[1]["compliance_pct"] == current.summary.compliance.value_pct
    assert points[1]["average_current"] == current.maturity.average_current


def test_the_api_trend_is_not_found_for_another_organization(two_assessments):
    response = client.get(
        f"/api/v1/organizations/{NON_MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/posture-trend"
    )
    assert response.status_code == 404
    assert two_assessments == []


def test_the_pdf_chart_is_drawn_from_the_per_function_averages():
    view = view_of(
        _final("GV.OC-01", "implemented"),
        _final("PR.AA-01", "partially_implemented"),
        _final("PR.AA-02", "not_implemented"),
    )
    by_function = view.maturity.by_function
    assert [row.function for row in by_function] == ["GV", "PR"]
    assert [row.average_current for row in by_function] == [1.0, 0.5]

    [chart] = [item for item in _function_chart(by_function).contents if hasattr(item, "data")]
    assert chart.data == [[1.0, 0.5], [row.average_target for row in by_function]]
    assert list(chart.categoryAxis.categoryNames) == ["Govern", "Protect"]

    text = extract_pdf_text(render_report_pdf(view))
    assert "Posture by CSF function" in text


def test_the_pdf_has_no_posture_chart_without_assessed_subcategories():
    view = view_of(_final("PR.AA-01", "not_applicable"))
    assert view.maturity.by_function == []

    assert "Posture by CSF function" not in extract_pdf_text(render_report_pdf(view))
