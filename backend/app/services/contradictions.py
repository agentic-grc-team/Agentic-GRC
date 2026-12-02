"""Contradictions between the evidence sources of each control (HU-14, AGRC-186 / AGRC-187).

Built on the evidence items (AGRC-182). For each in-scope control it takes what every kind of source
says about the control and flags the pairs that disagree:

* the interview: the status the agent concluded from the organization's answers (newest decision);
* the documents: a document passage about the control means the organization's policy requires it;
* the Microsoft 365 configuration: a check that passes or fails.

Rules, chosen to avoid false positives:

* "partially implemented", "not applicable", "not available" and a file that is only linked say nothing
  comparable, so they never take part in a contradiction.
* A passage with a negation or "optional" ("MFA is not required", "sin MFA") is ambiguous for a lexical
  matcher, so it is left out instead of being read as a requirement.
* Each document is compared once per control, through its strongest item: an accepted document
  answer, then a proposed one, then the passage with the highest confidence.
* A control with fewer than two kinds of comparable source is "insufficient_evidence", never a
  contradiction: missing evidence is not contradictory evidence.

It is a read model. Nothing is stored and nothing is changed: a flag is for the consultant to review,
and answers, results and reviews stay as they are.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AssessmentControl
from app.schemas.contradictions import (
    Contradiction,
    ContradictionSide,
    ControlConsistency,
)
from app.schemas.evidence_items import EvidenceItem
from app.services.evidence_items import EvidenceCollection, collect_evidence

DETECTOR_VERSION = "rule:contradiction-0.1"

_INTERVIEW_STANCE = {"implemented": "in_place", "not_implemented": "not_in_place"}
_TENANT_STANCE = {"pass": "in_place", "fail": "not_in_place"}
_NEGATION = re.compile(
    r"\b(not|no|never|without|nor|cannot|can't|isn't|aren't|doesn't|don't|won't|optional|"
    r"nunca|sin|ni|tampoco|opcional)\b|n't\b",
    re.IGNORECASE,
)
# Strongest document item first.
_DOCUMENT_RANK = {"document_answer:stated": 0, "document_answer:proposed": 1, "document_passage:proposed": 2}

_GROUP = {
    "interview_answer": "the interview",
    "document_passage": "documents",
    "document_answer": "documents",
    "tenant_check": "the Microsoft 365 configuration",
}


@dataclass(frozen=True)
class ContradictionReport:
    controls: list[ControlConsistency]

    @property
    def counts(self) -> dict[str, int]:
        verdicts = Counter(control.verdict for control in self.controls)
        return {
            "contradiction": verdicts.get("contradiction", 0),
            "consistent": verdicts.get("consistent", 0),
            "insufficient_evidence": verdicts.get("insufficient_evidence", 0),
            "contradictions": sum(len(control.contradictions) for control in self.controls),
        }


# Phrases with a negation word that still state a requirement ("without exception", "no later than").
# They are removed before the negation check so those passages keep counting (review of #117).
_NOT_A_NEGATION = re.compile(
    r"\b(without (any )?exceptions?|with no exceptions?|no exceptions?|(no|not) (later|more|less|fewer) than|"
    r"no matter|sin (ninguna )?excepci[oó]n(es)?|no m[aá]s (tarde )?de|no menos de|a m[aá]s tardar)\b",
    re.IGNORECASE,
)


def is_negated(text: str | None) -> bool:
    return bool(text and _NEGATION.search(_NOT_A_NEGATION.sub(" ", text)))


def detect_contradictions(
    db: Session,
    organization_id: UUID,
    assessment_id: UUID,
    *,
    control_code: str | None = None,
    collection: EvidenceCollection | None = None,
) -> ContradictionReport:
    """The consistency of the evidence of every in-scope control, or of one control.

    Pass `collection` when the caller already collected the assessment's evidence, to read it once.
    """
    statement = select(AssessmentControl).where(
        AssessmentControl.organization_id == organization_id,
        AssessmentControl.assessment_id == assessment_id,
        AssessmentControl.in_scope.is_(True),
    )
    if control_code is not None:
        statement = statement.where(AssessmentControl.control_code == control_code)
    controls = list(db.scalars(statement.order_by(AssessmentControl.control_code)))
    if not controls:
        return ContradictionReport(controls=[])

    if collection is None:
        collection = collect_evidence(db, organization_id, assessment_id, control_code=control_code)
    by_control: dict[str, list[EvidenceItem]] = {}
    for item in collection.items:
        by_control.setdefault(item.control_code, []).append(item)

    return ContradictionReport(
        controls=[_control_consistency(control, by_control.get(control.control_code, [])) for control in controls]
    )


def _control_consistency(control: AssessmentControl, items: list[EvidenceItem]) -> ControlConsistency:
    interview = _interview_side(items)
    documents = _document_sides(items)
    checks = [
        (item, _TENANT_STANCE[item.outcome])
        for item in items
        if item.source_type == "tenant_check" and item.outcome in _TENANT_STANCE
    ]

    contradictions: list[Contradiction] = []
    if interview is not None:
        answer, answer_stance = interview
        if answer_stance == "not_in_place":
            for document, _ in documents:
                contradictions.append(
                    _contradiction(
                        "answer_vs_document",
                        control.control_code,
                        (answer, answer_stance),
                        (document, "in_place"),
                        _answer_vs_document_summary(document),
                    )
                )
        for check, check_stance in checks:
            if check_stance != answer_stance:
                contradictions.append(
                    _contradiction(
                        "answer_vs_configuration",
                        control.control_code,
                        (answer, answer_stance),
                        (check, check_stance),
                        (
                            "The organization answered that the control is implemented, "
                            "but the Microsoft 365 check fails."
                            if answer_stance == "in_place"
                            else "The organization answered that the control is not implemented, "
                            "but the Microsoft 365 check passes."
                        ),
                    )
                )
    for document, _ in documents:
        for check, check_stance in checks:
            if check_stance == "not_in_place":
                contradictions.append(
                    _contradiction(
                        "document_vs_configuration",
                        control.control_code,
                        (document, "in_place"),
                        (check, check_stance),
                        (
                            "The document requires the control, but the Microsoft 365 configuration does not "
                            "enforce it."
                            if document.assurance == "stated"
                            else "A document passage about the control (an unconfirmed match) appears to "
                            "require it, but the Microsoft 365 configuration does not enforce it."
                        ),
                    )
                )

    compared = []
    if interview is not None:
        compared.append(interview[0].source_type)
    compared += sorted({document.source_type for document, _ in documents})
    if checks:
        compared.append("tenant_check")
    groups = {_GROUP[source_type] for source_type in compared}

    if contradictions:
        verdict, note = "contradiction", None
    elif len(groups) >= 2:
        verdict, note = "consistent", None
    else:
        verdict, note = "insufficient_evidence", _insufficient_note(items, groups)

    return ControlConsistency(
        control_code=control.control_code,
        assessment_control_id=control.id,
        verdict=verdict,
        compared_sources=compared,
        contradictions=contradictions,
        note=note,
    )


def _answer_vs_document_summary(document: EvidenceItem) -> str:
    if document.assurance == "stated":
        return (
            "The organization answered that the control is not implemented, but its confirmed document "
            "answer says the policy requires it: a written policy that may not be applied in practice."
        )
    return (
        "The organization answered that the control is not implemented, but a document passage about the "
        "control (an unconfirmed match) appears to require it: check whether the policy is applied in practice."
    )


def _interview_side(items: list[EvidenceItem]):
    """The answer behind the newest interview decision that says implemented or not implemented."""
    answers = [
        item
        for item in items
        if item.source_type == "interview_answer" and item.outcome in _INTERVIEW_STANCE
    ]
    if not answers:
        return None
    newest = max(
        answers,
        key=lambda item: (
            item.details.get("status_decided_at") or "",
            item.collected_at.isoformat() if item.collected_at else "",
            item.item_id,
        ),
    )
    return newest, _INTERVIEW_STANCE[newest.outcome]


def _document_text(item: EvidenceItem) -> str:
    # A document answer is checked on the passage it quotes, not on the representative's wording.
    if item.source_type == "document_answer":
        return item.details.get("excerpt") or item.content
    return item.content


def _document_sides(items: list[EvidenceItem]):
    """One item per document: its strongest unambiguous passage or answer about the control."""
    best: dict[str, EvidenceItem] = {}
    for item in items:
        rank = _DOCUMENT_RANK.get(f"{item.source_type}:{item.assurance}")
        if rank is None or is_negated(_document_text(item)):
            continue
        file_id = item.details.get("evidence_file_id")
        current = best.get(file_id)
        if current is None or (rank, -(item.confidence or 0), item.item_id) < (
            _DOCUMENT_RANK[f"{current.source_type}:{current.assurance}"],
            -(current.confidence or 0),
            current.item_id,
        ):
            best[file_id] = item
    return [(best[file_id], "in_place") for file_id in sorted(best)]


def _side(item: EvidenceItem, stance: str) -> ContradictionSide:
    return ContradictionSide(
        item_id=item.item_id,
        source_type=item.source_type,
        assurance=item.assurance,
        stance=stance,
        reference=item.reference,
        content=item.content,
        outcome=item.outcome,
    )


def _contradiction(kind, control_code, first, second, summary) -> Contradiction:
    first_side, second_side = _side(*first), _side(*second)
    return Contradiction(
        contradiction_id=f"{kind}:{first_side.item_id}|{second_side.item_id}",
        kind=kind,
        control_code=control_code,
        summary=summary,
        first=first_side,
        second=second_side,
    )


def _insufficient_note(items: list[EvidenceItem], groups: set[str]) -> str:
    if not items:
        return "No evidence about this control yet."
    if groups:
        return f"Only {next(iter(groups))} gives comparable evidence about this control."
    return (
        "The evidence about this control is not comparable "
        "(partial or unclear answers, unavailable checks, ambiguous passages or attachments only)."
    )
