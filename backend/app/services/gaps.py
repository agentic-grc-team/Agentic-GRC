"""Gap list of an assessment, ordered by criticality (HU-17).

A gap is a control whose final result is partially or not implemented. The final result is
decided exactly as in the report (app/services/reports/builder.py): only results confirmed by a
consultant count, so the gap list and the report never disagree, and an unreviewed agent draft
is not a gap yet.

Each gap gets its priority and risks from the rule in risk_classification.py. A control without
a rule is listed as not classified instead of failing the whole list or getting an invented
priority. When the HU-16 gap findings exist, they can replace the control results as the input.

AGRC-276: a consultant can change the priority of a gap in this assessment, with a written reason,
or confirm the rule's priority. The review applies while the gap rests on the same result version
and the rule still gives the priority the consultant saw; the gaps are then ordered by the
consultant's priority. The risks and their severities always come from the rule.

HU-18: each classified gap also gets its remediation recommendation from remediation.py. A gap
that is not classified, or whose control has no template, is listed without one and flagged
for human review. The justification cites the reviewed result that showed the gap.
"""

from dataclasses import replace
from datetime import datetime

from app.schemas.gaps import Gap, GapList, GapRemediation, GapRisk
from app.schemas.report import FinalResult, GapPriorityReview, ReportInput, ReportView
from app.services import remediation
from app.services.remediation import RemediationRecommendation, recommend_for_gaps
from app.services.reports.builder import build_report_view
from app.services.risk_classification import (
    GAP_STATUS_ORDER,
    RULE_ID,
    RULE_VERSION,
    RULES_PROVISIONAL,
    apply_aligo_conditions,
    classify_gap,
)


BASIS_LABELS = {
    "accepted_agent_result": "accepted agent result",
    "consultant_version": "consultant version",
}


def _gap_input(result: FinalResult, result_version: int) -> str:
    """The input that showed the gap: the reviewed result and the evidence the reviewer had.

    An agent result's explanation summarises the participant's answer and the rule that closed
    the control. A file linked after the review did not show the gap, so it is not cited.
    """
    explanation = result.explanation.strip()
    if not explanation.endswith((".", "!", "?")):
        explanation += "."
    evidence = [reference.reference for reference in result.evidence] + [
        file.file_name for file in result.linked_evidence if not file.added_after_review
    ]
    cited = f"Evidence: {'; '.join(evidence)}." if evidence else "No evidence at the time of the review."
    return (
        f"Shown by result version {result_version} ({BASIS_LABELS[result.basis]}): "
        f"{explanation} {cited}"
    )


def _remediation(
    recommendation: RemediationRecommendation | None, gap_input: str
) -> GapRemediation | None:
    if recommendation is None:
        return None
    return GapRemediation(
        statement=recommendation.statement,
        issue=recommendation.issue,
        requirement=recommendation.requirement,
        task=recommendation.task,
        task_description=recommendation.task_description,
        how_to=list(recommendation.how_to),
        dependency=recommendation.dependency,
        time_horizon=recommendation.time_horizon,
        evidence_to_close=list(recommendation.evidence_to_close),
        justification=f"{recommendation.justification} {gap_input}",
    )


def applicable_priority_review(
    review: GapPriorityReview | None, *, result_version: int, rule_priority: str
) -> GapPriorityReview | None:
    """The consultant's review, if it still applies to the gap (AGRC-276).

    It no longer applies when the gap rests on a newer result version, or when the rule now gives
    a different priority than the one the consultant reviewed: the consultant has to look again.
    """
    if review is None:
        return None
    if review.result_version != result_version or review.rule_priority != rule_priority:
        return None
    return review


def build_gap_list(
    data: ReportInput, generated_at: datetime, view: ReportView | None = None
) -> GapList:
    """The gap list of an assessment.

    Pass the view when the report view of the same data is already built, so it is not built
    twice and the gap list is guaranteed to match it.
    """
    if view is None:
        view = build_report_view(data, generated_at)
    latest_version = {
        control.code: max(version.version_no for version in control.versions)
        for control in data.controls
        if control.versions
    }

    final_gaps = [
        result for result in view.results if result.control_status in GAP_STATUS_ORDER
    ]
    by_code = {result.code: result for result in final_gaps}

    classified = []
    unclassified = []
    reviews: dict[str, GapPriorityReview] = {}
    for result in final_gaps:
        # AGRC-278: the answers behind an accepted agent result can lower a priority. A consultant's
        # version is the consultant's own finding, so its control keeps the rule's priority.
        answers = (
            data.question_statuses.get(result.code)
            if result.basis == "accepted_agent_result"
            else None
        )
        try:
            classification = apply_aligo_conditions(
                classify_gap(result.code, result.control_status), answers
            )
        except ValueError:
            unclassified.append(result)
            continue
        review = applicable_priority_review(
            data.priority_reviews.get(result.code),
            result_version=latest_version[result.code],
            rule_priority=classification.priority,
        )
        if review is not None:
            reviews[result.code] = review
            # A changed priority carries the consultant's reason, so the rationale and the
            # recommendation's justification never pair the new priority with the rule's reason.
            reason = (
                f"Changed by a consultant from {review.rule_priority} to {review.priority}: "
                f"{review.reason} Rule: {classification.reason}"
                if review.action == "changed"
                else classification.reason
            )
            classification = replace(
                classification, priority=review.priority, reason=reason
            )
        classified.append(classification)

    def gap(
        result: FinalResult,
        recommendation: RemediationRecommendation | None = None,
        **classification_fields,
    ) -> Gap:
        version = latest_version[result.code]
        return Gap(
            control_code=result.code,
            control_title=result.title,
            control_status=result.control_status,
            status_label=result.status_label,
            result_version=version,
            basis=result.basis,
            explanation=result.explanation,
            evidence_pending=result.evidence_pending,
            evidence=result.evidence,
            linked_evidence=result.linked_evidence,
            # A file linked after the review did not support the reviewed result (it is still listed,
            # marked as added after the review), so it does not count as evidence behind the gap.
            evidence_absent=not result.evidence
            and all(file.added_after_review for file in result.linked_evidence),
            remediation=_remediation(recommendation, _gap_input(result, version)),
            remediation_needs_review=recommendation is None,
            **classification_fields,
        )

    # recommend_for_gaps keeps the HU-17 order and pairs each gap with its recommendation or None.
    gaps = [
        gap(
            by_code[classification.control_code],
            recommendation,
            classified=True,
            priority=classification.priority,
            risks=[
                GapRisk(name=name, severity=severity)
                for name, severity in classification.risks
            ],
            reason=classification.reason,
            priority_review=reviews.get(classification.control_code),
        )
        for classification, recommendation in recommend_for_gaps(
            classified,
            {
                code: statuses
                for code, statuses in data.question_statuses.items()
                if code in by_code and by_code[code].basis == "accepted_agent_result"
            },
        )
    ]
    gaps += [
        gap(result, classified=False)
        for result in sorted(unclassified, key=lambda item: item.code)
    ]

    return GapList(
        organization_id=data.organization.id,
        assessment_id=data.assessment.id,
        generated_at=generated_at,
        rules_id=RULE_ID,
        rules_version=RULE_VERSION,
        rules_provisional=RULES_PROVISIONAL,
        remediation_rules_id=remediation.RULE_ID,
        remediation_rules_version=remediation.RULE_VERSION,
        remediation_rules_provisional=remediation.RULES_PROVISIONAL,
        gaps=gaps,
        pending_controls=view.summary.pending,
    )
