"""Current maturity, target maturity and gap per in-scope subcategory (AGRC-190 / AGRC-192).

Rules (rule:maturity-0.1, provisional until Aligo confirms them; docs/design/maturity-model.md):

* Only final reviewed results are used, as in the compliance figure. A subcategory waiting for review
  is `pending_review`, a Not assessed one is `insufficient_information`, and a Not applicable one is
  excluded. None of them gets a level, so missing information never looks like a low score.
* A level set by a consultant on the final result always wins.
* Otherwise the level climbs only as far as the evidence supports it:
    0 Not performed  the final status is Not implemented
    1 Performed      Implemented or Partially implemented (partial never goes higher)
    2 Documented     Implemented, and a document of the organization supports it: a document answer
                     the representative confirmed, or a passage from a file attached to the subcategory
    3 Managed        Documented, and the practice is verified independently (a passing Microsoft 365
                     check, or a linked file a consultant verified in expert review, AGRC-269), with no
                     evidence pending and no contradiction between sources.
                     Linking a file is not verifying it, so an unverified link never raises the level.
  Levels 4 and 5 need measurement and continuous-improvement evidence that the assessment does not
  collect, so only a consultant sets them.
* The target is the consultant's target on the final result, or the provisional default (3).
* The gap is max(target - current, 0).
"""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy.orm import Session

from app.schemas.maturity import (
    DEFAULT_TARGET_LEVEL,
    MATURITY_LEVELS,
    ControlMaturity,
    FunctionMaturity,
    MaturityEvidence,
    MaturitySummary,
)
from app.schemas.report import Exclusion, FinalResult, PendingItem, ScopeItem
from app.services.contradictions import detect_contradictions, is_negated
from app.services.evidence_items import collect_evidence

FUNCTION_ORDER = ("GV", "ID", "PR", "DE", "RS", "RC")
_MAX_REFERENCES = 5


def maturity_evidence(db: Session, organization_id: UUID, assessment_id: UUID) -> dict[str, MaturityEvidence]:
    """What the evidence of each in-scope subcategory shows, keyed by subcategory code."""
    collection = collect_evidence(db, organization_id, assessment_id)
    consistency = {
        control.control_code: control
        for control in detect_contradictions(db, organization_id, assessment_id, collection=collection).controls
    }

    # Files a member attached to each control. A passage only documents the practice when its file was
    # attached to that control; an unconfirmed lexical match alone never does (review of #118).
    linked_files = {
        (item.control_code, item.details.get("evidence_file_id"))
        for item in collection.items
        if item.source_type == "document_link"
    }

    evidence: dict[str, MaturityEvidence] = {}
    for item in collection.items:
        entry = evidence.setdefault(item.control_code, MaturityEvidence())
        if _documents_the_practice(item, linked_files):
            entry.documented = True
            _add(entry.document_references, item.reference)
        elif item.source_type == "tenant_check" and item.outcome == "pass":
            entry.verified_practice = True
            _add(entry.verification_references, item.reference)
        elif item.source_type == "document_link" and item.assurance == "expert_verified":
            # AGRC-269: a consultant opened the linked file and verified that it supports the practice,
            # so it documents the practice and verifies it. A link nobody verified counts for neither.
            entry.documented = True
            entry.verified_practice = True
            entry.consultant_verified = True
            _add(entry.document_references, item.reference)
            _add(entry.verification_references, item.reference)

    for code, control in consistency.items():
        if control.contradictions:
            entry = evidence.setdefault(code, MaturityEvidence())
            entry.contradiction = True
            entry.contradiction_ids = [flag.contradiction_id for flag in control.contradictions]
    return evidence


def _documents_the_practice(item, linked_files: set) -> bool:
    """A confirmed document answer, or a passage from a file attached to the same control; never negated."""
    if item.source_type == "document_answer" and item.assurance == "stated":
        return not is_negated(item.details.get("excerpt") or item.content)
    if item.source_type == "document_passage":
        attached = (item.control_code, item.details.get("evidence_file_id")) in linked_files
        return attached and not is_negated(item.content)
    return False


def _add(references: list[str], reference: str) -> None:
    if reference not in references and len(references) < _MAX_REFERENCES:
        references.append(reference)


def assess_maturity(
    scope: Iterable[ScopeItem],
    results: Iterable[FinalResult],
    exclusions: Iterable[Exclusion],
    pending: Iterable[PendingItem],
    evidence: dict[str, MaturityEvidence] | None = None,
) -> MaturitySummary:
    """Maturity of every subcategory in scope, from its final result and its evidence."""
    evidence = evidence or {}
    final = {result.code: result for result in results}
    excluded = {exclusion.code for exclusion in exclusions}
    waiting = {item.code: item for item in pending}

    controls: list[ControlMaturity] = []
    for item in sorted(scope, key=lambda scope_item: scope_item.code):
        if item.code in excluded:
            controls.append(
                ControlMaturity(
                    code=item.code,
                    title=item.title,
                    state="not_applicable",
                    control_status="not_applicable",
                    reasons=["Not applicable: excluded from maturity and from the averages."],
                )
            )
        elif item.code in final:
            controls.append(_from_result(item, final[item.code], evidence.get(item.code, MaturityEvidence())))
        else:
            reason = waiting[item.code].reason_label if item.code in waiting else "No final result."
            controls.append(
                ControlMaturity(
                    code=item.code,
                    title=item.title,
                    state="pending_review",
                    reasons=[f"No level until the result is final: {reason}"],
                )
            )
    return _summary(controls)


def _from_result(item: ScopeItem, result: FinalResult, evidence: MaturityEvidence) -> ControlMaturity:
    status = result.control_status
    if status == "not_assessed" and result.maturity_current is None:
        return ControlMaturity(
            code=item.code,
            title=item.title,
            state="insufficient_information",
            control_status=status,
            reasons=[f"Not assessed: {result.not_assessed_reason or 'no reason given'}. No level is derived."],
        )

    reasons: list[str] = []
    references: list[str] = []
    requires_review = False
    if result.maturity_current is not None:
        current, basis = result.maturity_current, "consultant"
        reasons.append("Level set by the consultant on the final result.")
    else:
        basis = "rule"
        current, reasons, references = _derived_level(status, result.evidence_pending, evidence)
        if evidence.contradiction:
            requires_review = True
            reasons.append("The sources of this subcategory contradict each other: review before relying on the level.")
            references += [f"contradiction:{flag}" for flag in evidence.contradiction_ids]
        if result.evidence_pending:
            requires_review = True

    if result.maturity_target is not None:
        target, target_basis = result.maturity_target, "consultant"
    else:
        target, target_basis = DEFAULT_TARGET_LEVEL, "provisional_default"
        reasons.append(f"Target: provisional default {DEFAULT_TARGET_LEVEL} ({MATURITY_LEVELS[DEFAULT_TARGET_LEVEL]}).")

    return ControlMaturity(
        code=item.code,
        title=item.title,
        state="assessed",
        control_status=status,
        current=current,
        current_label=MATURITY_LEVELS[current],
        current_basis=basis,
        target=target,
        target_label=MATURITY_LEVELS[target],
        target_basis=target_basis,
        gap=max(target - current, 0),
        requires_review=requires_review,
        reasons=reasons,
        references=references,
    )


def _derived_level(status: str, evidence_pending: bool, evidence: MaturityEvidence):
    if status == "not_implemented":
        return 0, ["Final status Not implemented: the practice is not performed (level 0)."], []
    if status == "partially_implemented":
        return 1, ["Final status Partially implemented: performed for part of the scope, so at most 1 Performed."], []

    reasons = ["Final status Implemented: the practice is performed (level 1)."]
    references: list[str] = []
    if not evidence.documented:
        reasons.append(
            "No confirmed document answer, no passage from a file attached to this subcategory and no "
            "file verified by a consultant, so at most 1 Performed."
        )
        return 1, reasons, references

    reasons.append(
        "A confirmed document answer, a passage from a file attached to this subcategory or a file "
        "verified by a consultant: 2 Documented."
    )
    references += evidence.document_references
    blockers = []
    if not evidence.verified_practice:
        blockers.append(
            "no independent verification (a passing Microsoft 365 check or a file verified by a consultant)"
        )
    if evidence_pending:
        blockers.append("requested evidence is still pending")
    if evidence.contradiction:
        blockers.append("the sources contradict each other")
    if blockers:
        reasons.append(f"Not 3 Managed: {'; '.join(blockers)}.")
        return 2, reasons, references

    verifier = "a consultant verified a linked file" if evidence.consultant_verified else "a passing Microsoft 365 check"
    reasons.append(
        f"The practice is verified independently ({verifier}): 3 Managed. Levels 4 and 5 are set by a consultant."
    )
    references += evidence.verification_references
    return 3, reasons, references


def _average(values: list[int]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _summary(controls: list[ControlMaturity]) -> MaturitySummary:
    assessed = [control for control in controls if control.state == "assessed"]
    by_function = []
    for function in FUNCTION_ORDER:
        rows = [control for control in assessed if control.code.startswith(f"{function}.")]
        if rows:
            by_function.append(
                FunctionMaturity(
                    function=function,
                    assessed=len(rows),
                    average_current=_average([row.current for row in rows]),
                    average_target=_average([row.target for row in rows]),
                    below_target=sum(1 for row in rows if row.gap),
                )
            )
    return MaturitySummary(
        controls=controls,
        assessed=len(assessed),
        not_applicable=sum(1 for control in controls if control.state == "not_applicable"),
        insufficient_information=sum(1 for control in controls if control.state == "insufficient_information"),
        pending_review=sum(1 for control in controls if control.state == "pending_review"),
        below_target=sum(1 for control in assessed if control.gap),
        average_current=_average([control.current for control in assessed]),
        average_target=_average([control.target for control in assessed]),
        average_gap=_average([control.gap for control in assessed]),
        by_function=by_function,
    )
