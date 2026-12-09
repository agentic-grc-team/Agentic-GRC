"""Remediation roadmap: quick wins first, then strategic actions (AGRC-274).

Built only from the reviewed gap list (HU-17, HU-18), so the roadmap, the report and the CSV
always show the same actions in the same order. Rules (rule:roadmap-0.1, provisional):

* Quick win: a gap with a recommendation, priority Critical or High, and a short-term time
  horizon (low effort).
* Strategic action: every other gap with a recommendation.
* Needs a decision: a gap without a recommendation (not classified, or no template). Nothing is
  invented for it; a consultant decides what to do.

Within a phase the gap list order is kept (most critical first). Effort is estimated from the
template's time horizon (short = Low, mid = Medium, long = High) because Aligo's materials give
no effort figures. Owner and due date are not recorded yet, so they stay empty.
"""

from __future__ import annotations

import csv
import io

from app.schemas.gaps import Gap, GapList
from app.schemas.roadmap import RemediationRoadmap, RoadmapAction

ROADMAP_RULES_ID = "rule:roadmap-0.1"
PHASE_ORDER = ("quick_win", "strategic", "needs_decision")
PHASE_LABELS = {
    "quick_win": "Quick win",
    "strategic": "Strategic action",
    "needs_decision": "Needs a consultant decision",
}
EFFORT_BY_HORIZON = {"Short term": "Low", "Mid term": "Medium", "Long term": "High"}
QUICK_WIN_PRIORITIES = ("Critical", "High")
NO_RECOMMENDATION = "No recommendation yet: a consultant decides what to do about this gap."

CSV_COLUMNS = (
    "order",
    "phase",
    "control_code",
    "control_title",
    "status",
    "priority",
    "effort",
    "time_horizon",
    "dependency",
    "action",
    "owner",
    "due_date",
    "provisional",
)


def _phase(gap: Gap) -> str:
    remediation = gap.remediation
    if remediation is None:
        return "needs_decision"
    if gap.priority in QUICK_WIN_PRIORITIES and remediation.time_horizon == "Short term":
        return "quick_win"
    return "strategic"


def build_roadmap(gap_list: GapList) -> RemediationRoadmap:
    phased = {phase: [] for phase in PHASE_ORDER}
    for gap in gap_list.gaps:
        phased[_phase(gap)].append(gap)

    actions: list[RoadmapAction] = []
    for phase in PHASE_ORDER:
        for gap in phased[phase]:
            remediation = gap.remediation
            actions.append(
                RoadmapAction(
                    order=len(actions) + 1,
                    phase=phase,
                    phase_label=PHASE_LABELS[phase],
                    control_code=gap.control_code,
                    control_title=gap.control_title,
                    status_label=gap.status_label,
                    priority=gap.priority,
                    effort=EFFORT_BY_HORIZON.get(remediation.time_horizon) if remediation else None,
                    time_horizon=remediation.time_horizon if remediation else None,
                    dependency=remediation.dependency if remediation else None,
                    action=remediation.task if remediation else NO_RECOMMENDATION,
                )
            )

    return RemediationRoadmap(
        rules_id=ROADMAP_RULES_ID,
        # The phases use the provisional priorities and templates, and the effort is an estimate.
        provisional=True,
        quick_wins=len(phased["quick_win"]),
        strategic=len(phased["strategic"]),
        needs_decision=len(phased["needs_decision"]),
        actions=actions,
    )


def _cell(value) -> str:
    """A CSV cell that a spreadsheet never runs as a formula."""
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def roadmap_csv(roadmap: RemediationRoadmap) -> str:
    """One row per action, in roadmap order. Starts with a BOM so Excel reads the accents."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    provisional = "yes" if roadmap.provisional else "no"
    for action in roadmap.actions:
        writer.writerow(
            [
                _cell(value)
                for value in (
                    action.order,
                    action.phase_label,
                    action.control_code,
                    action.control_title,
                    action.status_label,
                    action.priority or "Not classified",
                    action.effort,
                    action.time_horizon,
                    action.dependency,
                    action.action,
                    action.owner,
                    action.due_date.isoformat() if action.due_date else None,
                    provisional,
                )
            ]
        )
    return "﻿" + buffer.getvalue()
