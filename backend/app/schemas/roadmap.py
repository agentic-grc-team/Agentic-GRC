"""Remediation roadmap built from the gap list (AGRC-274)."""

from datetime import date
from typing import Literal

from pydantic import BaseModel

RoadmapPhase = Literal["quick_win", "strategic", "needs_decision"]
Effort = Literal["Low", "Medium", "High"]


class RoadmapAction(BaseModel):
    order: int  # 1-based position in the roadmap; the CSV uses the same order
    phase: RoadmapPhase
    phase_label: str
    control_code: str
    control_title: str
    status_label: str
    priority: str | None = None  # None when the control has no classification rule
    # Provisional: estimated from the remediation template's time horizon, because Aligo gives no
    # effort figures for these controls (remediation.py does not invent estimated_effort_hours).
    effort: Effort | None = None
    time_horizon: str | None = None
    dependency: str | None = None  # People, Process or Technology
    action: str
    # Not recorded by the platform yet: empty in the report and the CSV until a consultant sets them.
    owner: str | None = None
    due_date: date | None = None


class RemediationRoadmap(BaseModel):
    rules_id: str
    provisional: bool
    quick_wins: int
    strategic: int
    needs_decision: int
    actions: list[RoadmapAction]
