"""Remediation recommendations by risk level (AGRC-281).

Aligo's signed UAT form (11 December 2026), change requested before client use: "In Gaps by
criticality, link each recommendation to the specific risk it mitigates, mark the ones that cut
across several gaps, and group them by risk level."

Rules (rule:remediation-by-risk-0.1, deterministic, built from the gap list like the roadmap, so
the signed snapshot does not change):

* Each recommendation is listed once, under the most severe rated risk of its gap: Extreme, High,
  Medium, Low. A gap whose risks Aligo has not rated yet goes under "severity pending", and a gap
  whose rule names no risk (RC.RP-02) under "no risk named". Inside a level the gap list's order
  (most critical first) is kept.
* A recommendation names the specific risk it mitigates: the consequence of its gap, from its
  remediation template's `issue` (for offboarding: former employees' accounts stay active and can
  still be used to sign in). Next to it are the risk categories the classification rule names for
  the gap, with their severity, which decide the level. Nothing else is inferred.
* A recommendation is cross-cutting when its knowledge-base question, which the recommendation
  answers, is also mapped to another subcategory that is a gap in this assessment (for example
  IAM-03, the offboarding question, maps to PR.AA-01 and PR.AA-05). It is then marked as also
  relevant to those gaps. Most of these are secondary csf-0.3 mappings (below the 0.75 "direct"
  threshold) and all are provisional, so it says "relevant to", not "closes". Without the
  knowledge base no recommendation is marked.
* A gap without a recommendation is listed apart: a person decides what to do about it.
"""

from __future__ import annotations

import logging

from app.schemas.gaps import Gap, GapList
from app.schemas.risk_plan import (
    MitigatedRisk,
    RemediationByRisk,
    RiskLevelGroup,
    RiskRecommendation,
)
from app.services import remediation
from app.services.knowledge_bases import load_knowledge_base

logger = logging.getLogger(__name__)

RULES_ID = "rule:remediation-by-risk-0.1"
LEVEL_ORDER = ("Extreme", "High", "Medium", "Low", "pending", "none")
# Same wording in the preview and the PDF (review of #169).
NO_RISK_NAMED = "No risk from Aligo's list fits this gap"
LEVEL_LABELS = {
    "Extreme": "Extreme risk",
    "High": "High risk",
    "Medium": "Medium risk",
    "Low": "Low risk",
    "pending": "Risk severity pending Aligo",
    "none": "No risk named",
}


def _level(gap: Gap) -> str:
    rated = [risk.severity for risk in gap.risks if risk.severity in LEVEL_ORDER[:4]]
    if rated:
        return min(rated, key=LEVEL_ORDER.index)
    return "pending" if gap.risks else "none"


def _question_code(gap: Gap) -> str | None:
    """The KB question the gap's recommendation answers: the template that produced its task.

    A condition template (AGRC-278) answers another question than the control's own template,
    so the template is found by its task rather than by the control alone.
    """
    if gap.remediation is None:
        return None
    candidates = [remediation.REMEDIATION_TEMPLATES.get(gap.control_code)] + [
        template
        for (code, _), template in remediation.CONDITION_TEMPLATES.items()
        if code == gap.control_code
    ]
    for template in candidates:
        if template is not None and template.task == gap.remediation.task:
            return template.question_code
    return None


def _question_mappings(kb_version: str | None) -> dict[str, set[str]]:
    """Question code -> the subcategories it is mapped to, in the assessment's knowledge base."""
    if not kb_version:
        return {}
    try:
        knowledge_base = load_knowledge_base(kb_version)
    except Exception:  # noqa: BLE001 - an unknown or unreadable KB only means nothing is marked
        logger.warning("Knowledge base %s unavailable; no recommendation is marked cross-cutting", kb_version)
        return {}
    return {
        question.code: {mapping.node_code for mapping in question.mappings}
        for question in knowledge_base.questions
    }


def build_remediation_by_risk(gap_list: GapList, kb_version: str | None) -> RemediationByRisk:
    mappings = _question_mappings(kb_version)
    gap_codes = {gap.control_code for gap in gap_list.gaps}
    grouped: dict[str, list[RiskRecommendation]] = {level: [] for level in LEVEL_ORDER}
    without: list[str] = []

    for gap in gap_list.gaps:
        if gap.remediation is None:
            without.append(gap.control_code)
            continue
        mapped = mappings.get(_question_code(gap) or "", set())
        grouped[_level(gap)].append(
            RiskRecommendation(
                control_code=gap.control_code,
                control_title=gap.control_title,
                priority=gap.priority,
                task=gap.remediation.task,
                time_horizon=gap.remediation.time_horizon,
                specific_risk=gap.remediation.issue,
                mitigates=[MitigatedRisk(name=risk.name, severity=risk.severity) for risk in gap.risks],
                also_relevant_to=sorted((mapped & gap_codes) - {gap.control_code}),
            )
        )

    levels = [
        RiskLevelGroup(level=level, label=LEVEL_LABELS[level], recommendations=items)
        for level, items in grouped.items()
        if items
    ]
    return RemediationByRisk(
        rules_id=RULES_ID,
        # It rests on the provisional priorities, risks and templates.
        provisional=True,
        levels=levels,
        without_recommendation=without,
        cross_cutting=sum(
            1 for group in levels for item in group.recommendations if item.also_relevant_to
        ),
    )
