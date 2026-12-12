import logging
import mimetypes
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.db.models import EvidenceFile, User
from app.api.v1.endpoints.evidence import UPLOAD_DIR
from app.schemas.expert_review import (
    EvidenceVerificationRequest,
    EvidenceVerificationResponse,
    ReviewDecision,
    ReviewDecisionResponse,
    ReviewEvidence,
    ReviewItem,
    ReviewedItem,
)
from app.schemas.review_trace import ResultTraceRead
from app.security.auth import get_current_user
from app.services.expert_reviews import (
    list_pending_reviews,
    list_reviewed_results,
    save_review_decision,
)
from app.services.evidence_verification import (
    verify_linked_evidence,
    withdraw_evidence_verification,
)
from app.services.review_evidence import get_review_evidence
from app.services.review_trace import get_result_trace

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/expert-reviews",
    tags=["expert reviews"],
)


@router.get("/pending", response_model=list[ReviewItem])
def get_pending_reviews(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    return list_pending_reviews(db, user)


@router.get("/reviewed", response_model=list[ReviewedItem])
def get_reviewed_results(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    return list_reviewed_results(db, user)


@router.get("/{result_id}/evidence/{evidence_file_id}/file")
def open_review_document(
    result_id: UUID,
    evidence_file_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    evidence = get_review_evidence(db, result_id, user)
    if not any(document.id == evidence_file_id for document in evidence.linked_documents):
        raise HTTPException(status_code=404, detail="Linked document not found.")
    document = db.get(EvidenceFile, evidence_file_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Linked document not found.")
    # Stored names are generated UUIDs, never filenames supplied by an uploader.
    if Path(document.stored_filename).name != document.stored_filename:
        raise HTTPException(status_code=404, detail="Linked document not found.")
    path = Path(UPLOAD_DIR) / document.stored_filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Document file is unavailable.")
    return FileResponse(
        path, media_type=mimetypes.types_map.get(document.file_extension, "application/octet-stream"),
        filename=document.original_filename, content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@router.get(
    "/{result_id}/trace",
    response_model=ResultTraceRead,
)
def read_result_trace(
    result_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    return get_result_trace(db, result_id, user)


@router.get(
    "/{result_id}/evidence",
    response_model=ReviewEvidence,
)
def read_review_evidence(
    result_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    return get_review_evidence(db, result_id, user)


@router.put(
    "/{result_id}/evidence/{evidence_file_id}/verification",
    response_model=EvidenceVerificationResponse,
)
def verify_review_evidence(
    result_id: UUID,
    evidence_file_id: UUID,
    request: EvidenceVerificationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """AGRC-269: the reviewer verifies a file linked to the result's control."""
    return verify_linked_evidence(db, result_id, evidence_file_id, request.note, user)


@router.delete(
    "/{result_id}/evidence/{evidence_file_id}/verification",
    response_model=EvidenceVerificationResponse,
)
def withdraw_review_evidence_verification(
    result_id: UUID,
    evidence_file_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    """AGRC-269: the reviewer withdraws a verification; the trace keeps both decisions."""
    return withdraw_evidence_verification(db, result_id, evidence_file_id, user)


@router.post(
    "/{result_id}/decision",
    response_model=ReviewDecisionResponse,
)
def submit_review_decision(
    result_id: UUID,
    decision: ReviewDecision,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    try:
        review = save_review_decision(
            db,
            result_id,
            decision,
            user,
        )

        response = ReviewDecisionResponse(
            result_id=str(review.control_result_id),
            # The decision just saved: after a rejection, the review is the earlier rejection.
            outcome=decision.outcome,
            comment=decision.comment,
            message="Review decision saved successfully.",
        )

        db.commit()

        return response

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "The review conflicts with current data. "
                "Refresh the queue and try again."
            ),
        ) from exc

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Expert review persistence failed.")

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The review could not be saved.",
        ) from exc
