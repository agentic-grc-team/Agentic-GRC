"""Subcategories a knowledge base assesses only in part (AGRC-277).

Aligo's condition on the scope (decisions form, Q1, 7 December 2026): "a subcategory should not
receive a status from one narrow question. If only part of it was covered, the report should mark
it as partially assessed and say what was left out."

In csf-0.3 four subcategories rest on one question each (the `single_question` findings of the
coverage checks, docs/knowledge-base/csf-0.3-coverage.md, section 3). For each, this records what
the question covers and what it leaves out, by the subcategory's NIST CSF 2.0 Implementation
Examples (26 February 2024) and Aligo's Recover topics (Q2). The status stays; the report, the
exports and expert review say that it rests on part of the subcategory. This is the team's reading
and stays provisional until the reviewer Aligo named for the module mapping confirms it.

A new knowledge-base version gets its own entry. test_partial_coverage.py keeps every entry in step
with the coverage checks, so a subcategory that rests on one question cannot be left unmarked.
"""

from __future__ import annotations

from dataclasses import dataclass

PARTIALLY_ASSESSED_LABEL = "Partially assessed"
# The statuses that make a claim about the subcategory. Not assessed and not applicable make none.
MARKED_STATUSES = frozenset({"implemented", "partially_implemented", "not_implemented"})


@dataclass(frozen=True)
class PartialCoverage:
    code: str
    questions: tuple[str, ...]  # the questions behind the status
    covered: str  # what they ask about
    left_out: tuple[str, ...]  # what no question asks about


PARTIAL_COVERAGE: dict[str, dict[str, PartialCoverage]] = {
    "csf-0.3": {
        "RS.MA-03": PartialCoverage(
            code="RS.MA-03",
            questions=("INC-02",),
            covered="Incidents are classified by type and severity, and the most serious are handled first (Ex1, Ex2).",
            left_out=(
                "How the response strategy for an active incident is chosen, balancing a quick "
                "recovery against a fuller investigation (Ex3).",
            ),
        ),
        "RS.MA-04": PartialCoverage(
            code="RS.MA-04",
            questions=("INC-03",),
            covered="Who must be told about a serious incident, and how quickly, is written down (Ex2).",
            left_out=(
                "Whether the status of every ongoing incident is tracked and validated (Ex1).",
                "Whether escalation happens as written: the question asks only whether it is written down.",
            ),
        ),
        "RS.MA-05": PartialCoverage(
            code="RS.MA-05",
            questions=("INC-04",),
            covered=(
                "The incident response plan says when an incident moves from containment to "
                "recovery, and who decides (Ex1)."
            ),
            left_out=(
                "Whether the operational disruption that recovery can cause is taken into account (Ex2).",
            ),
        ),
        "RC.RP-02": PartialCoverage(
            code="RC.RP-02",
            questions=("BCM-03",),
            covered="An agreed order for restoring systems, based on how critical they are, exists and is followed (Ex1).",
            left_out=(
                "Whether planned recovery actions change when needs and resources are reassessed (Ex2).",
                "Recovery time and recovery point objectives (RTO/RPO) in the recovery plan (Aligo, Q2).",
                "The last real recovery or exercise, with its date and result (Aligo, Q2).",
            ),
        ),
    },
}


def partial_coverage(kb_version: str, code: str, control_status: str | None = None) -> PartialCoverage | None:
    """What a result of `code` leaves out under `kb_version`, or None when it covers the subcategory.

    With a status, only results that make a claim are marked (not assessed and not applicable are not).
    """
    if control_status is not None and control_status not in MARKED_STATUSES:
        return None
    return PARTIAL_COVERAGE.get(kb_version, {}).get(code)
