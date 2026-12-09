"""Assessment export in the structure of Aligo's Cynomi findings (HU-22, AGRC-205)."""

import json
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.api.v1.report_access import load_report_input
from app.db.models import User
from app.security.auth import get_current_user
from app.security.membership import active_membership
from app.services.cynomi_export import CynomiExportError, build_cynomi_export
from app.services.reports.source import ReportDataSource, get_report_source

router = APIRouter(prefix="/organizations", tags=["exports"])

# The export is for importing into Aligo's platform, so it is a consultant tool: administrators and
# consultants of the organization, and platform administrators. Representatives read the report.
EXPORT_ROLES = ("administrator", "consultant")


def _require_export_access(db: Session, organization_id: UUID, user: User) -> None:
    if getattr(user, "is_platform_admin", False):
        return
    membership = active_membership(db, organization_id, user.id)
    if membership is None:
        # The same 404 as an unknown assessment, so nothing is disclosed to non-members.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found.")
    if membership.role not in EXPORT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator or consultant access required.",
        )


@router.get(
    "/{organization_id}/assessments/{assessment_id}/export/cynomi.json",
    response_class=Response,
)
def get_cynomi_export_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
) -> Response:
    _require_export_access(db, organization_id, user)
    data = load_report_input(organization_id, assessment_id, user, db, source)
    try:
        export = build_cynomi_export(db, data, datetime.now(timezone.utc))
    except CynomiExportError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error

    return Response(
        content=json.dumps(export, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="agentic-grc-cynomi-{assessment_id}.json"'
        },
    )
