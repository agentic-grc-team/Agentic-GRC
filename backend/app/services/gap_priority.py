"""A consultant changes or confirms the priority of a gap (AGRC-276).

Aligo, 7 December 2026 (Q3): "The consultant may change a priority within an assessment, with a
written reason kept in the trace. Severity cannot be edited. Priorities, risks and recommendations
stay marked as provisional until a consultant confirms them in each assessment."

Only administrators and consultants of the organization can review a priority. The request
carries only the priority and the reason: the risks and their severities always come from the
rule. Choosing the rule's own priority confirms it; any other priority changes it and needs a
reason. Each review is a finding_generated trace by the consultant, which is also the record the
gap list, the report, the roadmap and the exports read (app/services/reports/source.py), so the
history of every change stays in the trace.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Assessment, User
from app.schemas.decision_trace import DecisionTrace
from app.schemas.gaps import Gap, GapPriorityReviewRequest
from app.schemas.report import ReportInput
from app.security.expert_reviews import require_expert_review_access
from app.services.decision_traces import record_trace
from app.services.gaps import build_gap_list
from app.services.reports.source import PRIORITY_REVIEW_KIND, ReportDataSource


def _rule_priority(gap: Gap) -> str:
    """The rule's priority of a gap: the reviewed one, or the gap's own when nobody reviewed it."""
    return gap.priority_review.rule_priority if gap.priority_review else gap.priority


def review_gap_priority(
    db: Session,
    source: ReportDataSource,
    organization_id: UUID,
    assessment_id: UUID,
    control_code: str,
    request: GapPriorityReviewRequest,
    user: User,
) -> Gap:
    # Checked first, so a representative or a non-member learns nothing about the gaps.
    require_expert_review_access(db, organization_id, user)
    data: ReportInput | None = source.load(db, organization_id, assessment_id)
    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found.")
    if data.is_demo_data:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The demo report's priorities cannot be changed.",
        )

    gap_list = build_gap_list(data, datetime.now(timezone.utc))
    gap = next((item for item in gap_list.gaps if item.control_code == control_code), None)
    if gap is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This control has no gap in the assessment's reviewed results.",
        )
    if not gap.classified or gap.priority is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This gap has no rule priority, so there is nothing to change or confirm.",
        )

    rule_priority = _rule_priority(gap)
    action = "confirmed" if request.priority == rule_priority else "changed"
    if action == "changed" and request.reason is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A written reason is required to change a priority.",
        )

    assessment = db.scalar(
        select(Assessment).where(
            Assessment.organization_id == organization_id, Assessment.id == assessment_id
        )
    )
    record_trace(
        db,
        DecisionTrace(
            organization_id=organization_id,
            assessment_id=assessment_id,
            decision_type="finding_generated",
            control_ids=[control_code],
            actor_type="aligo_consultant",
            actor_user_id=user.id,
            kb_version=assessment.kb_version,
            output={
                "kind": PRIORITY_REVIEW_KIND,
                "action": action,
                "rule_priority": rule_priority,
                "priority": request.priority,
                "previous_priority": gap.priority,
                "reason": request.reason,
                "result_version": gap.result_version,
                # The risks stay the rule's; recorded so the trace shows what the priority covered.
                "risks": [{"name": risk.name, "severity": risk.severity} for risk in gap.risks],
            },
            rationale=(
                request.reason
                or f"The consultant confirmed the rule's priority {rule_priority} for {control_code}."
            ),
        ),
    )
    db.commit()

    refreshed = source.load(db, organization_id, assessment_id)
    updated = build_gap_list(refreshed, datetime.now(timezone.utc))
    return next(item for item in updated.gaps if item.control_code == control_code)
