from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.db.models import SignedReport
from app.schemas.report import ReportVerification
from app.services.report_signing import format_fingerprint, signed_language, verify_pdf_signature


router = APIRouter(prefix="/reports/verify", tags=["report verification"])
MAX_REPORT_BYTES = 25 * 1024 * 1024


def _load_signed_report(db: Session, report_id: UUID) -> SignedReport:
    report = db.get(SignedReport, report_id)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Signed report not found.",
        )
    return report


def _metadata(report: SignedReport) -> ReportVerification:
    return ReportVerification(
        report_id=report.id,
        version_no=report.version_no,
        language=signed_language(report),
        status=report.status,
        signed_at=report.signed_at,
        key_id=report.key_id,
        expected_fingerprint=format_fingerprint(report.pdf_sha256),
        revoked_at=report.revoked_at,
    )


@router.get("/{report_id}", response_model=ReportVerification)
def get_report_verification_endpoint(
    report_id: UUID,
    db: Session = Depends(get_db_session),
) -> ReportVerification:
    return _metadata(_load_signed_report(db, report_id))


@router.post("/{report_id}", response_model=ReportVerification)
async def verify_report_file_endpoint(
    report_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db_session),
) -> ReportVerification:
    try:
        contents = await file.read(MAX_REPORT_BYTES + 1)
    finally:
        await file.close()
    if len(contents) > MAX_REPORT_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Report exceeds the 25 MB verification limit.",
        )
    report = _load_signed_report(db, report_id)
    signature_valid, uploaded_sha256 = verify_pdf_signature(contents, report.signature, report.public_key)
    if report.status == "revoked":
        result = "revoked"
    elif uploaded_sha256 != report.pdf_sha256:
        result = "modified"
    elif signature_valid:
        result = "valid"
    else:
        result = "invalid_signature"
    return _metadata(report).model_copy(
        update={
            "uploaded_fingerprint": format_fingerprint(uploaded_sha256),
            "result": result,
        }
    )
