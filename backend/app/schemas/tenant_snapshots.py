from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class TenantSnapshotSummary(BaseModel):
    id: UUID
    organization_id: UUID
    assessment_id: UUID
    collected_by_user_id: UUID | None
    source: str
    tenant_id: str
    schema_version: int
    collected_at: datetime
    reference: str
    # Section name -> "collected" or "not_available" (e.g. a feature the tenant licence lacks).
    sections: dict[str, str]


class TenantCheckResultRead(BaseModel):
    """Evidence for one subcategory from one identity check. It does not set the control status."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    snapshot_id: UUID
    assessment_control_id: UUID | None
    check_id: str
    check_version: str
    control_code: str
    outcome: str  # "pass", "fail" or "not_available"
    summary: str
    observed: dict[str, Any]
    sources: list[dict[str, str]]
    evaluated_at: datetime


class TenantSnapshotRead(TenantSnapshotSummary):
    data: dict[str, Any]
    checks: list[TenantCheckResultRead]
