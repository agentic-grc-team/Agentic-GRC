"""Combining the answers of several questions that map to the same subcategory (AGRC-172).

Questions follow the client's topical modules, and their answers map many-to-many onto NIST CSF 2.0
subcategories: one question can inform several subcategories, and one subcategory can be informed
by several questions. Each question still closes with one status for the subcategories it maps to.
When a later question of the assessment maps to a subcategory that an earlier question already
assessed (in this session, or in an earlier one since AGRC-260), the agent proposes one status for that subcategory from all of those answers, instead of
letting the last answer replace the earlier ones.

The rules are conservative and provisional until Aligo confirms them:

1. Answers that agree give that status.
2. Only answers that assess the outcome (implemented, partially implemented, not implemented)
   decide the status. Implemented needs every one of them to be implemented, not implemented needs
   every one of them to be not implemented, and anything else is partially implemented.
3. An answer that is not applicable or not assessed does not change the status of the other
   answers, but it is named in the reason and the result goes to human review. An unanswered
   question is never silently counted as compliant or as non-compliant (Aligo's handover,
   07_cynomi_data_model/question_set_overview.md).
4. With no assessing answer: not applicable if every answer is not applicable, otherwise not
   assessed.
5. Answers that differ always go to human review. Detecting and recording contradictions between
   answers as such is HU-07 (consistency.py), which uses explicit rules instead of any difference.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .schemas import ControlStatus

RULE_ID = "rule:combined_answers"
RULE_VERSION = "0.1.0"

ASSESSING_STATUSES = (
    ControlStatus.implemented,
    ControlStatus.partially_implemented,
    ControlStatus.not_implemented,
)

STATUS_LABELS = {
    ControlStatus.implemented: "implemented",
    ControlStatus.partially_implemented: "partially implemented",
    ControlStatus.not_implemented: "not implemented",
    ControlStatus.not_applicable: "not applicable",
    ControlStatus.not_assessed: "not assessed",
}


@dataclass(frozen=True)
class Answer:
    """The status one question closed with, for the subcategories it maps to."""

    question_code: str
    status: ControlStatus
    confidence: float
    requires_human_review: bool


@dataclass(frozen=True)
class CombinedStatus:
    status: ControlStatus
    confidence: float  # the lowest confidence of the combined answers
    requires_human_review: bool
    reason: str  # which answers were combined and why they give this status


def combine_answers(answers: Sequence[Answer]) -> CombinedStatus:
    """One proposed status for a subcategory from every answer that maps to it, in question order."""
    if len(answers) < 2:
        raise ValueError("Combining needs the answers of at least two questions.")

    statuses = [answer.status for answer in answers]
    assessing = [status for status in statuses if status in ASSESSING_STATUSES]
    if assessing:
        if all(status is ControlStatus.implemented for status in assessing):
            status = ControlStatus.implemented
        elif all(status is ControlStatus.not_implemented for status in assessing):
            status = ControlStatus.not_implemented
        else:
            status = ControlStatus.partially_implemented
    elif all(status is ControlStatus.not_applicable for status in statuses):
        status = ControlStatus.not_applicable
    else:
        status = ControlStatus.not_assessed

    differ = len(set(statuses)) > 1
    return CombinedStatus(
        status=status,
        confidence=min(answer.confidence for answer in answers),
        requires_human_review=differ or any(answer.requires_human_review for answer in answers),
        reason=_reason(answers, status, differ, bool(assessing)),
    )


def _reason(answers: Sequence[Answer], status: ControlStatus, differ: bool, any_assessing: bool) -> str:
    listed = _join([f"{answer.question_code} ({STATUS_LABELS[answer.status]})" for answer in answers])
    sentences = [f"Combined the answers to {listed}."]
    if not differ:
        sentences.append(f"They agree: {STATUS_LABELS[status]}.")
        return " ".join(sentences)
    left_out = [answer.question_code for answer in answers if answer.status not in ASSESSING_STATUSES]
    if any_assessing and left_out:
        if len(left_out) == 1:
            verb = "does not assess the outcome, so it is"
        else:
            verb = "do not assess the outcome, so they are"
        sentences.append(f"{_join(left_out)} {verb} left out of the status.")
    sentences.append(
        f"The answers differ, so the proposed status is {STATUS_LABELS[status]} and it needs human review."
    )
    return " ".join(sentences)


def _join(items: Sequence[str]) -> str:
    if len(items) == 1:
        return items[0]
    return f"{', '.join(items[:-1])} and {items[-1]}"
