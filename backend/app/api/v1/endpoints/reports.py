from datetime import datetime, timezone
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.api.v1.report_access import load_report_input
from app.security.membership import active_membership
from app.core.config import Settings, get_settings
from app.db.models import SignedReport, User
from app.schemas.gaps import ReportPreview
from app.schemas.posture import PostureTrend
from app.schemas.report import (
    AssessmentComparison,
    ComparisonCandidate,
    FinalizeSignedReportRequest,
    ReportExport,
    ReportLanguage,
    ReportView,
    RevokeSignedReportRequest,
    SignedReportState,
    SignedReportSummary,
)
from app.security.auth import get_current_user
from app.services.gaps import build_gap_list
from app.services.risk_plan import build_remediation_by_risk
from app.services.roadmap import build_roadmap, roadmap_csv
from app.services.reports.builder import build_report_view
from app.services.reports.comparison import build_comparison, list_comparison_candidates
from app.services.reports.posture import build_posture_trend
from app.services.reports.pdf import render_report_pdf
from app.services.reports.source import ReportDataSource, get_report_source
from app.services.report_signing import (
    active_signed_languages,
    canonical_snapshot,
    certificate_signing_enabled,
    configured_certificate,
    finalize_signed_report,
    latest_active_signed_report,
    latest_signed_report,
    load_signing_key,
    signed_language,
    signed_report_summary,
)

router = APIRouter(prefix="/organizations", tags=["reports"])


def get_signed_report_lookup():
    return latest_active_signed_report


LANGUAGE_QUERY = Query(
    default="en",
    description="Language of the PDF: en or es (AGRC-275). Only the fixed text changes; the data is the same.",
)
COMPARE_WITH_QUERY = Query(
    default=None,
    description="Id of an earlier completed assessment of the same organization to compare with.",
)


def _comparison_for(
    organization_id: UUID,
    current: ReportView,
    previous_id: UUID,
    user: User,
    db: Session,
    source: ReportDataSource,
    generated_at: datetime,
) -> AssessmentComparison:
    """Compare the current report data with an eligible earlier assessment (HU-24).

    The previous assessment must be an earlier completed assessment of the same organization.
    Anything else (another organization, not completed, later, unknown) gets the same 404, so no
    data about other assessments is disclosed.
    """
    candidate_ids = {
        candidate.id
        for candidate in list_comparison_candidates(
            db, organization_id, current.assessment.id
        )
    }
    if previous_id not in candidate_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No earlier completed assessment of this organization with that id.",
        )
    previous = load_report_input(organization_id, previous_id, user, db, source)
    return build_comparison(current, build_report_view(previous, generated_at))


@router.get(
    "/{organization_id}/assessments/{assessment_id}/report",
    response_model=ReportPreview,
)
def get_report_view_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
) -> ReportPreview:
    data = load_report_input(organization_id, assessment_id, user, db, source)
    generated_at = datetime.now(timezone.utc)
    view = build_report_view(data, generated_at)
    # The preview carries the gap list (HU-17) built from this same view, so the page never shows a
    # gap list and a report that disagree.
    gap_list = build_gap_list(data, generated_at, view=view)
    return ReportPreview(
        **view.model_dump(),
        gap_list=gap_list,
        roadmap=build_roadmap(gap_list),
        remediation_by_risk=build_remediation_by_risk(gap_list, view.assessment.kb_version),
    )


@router.get(
    "/{organization_id}/assessments/{assessment_id}/roadmap.csv",
    response_class=Response,
)
def get_roadmap_csv_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
) -> Response:
    """AGRC-274: the remediation roadmap, one row per action, in the same order as the report."""
    data = load_report_input(organization_id, assessment_id, user, db, source)
    generated_at = datetime.now(timezone.utc)
    view = build_report_view(data, generated_at)
    roadmap = build_roadmap(build_gap_list(data, generated_at, view=view))
    return Response(
        content=roadmap_csv(roadmap),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="agentic-grc-roadmap-{assessment_id}.csv"'
            )
        },
    )


@router.get(
    "/{organization_id}/assessments/{assessment_id}/report.pdf",
    response_class=Response,
)
def get_report_pdf_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
    compare_with: UUID | None = COMPARE_WITH_QUERY,
    signed_report_lookup=Depends(get_signed_report_lookup),
    language: ReportLanguage = LANGUAGE_QUERY,
) -> Response:
    data = load_report_input(organization_id, assessment_id, user, db, source)
    # The newest active signed PDF in the requested language; without one, an unsigned draft.
    signed = (
        signed_report_lookup(db, organization_id, assessment_id, language)
        if compare_with is None
        else None
    )
    # The default lookup already filters by language; this also covers a lookup overridden in tests.
    if signed is not None and signed_language(signed) != language:
        signed = None
    if signed is not None and compare_with is None:
        return Response(
            content=signed.pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="agentic-grc-report-{assessment_id}-v{signed.version_no}-signed.pdf"'
                )
            },
        )
    generated_at = datetime.now(timezone.utc)
    view = build_report_view(data, generated_at)
    comparison = (
        _comparison_for(
            organization_id, view, compare_with, user, db, source, generated_at
        )
        if compare_with is not None
        else None
    )
    pdf_bytes = render_report_pdf(
        view,
        comparison=comparison,
        gap_list=build_gap_list(data, generated_at, view=view),
        language=language,
    )

    suffix = "" if language == "en" else f"-{language}"
    headers = {
        "Content-Disposition": f'attachment; filename="agentic-grc-report-{assessment_id}{suffix}.pdf"'
    }
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers=headers,
    )


@router.get(
    "/{organization_id}/assessments/{assessment_id}/report.json",
    response_class=Response,
)
def get_report_json_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
    compare_with: UUID | None = COMPARE_WITH_QUERY,
    signed_report_lookup=Depends(get_signed_report_lookup),
) -> Response:
    data = load_report_input(organization_id, assessment_id, user, db, source)
    signed = signed_report_lookup(db, organization_id, assessment_id) if compare_with is None else None
    if signed is not None and signed.signed_json_bytes is not None:
        return Response(
            content=signed.signed_json_bytes,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="agentic-grc-report-{assessment_id}-v{signed.version_no}-signed.json"'},
        )
    generated_at = datetime.now(timezone.utc)
    view = build_report_view(data, generated_at)
    comparison = (
        _comparison_for(
            organization_id, view, compare_with, user, db, source, generated_at
        )
        if compare_with is not None
        else None
    )
    export = ReportExport(
        report=view,
        comparison=comparison,
        gap_list=build_gap_list(data, generated_at, view=view).model_dump(mode="json"),
    )

    headers = {
        "Content-Disposition": f'attachment; filename="agentic-grc-report-{assessment_id}.json"'
    }
    return Response(
        content=export.model_dump_json(indent=2),
        media_type="application/json",
        headers=headers,
    )


@router.get(
    "/{organization_id}/assessments/{assessment_id}/report/signature/{report_id}/json.zip",
    response_class=Response,
)
def get_signed_json_bundle_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    report_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
) -> Response:
    load_report_input(organization_id, assessment_id, user, db, source)
    signed = db.get(SignedReport, report_id)
    if (
        signed is None
        or signed.organization_id != organization_id
        or signed.assessment_id != assessment_id
        or signed.status != "active"
        or signed.signed_json_bytes is None
        or signed.json_cms_signature is None
    ):
        raise HTTPException(status_code=404, detail="Signed JSON bundle not found.")
    name = f"agentic-grc-report-{assessment_id}-v{signed.version_no}-signed"
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as bundle:
        bundle.writestr(f"{name}.json", signed.signed_json_bytes)
        bundle.writestr(f"{name}.json.p7s", signed.json_cms_signature)
    return Response(
        content=output.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}.zip"'},
    )


@router.get(
    "/{organization_id}/assessments/{assessment_id}/comparison/candidates",
    response_model=list[ComparisonCandidate],
)
def get_comparison_candidates_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
) -> list[ComparisonCandidate]:
    """Earlier completed assessments of the same organization that this one can be compared with.

    An empty list means there is nothing to compare with yet (the UI shows an empty state).
    """
    # Same access rule as the report: non-members and unknown assessments get 404.
    load_report_input(organization_id, assessment_id, user, db, source)
    return list_comparison_candidates(db, organization_id, assessment_id)


@router.get(
    "/{organization_id}/assessments/{assessment_id}/posture-trend",
    response_model=PostureTrend,
)
def get_posture_trend_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
) -> PostureTrend:
    """AGRC-271: compliance and average maturity of this assessment and the earlier completed ones.

    Each point is read from that assessment's own report, with the same access rule as the report.
    """
    data = load_report_input(organization_id, assessment_id, user, db, source)
    generated_at = datetime.now(timezone.utc)
    candidates = list_comparison_candidates(db, organization_id, assessment_id)

    def load_view(previous_id: UUID):
        previous = source.load(db, organization_id, previous_id)
        return build_report_view(previous, generated_at) if previous is not None else None

    return build_posture_trend(
        organization_id,
        build_report_view(data, generated_at),
        [candidate.id for candidate in candidates],
        load_view,
    )


@router.get(
    "/{organization_id}/assessments/{assessment_id}/comparison",
    response_model=AssessmentComparison,
)
def get_comparison_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    previous: UUID = Query(
        description="Id of an earlier completed assessment to compare with."
    ),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
) -> AssessmentComparison:
    data = load_report_input(organization_id, assessment_id, user, db, source)
    generated_at = datetime.now(timezone.utc)
    view = build_report_view(data, generated_at)
    return _comparison_for(
        organization_id, view, previous, user, db, source, generated_at
    )


def _can_finalize_report(
    db: Session, organization_id: UUID, user: User, *, certificate_mode: bool = False
) -> bool:
    if certificate_mode:
        membership = active_membership(db, organization_id, user.id)
        return membership is not None and membership.role == "consultant"
    if getattr(user, "is_platform_admin", False):
        return True
    membership = active_membership(db, organization_id, user.id)
    return membership is not None and membership.role in ("administrator", "consultant")


@router.get(
    "/{organization_id}/assessments/{assessment_id}/report/signature",
    response_model=SignedReportState,
)
def get_report_signature_state_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
    settings: Settings = Depends(get_settings),
    language: ReportLanguage = LANGUAGE_QUERY,
) -> SignedReportState:
    data = load_report_input(organization_id, assessment_id, user, db, source)
    # Everything is about the PDF in `language` (AGRC-275): the card must not show a signature
    # that the download in this language would not carry.
    latest = latest_signed_report(db, organization_id, assessment_id, language)
    active = latest_active_signed_report(db, organization_id, assessment_id, language)
    view = build_report_view(data, datetime.now(timezone.utc))
    _, _, current_digest = canonical_snapshot(
        view,
        build_gap_list(data, view.generated_at, view=view),
        language,
    )
    certificate_mode = certificate_signing_enabled(settings)
    try:
        configured_certificate(settings)
        signing_available = (
            load_signing_key(settings.report_signing_private_key) is not None
        )
    except ValueError:
        signing_available = False
    return SignedReportState(
        signing_available=signing_available,
        can_finalize=(
            signing_available
            and not data.is_demo_data
            and data.assessment.status == "completed"
            and _can_finalize_report(db, organization_id, user, certificate_mode=certificate_mode)
        ),
        language=language,
        latest=signed_report_summary(latest) if latest is not None else None,
        active=signed_report_summary(active) if active is not None else None,
        is_outdated=(active is not None and active.snapshot_sha256 != current_digest),
        signed_languages=active_signed_languages(db, organization_id, assessment_id),
        certificate_signing=certificate_mode,
    )


@router.post(
    "/{organization_id}/assessments/{assessment_id}/report/finalize",
    response_model=SignedReportSummary,
    status_code=status.HTTP_201_CREATED,
)
def finalize_report_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    request: FinalizeSignedReportRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
    settings: Settings = Depends(get_settings),
    language: ReportLanguage = LANGUAGE_QUERY,
) -> SignedReportSummary:
    data = load_report_input(organization_id, assessment_id, user, db, source)
    certificate_mode = certificate_signing_enabled(settings)
    if not _can_finalize_report(db, organization_id, user, certificate_mode=certificate_mode):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=("An active consultant membership is required for certificate signing."
                    if certificate_mode else
                    "An active administrator or consultant membership is required to finalize a report."),
        )
    if data.is_demo_data:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Demo reports cannot be finalized.",
        )
    view = build_report_view(data, datetime.now(timezone.utc))
    try:
        signed = finalize_signed_report(
            db,
            view,
            user,
            settings,
            gap_list=build_gap_list(data, view.generated_at, view=view),
            language=language,
            approval_name=request.approval_name if request is not None else None,
        )
        db.commit()
        db.refresh(signed)
    except LookupError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    return signed_report_summary(signed)


@router.post(
    "/{organization_id}/assessments/{assessment_id}/report/signature/{report_id}/revoke",
    response_model=SignedReportSummary,
)
def revoke_report_signature_endpoint(
    organization_id: UUID,
    assessment_id: UUID,
    report_id: UUID,
    request: RevokeSignedReportRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    source: ReportDataSource = Depends(get_report_source),
) -> SignedReportSummary:
    load_report_input(organization_id, assessment_id, user, db, source)
    if not _can_finalize_report(db, organization_id, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An active administrator or consultant membership is required to revoke a report signature.",
        )
    signed = db.get(SignedReport, report_id)
    if (
        signed is None
        or signed.organization_id != organization_id
        or signed.assessment_id != assessment_id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Signed report not found.",
        )
    if signed.status == "revoked":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This report signature is already revoked.",
        )
    signed.status = "revoked"
    signed.revoked_at = datetime.now(timezone.utc)
    signed.revocation_reason = request.reason
    db.commit()
    db.refresh(signed)
    return signed_report_summary(signed)
