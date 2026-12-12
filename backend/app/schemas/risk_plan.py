"""Remediation recommendations by risk level (AGRC-281), built from the gap list."""

from typing import Literal

from pydantic import BaseModel

RiskLevel = Literal["Extreme", "High", "Medium", "Low", "pending", "none"]


class MitigatedRisk(BaseModel):
    name: str
    severity: str | None = None  # None: Aligo has not rated this risk yet


class RiskRecommendation(BaseModel):
    control_code: str
    control_title: str
    priority: str | None = None
    task: str
    time_horizon: str
    # The specific risk the recommendation mitigates: the consequence of this gap, from the
    # remediation template's `issue` (review of #169: Aligo asked for the specific risk, not a
    # generic one).
    specific_risk: str
    # The risk categories from Aligo's list that the rule names for the gap, with their severity.
    # The most severe one decides the level.
    mitigates: list[MitigatedRisk]
    # Other gaps of this assessment the recommendation is also relevant to: its knowledge-base
    # question is mapped to their subcategories too (often a secondary, provisional mapping).
    # Empty when it is relevant only to its own gap.
    also_relevant_to: list[str] = []


class RiskLevelGroup(BaseModel):
    level: RiskLevel
    label: str
    recommendations: list[RiskRecommendation]


class RemediationByRisk(BaseModel):
    """Aligo's UAT change (11 December 2026): every recommendation linked to the risks it
    mitigates, the cross-cutting ones marked, grouped by risk level."""

    rules_id: str
    provisional: bool
    levels: list[RiskLevelGroup]
    # Gaps without a recommendation (no rule or no template): a person decides what to do.
    without_recommendation: list[str]
    cross_cutting: int
