"""Collect and store Microsoft 365 configuration snapshots (AGRC-161)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import AssessmentControl, TenantCheckResult, TenantConfigurationSnapshot
from app.services.m365.checks import CHECK_VERSION, run_checks
from app.services.m365.graph import GraphCredentials, GraphTenantReader
from app.services.m365.sample import SAMPLE_TENANT_ID, sample_transport


class M365NotConfigured(Exception):
    """Collection is turned off, or this organization is not the one linked to the tenant."""


def snapshot_reference(snapshot_id: UUID, path: str = "") -> str:
    """Trace source reference for a snapshot, as in docs/design/trace-schema.md."""
    return f"tenant_configuration:{snapshot_id}/{path.lstrip('/')}"


def _reader(settings: Settings, organization_id: UUID, transport: httpx.BaseTransport | None):
    mode = settings.ms365_data_mode
    if mode == "disabled":
        raise M365NotConfigured("Microsoft 365 collection is turned off (MS365_DATA_MODE=disabled).")
    if mode == "sample":
        credentials = GraphCredentials(SAMPLE_TENANT_ID, "sample-client", "sample-secret")
        return "sample", GraphTenantReader(
            credentials, transport=transport or sample_transport(), timeout_seconds=settings.ms365_timeout_seconds
        )
    if settings.ms365_organization_id != organization_id:
        raise M365NotConfigured("This organization is not linked to the configured Microsoft 365 tenant.")
    credentials = GraphCredentials(
        settings.ms365_tenant_id or "",
        settings.ms365_client_id or "",
        settings.ms365_client_secret.get_secret_value() if settings.ms365_client_secret else "",
    )
    return "microsoft_graph", GraphTenantReader(
        credentials, transport=transport, timeout_seconds=settings.ms365_timeout_seconds
    )


def collect_snapshot(
    db: Session,
    settings: Settings,
    organization_id: UUID,
    assessment_id: UUID,
    user_id: UUID | None,
    *,
    transport: httpx.BaseTransport | None = None,
) -> TenantConfigurationSnapshot:
    """Read the tenant and store one snapshot. Raises before writing anything if the read fails."""
    source, reader = _reader(settings, organization_id, transport)
    with reader:
        data = reader.collect()  # M365CollectionError propagates; nothing has been written yet
    snapshot = TenantConfigurationSnapshot(
        organization_id=organization_id,
        assessment_id=assessment_id,
        collected_by_user_id=user_id,
        source=source,
        tenant_id=str(data["tenant"]["id"]),
        schema_version=data["schema_version"],
        data=data,
        collected_at=datetime.now(UTC),
    )
    db.add(snapshot)
    db.flush()  # assigns the snapshot ID that the check sources cite
    for result in evaluate_snapshot(db, snapshot):
        db.add(result)
    db.commit()  # the snapshot and its check results are stored together, or not at all
    db.refresh(snapshot)
    return snapshot


def evaluate_snapshot(db: Session, snapshot: TenantConfigurationSnapshot) -> list[TenantCheckResult]:
    """Run the identity checks on a saved snapshot, linking each result to the assessment's control."""
    results = run_checks(snapshot.id, snapshot.data, snapshot.collected_at)
    codes = {result.control_code for result in results}
    controls = dict(
        db.execute(
            select(AssessmentControl.control_code, AssessmentControl.id).where(
                AssessmentControl.organization_id == snapshot.organization_id,
                AssessmentControl.assessment_id == snapshot.assessment_id,
                AssessmentControl.control_code.in_(codes),
            )
        ).all()
    )
    return [
        TenantCheckResult(
            organization_id=snapshot.organization_id,
            assessment_id=snapshot.assessment_id,
            snapshot_id=snapshot.id,
            assessment_control_id=controls.get(result.control_code),
            check_id=result.check_id,
            check_version=CHECK_VERSION,
            control_code=result.control_code,
            outcome=result.outcome,
            summary=result.summary,
            observed=result.observed,
            sources=result.sources,
            evaluated_at=snapshot.collected_at,
        )
        for result in results
    ]


def list_check_results(db: Session, snapshot: TenantConfigurationSnapshot) -> list[TenantCheckResult]:
    return list(
        db.scalars(
            select(TenantCheckResult)
            .where(
                TenantCheckResult.organization_id == snapshot.organization_id,
                TenantCheckResult.snapshot_id == snapshot.id,
            )
            .order_by(TenantCheckResult.control_code)
        )
    )


def list_snapshots(db: Session, organization_id: UUID, assessment_id: UUID) -> list[TenantConfigurationSnapshot]:
    """Snapshots of one assessment, newest first. Always filtered by organization."""
    return list(
        db.scalars(
            select(TenantConfigurationSnapshot)
            .where(
                TenantConfigurationSnapshot.organization_id == organization_id,
                TenantConfigurationSnapshot.assessment_id == assessment_id,
            )
            .order_by(TenantConfigurationSnapshot.collected_at.desc(), TenantConfigurationSnapshot.id)
        )
    )


def get_snapshot(
    db: Session, organization_id: UUID, assessment_id: UUID, snapshot_id: UUID
) -> TenantConfigurationSnapshot | None:
    return db.scalars(
        select(TenantConfigurationSnapshot).where(
            TenantConfigurationSnapshot.organization_id == organization_id,
            TenantConfigurationSnapshot.assessment_id == assessment_id,
            TenantConfigurationSnapshot.id == snapshot_id,
        )
    ).first()
