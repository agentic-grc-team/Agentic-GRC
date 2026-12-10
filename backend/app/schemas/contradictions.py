"""Contradictions between evidence sources of one control (HU-14, AGRC-186)."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.evidence_items import EvidenceAssurance, EvidenceSourceType

# What each source says about the control:
#   in_place      the answer says it is implemented, the document requires it, or the tenant check passes
#   not_in_place  the answer says it is not implemented, or the tenant check fails
Stance = Literal["in_place", "not_in_place"]

#   answer_vs_document       the organization said "no", but its document requires the control
#   answer_vs_configuration  the answer and the Microsoft 365 configuration disagree
#   document_vs_configuration the document requires it, but the configuration does not enforce it
#   answer_vs_answer         two answers of the same interview cannot both be true (HU-07)
ContradictionKind = Literal[
    "answer_vs_document", "answer_vs_configuration", "document_vs_configuration", "answer_vs_answer"
]

#   contradiction           at least two sources disagree
#   consistent              at least two kinds of source say something about the control and agree
#   insufficient_evidence   fewer than two kinds of source say something: nothing to compare
ConsistencyVerdict = Literal["contradiction", "consistent", "insufficient_evidence"]


class ContradictionSide(BaseModel):
    item_id: str
    source_type: EvidenceSourceType
    assurance: EvidenceAssurance
    stance: Stance
    # Trace reference to the original source, as in the evidence items.
    reference: str
    content: str
    outcome: str | None = None


class Contradiction(BaseModel):
    # Stable key: "<kind>:<first item_id>|<second item_id>".
    contradiction_id: str
    kind: ContradictionKind
    control_code: str
    summary: str
    first: ContradictionSide
    second: ContradictionSide


class ControlConsistency(BaseModel):
    control_code: str
    assessment_control_id: UUID | None = None
    verdict: ConsistencyVerdict
    # Source types that said something comparable about the control.
    compared_sources: list[EvidenceSourceType] = Field(default_factory=list)
    contradictions: list[Contradiction] = Field(default_factory=list)
    # Why there is nothing to compare, when the verdict is insufficient_evidence.
    note: str | None = None


class ContradictionsRead(BaseModel):
    organization_id: UUID
    assessment_id: UUID
    detector_version: str
    # A flag for the consultant to review. It never changes an answer, a result or a review.
    controls: list[ControlConsistency]
    counts: dict[str, int]
