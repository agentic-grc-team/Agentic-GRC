"""Posture trend: compliance and average maturity across assessments (AGRC-271).

No new data: every point is read from that assessment's own report view, the same numbers its
report shows. Only the organization's earlier completed assessments are used (the comparison
candidates, HU-24), plus the current assessment.
"""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from app.schemas.posture import PostureTrend, PostureTrendPoint
from app.schemas.report import ReportView

MAX_EARLIER = 5


def trend_point(view: ReportView, *, is_current: bool) -> PostureTrendPoint:
    compliance = view.summary.compliance
    maturity = view.maturity
    return PostureTrendPoint(
        assessment_id=view.assessment.id,
        title=view.assessment.title,
        completed_at=view.assessment.completed_at,
        is_current=is_current,
        compliance_pct=compliance.value_pct if compliance is not None and compliance.available else None,
        average_current=maturity.average_current if maturity is not None else None,
        average_target=maturity.average_target if maturity is not None else None,
        assessed=maturity.assessed if maturity is not None else 0,
    )


def build_posture_trend(
    organization_id: UUID,
    current: ReportView,
    earlier_ids: list[UUID],
    load_view: Callable[[UUID], ReportView | None],
) -> PostureTrend:
    """`earlier_ids` are most recent first (as the comparison candidates are listed)."""
    earlier = []
    for assessment_id in earlier_ids[:MAX_EARLIER]:
        view = load_view(assessment_id)
        if view is not None:
            earlier.append(trend_point(view, is_current=False))
    earlier.sort(key=lambda point: point.completed_at.timestamp() if point.completed_at else float("-inf"))
    return PostureTrend(
        organization_id=organization_id,
        assessment_id=current.assessment.id,
        points=[*earlier, trend_point(current, is_current=True)],
    )
