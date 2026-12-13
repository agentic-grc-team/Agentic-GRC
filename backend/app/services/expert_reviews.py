from copy import deepcopy
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.db.models import (
    Assessment,
    AssessmentControl,
    ControlResult,
    ControlResultReview,
    DecisionTraceRecord,
    Organization,
    OrganizationMembership,
    User,
)
from app.schemas.report import PartialAssessment
from app.schemas.decision_trace import DecisionTrace
from app.schemas.expert_review import ReviewDecision, ReviewItem, ReviewedItem
from app.security.expert_reviews import require_expert_review_access
from app.services.partial_coverage import partial_coverage
from app.services.assessment_status import refresh_assessment_status
from app.services.decision_traces import record_trace
from app.services.result_explanations import recorded_explanation

def load_reviewable_result(
    db: Session,
    result_id: UUID,
    user: User,
    allow_rejected: bool = False,
) -> ControlResult:
    """The latest agent result of an in-scope control, locked for a review decision.

    A result can be reviewed once. With allow_rejected, a result whose review rejected it is also
    returned, so the consultant can still give their own version (AGRC-264).
    """
    result = db.get(ControlResult, result_id)

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review result not found.",
        )

    require_expert_review_access(
        db,
        result.organization_id,
        user,
    )

    # Lock the control before checking versions and existing reviews.
    control = db.scalar(
        select(AssessmentControl)
        .where(
            AssessmentControl.id == result.assessment_control_id,
            AssessmentControl.organization_id == result.organization_id,
            AssessmentControl.assessment_id == result.assessment_id,
        )
        .with_for_update()
    )

    if control is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assessment control not found.",
        )

    if not control.in_scope:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This control is outside the assessment scope.",
        )

    if result.author_actor != "agent":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only agent-authored results can be reviewed.",
        )

    latest_result_id = db.scalar(
        select(ControlResult.id)
        .where(
            ControlResult.organization_id == result.organization_id,
            ControlResult.assessment_id == result.assessment_id,
            ControlResult.assessment_control_id == control.id,
        )
        .order_by(ControlResult.version_no.desc())
        .limit(1)
    )

    if latest_result_id != result.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This result has been superseded by a newer version.",
        )

    existing_review = find_review(db, result)

    if existing_review is not None and not (
        allow_rejected and existing_review.outcome == "rejected"
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This result has already been reviewed.",
        )

    return result


def find_review(db: Session, result: ControlResult) -> ControlResultReview | None:
    return db.scalar(
        select(ControlResultReview).where(
            ControlResultReview.organization_id == result.organization_id,
            ControlResultReview.assessment_id == result.assessment_id,
            ControlResultReview.control_result_id == result.id,
        )
    )

def save_review_decision(
    db: Session,
    result_id: UUID,
    decision: ReviewDecision,
    user: User,
) -> ControlResultReview:
    """Save a review decision and return its review.

    After a rejection the decision is the consultant's version (AGRC-264): it returns the rejection
    review the new version follows, since a result has only one review.
    """
    result = load_reviewable_result(db, result_id, user, allow_rejected=True)

    # AGRC-264: a rejected result stays the control's latest version, so the assessment cannot be
    # completed until a newer one exists. The interview does not ask the question again, and the
    # review history is append-only, so the consultant gives their version here: a new consultant
    # result and a human_review trace, without a second review of the same result.
    rejection = find_review(db, result)

    if rejection is not None and decision.outcome != "modified":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This result was rejected. Only a consultant version can be added to it.",
        )

    accepted_levels = {
        name: value
        for name, value in (
            ("maturity_current", decision.maturity_current),
            ("maturity_target", decision.maturity_target),
        )
        if value is not None
    }
    if accepted_levels and result.control_status == "not_applicable":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A not_applicable result has no maturity.",
        )

    assessment = db.get(Assessment, result.assessment_id)
    control = db.get(AssessmentControl, result.assessment_control_id)

    if (
        assessment is None
        or control is None
        or assessment.organization_id != result.organization_id
        or control.organization_id != result.organization_id
        or control.assessment_id != result.assessment_id
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The result has an invalid assessment context.",
        )

    original_trace = None

    if result.trace_id is not None:
        original_trace = db.get(DecisionTraceRecord, result.trace_id)

    if (
        original_trace is None
        or original_trace.organization_id != result.organization_id
        or original_trace.assessment_id != result.assessment_id
        or original_trace.actor_type != "agent"
        or original_trace.decision_type != "status_assessed"
        or control.control_code not in original_trace.control_ids
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A matching agent status trace is required to review this result.",
        )

    review_id = rejection.id if rejection is not None else uuid4()
    resulting_result_id = None
    modified = decision.modified_result

    output = {
        "control_result_id": str(result.id),
        "control_result_review_id": str(review_id),
        "outcome": decision.outcome,
        "comment": decision.comment,
    }

    if rejection is not None:
        output["after_rejection"] = True

    if accepted_levels:
        output["maturity"] = accepted_levels

    if decision.outcome == "modified":
        if modified is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="A modified result is required.",
            )

        resulting_result_id = uuid4()
        output["resulting_result_id"] = str(resulting_result_id)
        output["modified_result"] = modified.model_dump(mode="json")

    rationale = decision.comment

    if not rationale:
        rationale = "The reviewer accepted the proposed result."

    trace = record_trace(
        db,
        DecisionTrace(
            organization_id=result.organization_id,
            assessment_id=result.assessment_id,
            decision_type="human_review",
            control_ids=[control.control_code],
            actor_type="aligo_consultant",
            actor_user_id=user.id,
            kb_version=assessment.kb_version,
            output=output,
            rationale=rationale,
            reviews_trace_id=original_trace.id,
            review_outcome=decision.outcome,
        ),
    )

    if decision.outcome == "modified":
        justification = None
        not_assessed_reason = None

        if modified.control_status == "not_applicable":
            justification = modified.justification

        if modified.control_status == "not_assessed":
            not_assessed_reason = modified.not_assessed_reason

        # AGRC-192: a level the request leaves out keeps the reviewed version's value, an explicit null
        # clears it (so the provisional rule or the default target applies again), and a number sets it.
        # A not applicable result has no maturity.
        maturity_current = maturity_target = None
        if modified.control_status != "not_applicable":
            sent = modified.model_fields_set
            maturity_current = (
                modified.maturity_current if "maturity_current" in sent else result.maturity_current
            )
            maturity_target = (
                modified.maturity_target if "maturity_target" in sent else result.maturity_target
            )

        new_result = ControlResult(
            id=resulting_result_id,
            organization_id=result.organization_id,
            assessment_id=result.assessment_id,
            assessment_control_id=result.assessment_control_id,
            version_no=result.version_no + 1,
            based_on_result_id=result.id,
            author_actor="aligo_consultant",
            author_user_id=user.id,
            control_status=modified.control_status,
            explanation=modified.explanation,
            justification=justification,
            not_assessed_reason=not_assessed_reason,
            maturity_current=maturity_current,
            maturity_target=maturity_target,
            confidence=None,
            requires_human_review=False,
            evidence_pending=result.evidence_pending,
            evidence_summary=result.evidence_summary,
            evidence_refs=deepcopy(result.evidence_refs),
            trace_id=trace.id,
        )

        db.add(new_result)
        db.flush()

    if rejection is not None:
        refresh_assessment_status(db, result.organization_id, result.assessment_id)
        return rejection

    review = ControlResultReview(
        id=review_id,
        organization_id=result.organization_id,
        assessment_id=result.assessment_id,
        control_result_id=result.id,
        outcome=decision.outcome,
        resulting_result_id=resulting_result_id,
        comment=decision.comment,
        reviewed_by_user_id=user.id,
        review_trace_id=trace.id,
        maturity_current=decision.maturity_current,
        maturity_target=decision.maturity_target,
    )

    db.add(review)
    db.flush()
    refresh_assessment_status(db, result.organization_id, result.assessment_id)

    return review

def list_pending_reviews(
    db: Session,
    user: User,
) -> list[ReviewItem]:
    newer_result = aliased(ControlResult)

    has_newer_version = (
        select(newer_result.id)
        .where(
            newer_result.assessment_control_id
            == ControlResult.assessment_control_id,
            newer_result.version_no > ControlResult.version_no,
        )
        .correlate(ControlResult)
        .exists()
    )

    statement = (
        select(
            ControlResult,
            AssessmentControl,
            Assessment.title,
            ControlResultReview,
            Assessment.kb_version,
            Organization.name,
        )
        .join(
            AssessmentControl,
            (AssessmentControl.id == ControlResult.assessment_control_id)
            & (
                AssessmentControl.organization_id
                == ControlResult.organization_id
            )
            & (
                AssessmentControl.assessment_id
                == ControlResult.assessment_id
            ),
        )
        .join(
            Assessment,
            (Assessment.id == ControlResult.assessment_id)
            & (Assessment.organization_id == ControlResult.organization_id),
        )
        .join(Organization, Organization.id == ControlResult.organization_id)
        .outerjoin(
            ControlResultReview,
            (ControlResultReview.control_result_id == ControlResult.id)
            & (ControlResultReview.organization_id == ControlResult.organization_id)
            & (ControlResultReview.assessment_id == ControlResult.assessment_id),
        )
        .where(
            AssessmentControl.in_scope.is_(True),
            ControlResult.author_actor == "agent",
            ~has_newer_version,
            # AGRC-264: a rejected result stays in the queue until the consultant gives their version.
            (ControlResultReview.id.is_(None)) | (ControlResultReview.outcome == "rejected"),
        )
        .order_by(ControlResult.created_at, ControlResult.id)
    )

    if not user.is_platform_admin:
        has_access = (
            select(OrganizationMembership.id)
            .where(
                OrganizationMembership.organization_id
                == ControlResult.organization_id,
                OrganizationMembership.user_id == user.id,
                OrganizationMembership.status == "active",
                OrganizationMembership.role.in_(
                    ("administrator", "consultant")
                ),
            )
            .correlate(ControlResult)
            .exists()
        )

        statement = statement.where(has_access)

    rows = db.execute(statement).all()
    items = []

    for result, control, assessment_title, review, kb_version, organization_name in rows:
        partial = partial_coverage(kb_version, control.control_code, result.control_status)
        items.append(
            ReviewItem(
                result_id=str(result.id),
                organization_id=str(result.organization_id),
                organization_name=organization_name,
                assessment_id=str(result.assessment_id),
                assessment_title=assessment_title,
                control_code=control.control_code,
                control_title=control.control_title,
                control_status=result.control_status,
                maturity_current=result.maturity_current,
                maturity_target=result.maturity_target,
                confidence=result.confidence,
                explanation=result.explanation,
                evidence_summary=result.evidence_summary or "",
                requires_human_review=result.requires_human_review,
                justification=result.justification,
                not_assessed_reason=result.not_assessed_reason,
                rejected=review is not None,
                rejection_comment=review.comment if review is not None else None,
                partial_assessment=(
                    PartialAssessment(
                        questions=list(partial.questions),
                        covered=partial.covered,
                        left_out=list(partial.left_out),
                    )
                    if partial is not None
                    else None
                ),
            )
        )

    return items


def list_reviewed_results(db: Session, user: User) -> list[ReviewedItem]:
    """Past decisions visible to the same consultants who can review this organization."""
    resulting = aliased(ControlResult)
    statement = (
        select(ControlResult, AssessmentControl, Assessment, ControlResultReview, resulting, Organization.name)
        .join(ControlResultReview, ControlResultReview.control_result_id == ControlResult.id)
        .join(
            AssessmentControl,
            (AssessmentControl.id == ControlResult.assessment_control_id)
            & (AssessmentControl.organization_id == ControlResult.organization_id)
            & (AssessmentControl.assessment_id == ControlResult.assessment_id),
        )
        .join(
            Assessment,
            (Assessment.id == ControlResult.assessment_id)
            & (Assessment.organization_id == ControlResult.organization_id),
        )
        .join(Organization, Organization.id == ControlResult.organization_id)
        .outerjoin(resulting, resulting.id == ControlResultReview.resulting_result_id)
        .where(AssessmentControl.in_scope.is_(True))
        .order_by(ControlResultReview.reviewed_at.desc(), ControlResultReview.id.desc())
    )
    if not user.is_platform_admin:
        membership = (
            select(OrganizationMembership.id)
            .where(
                OrganizationMembership.organization_id == ControlResult.organization_id,
                OrganizationMembership.user_id == user.id,
                OrganizationMembership.status == "active",
                OrganizationMembership.role.in_(("administrator", "consultant")),
            )
            .correlate(ControlResult)
            .exists()
        )
        statement = statement.where(membership)

    items = []
    for result, control, assessment, review, final, organization_name in db.execute(statement).all():
        partial = partial_coverage(assessment.kb_version, control.control_code, result.control_status)
        items.append(
            ReviewedItem(
                result_id=str(result.id), organization_id=str(result.organization_id),
                organization_name=organization_name,
                assessment_id=str(result.assessment_id), assessment_title=assessment.title,
                control_code=control.control_code, control_title=control.control_title,
                control_status=result.control_status, maturity_current=result.maturity_current,
                maturity_target=result.maturity_target, confidence=result.confidence,
                explanation=result.explanation, evidence_summary=result.evidence_summary or "",
                requires_human_review=result.requires_human_review,
                justification=result.justification, not_assessed_reason=result.not_assessed_reason,
                partial_assessment=(
                    PartialAssessment(questions=list(partial.questions), covered=partial.covered,
                                      left_out=list(partial.left_out)) if partial is not None else None
                ),
                outcome=review.outcome, review_comment=review.comment,
                reviewed_at=review.reviewed_at,
                resulting_result_id=str(review.resulting_result_id) if review.resulting_result_id else None,
                final_status=final.control_status if final else result.control_status,
                final_explanation=recorded_explanation(
                    final.explanation if final else result.explanation,
                    evidence_was_requested=bool(
                        final.evidence_pending if final else result.evidence_pending
                    ),
                ),
            )
        )
    return items
