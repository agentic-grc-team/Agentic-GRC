"""Posture trend across an organization's assessments (AGRC-271)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.schemas.maturity import MATURITY_DISCLAIMER


class PostureTrendPoint(BaseModel):
    assessment_id: UUID
    title: str
    completed_at: datetime | None = None
    is_current: bool = False
    # From each assessment's own report view: the HU-23 compliance figure and the maturity averages.
    # None when the figure is unavailable, never 0.
    compliance_pct: float | None = None
    average_current: float | None = None
    average_target: float | None = None
    assessed: int = 0


class PostureTrend(BaseModel):
    organization_id: UUID
    assessment_id: UUID
    # Oldest first, the current assessment last. At most MAX_EARLIER earlier completed assessments.
    points: list[PostureTrendPoint]
    disclaimer: str = MATURITY_DISCLAIMER
