"""A consultant verifies a file linked to a control in expert review (AGRC-269).

Linking a file attaches it to a control; it never verifies it. Here a consultant or an
administrator who opened the file confirms that it supports the practice. The link keeps who
verified it, when, and an optional note; the evidence items then report it as `expert_verified`
and the maturity rule counts it as independent verification. Every verification and every
withdrawal is also an `evidence_validated` decision trace, so the history survives a withdrawal.

Everything is addressed through the review result, so the organization, the assessment and the
control always come from the result the reviewer can open, never from the request.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Assessment, AssessmentControl, ControlResult, EvidenceControlLink, EvidenceFile, User
from app.schemas.decision_trace import DecisionTrace
from app.schemas.expert_review import EvidenceVerificationRead, EvidenceVerificationResponse
from app.security.expert_reviews import require_expert_review_access
from app.services.decision_traces import record_trace
from app.services.evidence_links import document_reference


def verification_read(link: EvidenceControlLink, user: User) -> EvidenceVerificationRead | None:
    if link.verified_at is None:
        return None
    return EvidenceVerificationRead(
        verified_at=link.verified_at,
        verified_by_you=link.verified_by_user_id == user.id,
        note=link.verification_note,
    )


def _load_link(
    db: Session, result_id: UUID, evidence_file_id: UUID, user: User
) -> tuple[ControlResult, AssessmentControl, Assessment, EvidenceControlLink, EvidenceFile]:
    result = db.get(ControlResult, result_id)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review result not found.")
    # Checked before anything about the file, so a representative never learns whether it is linked.
    require_expert_review_access(db, result.organization_id, user)

    control = db.scalar(
        select(AssessmentControl).where(
            AssessmentControl.organization_id == result.organization_id,
            AssessmentControl.assessment_id == result.assessment_id,
            AssessmentControl.id == result.assessment_control_id,
        )
    )
    assessment = db.scalar(
        select(Assessment).where(
            Assessment.organization_id == result.organization_id,
            Assessment.id == result.assessment_id,
        )
    )
    if control is None or assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment control not found.")
    if assessment.status == "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The assessment is completed, so its evidence can no longer be verified.",
        )

    row = db.execute(
        select(EvidenceControlLink, EvidenceFile)
        .join(
            EvidenceFile,
            (EvidenceFile.organization_id == EvidenceControlLink.organization_id)
            & (EvidenceFile.id == EvidenceControlLink.evidence_file_id),
        )
        .where(
            EvidenceControlLink.organization_id == result.organization_id,
            EvidenceControlLink.assessment_id == result.assessment_id,
            EvidenceControlLink.assessment_control_id == control.id,
            EvidenceControlLink.evidence_file_id == evidence_file_id,
        )
        .with_for_update(of=EvidenceControlLink)
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Only a file linked to this control can be verified.",
        )
    link, evidence_file = row
    return result, control, assessment, link, evidence_file


def _trace(
    db: Session,
    assessment: Assessment,
    control: AssessmentControl,
    evidence_file: EvidenceFile,
    user: User,
    *,
    verified: bool,
    note: str | None,
) -> None:
    file_name = evidence_file.original_filename
    record_trace(
        db,
        DecisionTrace(
            organization_id=assessment.organization_id,
            assessment_id=assessment.id,
            decision_type="evidence_validated",
            control_ids=[control.control_code],
            sources=[{"type": "document_span", "ref": document_reference(evidence_file.id)}],
            evidence_nature="implementation",
            actor_type="aligo_consultant",
            actor_user_id=user.id,
            kb_version=assessment.kb_version,
            output={
                "verified": verified,
                "evidence_file_id": str(evidence_file.id),
                "file_name": file_name,
                "sha256": evidence_file.sha256,
                "note": note,
            },
            rationale=(
                note
                or (
                    f"The consultant verified that {file_name} supports {control.control_code}."
                    if verified
                    else f"The consultant withdrew the verification of {file_name} for {control.control_code}."
                )
            ),
        ),
    )


def verify_linked_evidence(
    db: Session, result_id: UUID, evidence_file_id: UUID, note: str | None, user: User
) -> EvidenceVerificationResponse:
    _, control, assessment, link, evidence_file = _load_link(db, result_id, evidence_file_id, user)
    if link.verified_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This file is already verified.")

    link.verified_at = datetime.now(timezone.utc)
    link.verified_by_user_id = user.id
    link.verification_note = note
    _trace(db, assessment, control, evidence_file, user, verified=True, note=note)
    db.commit()
    db.refresh(link)
    return EvidenceVerificationResponse(
        result_id=str(result_id), evidence_file_id=evidence_file_id, verification=verification_read(link, user)
    )


def withdraw_evidence_verification(
    db: Session, result_id: UUID, evidence_file_id: UUID, user: User
) -> EvidenceVerificationResponse:
    _, control, assessment, link, evidence_file = _load_link(db, result_id, evidence_file_id, user)
    if link.verified_at is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This file is not verified.")

    link.verified_at = None
    link.verified_by_user_id = None
    link.verification_note = None
    _trace(db, assessment, control, evidence_file, user, verified=False, note=None)
    db.commit()
    return EvidenceVerificationResponse(result_id=str(result_id), evidence_file_id=evidence_file_id)
