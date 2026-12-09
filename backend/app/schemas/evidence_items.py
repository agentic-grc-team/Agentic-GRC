"""One representation for every kind of assessment evidence (AGRC-182, AGRC-183)."""

from datetime import datetime
from typing import Any, Literal, get_args
from uuid import UUID

from pydantic import BaseModel, Field

# Where the evidence comes from.
#   interview_answer  a participant's answer that an agent decision for the control cites
#   document_passage  a passage of an uploaded document that is about the control (HU-12, computed)
#   document_link     an uploaded document that a member linked to the control
#   document_answer   an answer proposed from a document passage (HU-13), still proposed or accepted
#   tenant_check      a Microsoft 365 identity check of the newest tenant snapshot (HU-28)
EvidenceSourceType = Literal[
    "interview_answer",
    "document_passage",
    "document_link",
    "document_answer",
    "tenant_check",
]

# How much the item can be relied on. It never says the control is implemented.
#   proposed         found automatically, nobody has confirmed it
#   stated           said or confirmed by the assessed organization
#   linked           a file attached to the control by a member; nobody has verified its content
#   observed         read from the organization's own configuration
#   expert_verified  an Aligo consultant or administrator verified it in expert review (AGRC-269);
#                    only a linked file can be verified so far
EvidenceAssurance = Literal["proposed", "stated", "linked", "observed", "expert_verified"]

EvidenceOrigin = Literal["representative", "consultant", "agent", "system"]

EVIDENCE_SOURCE_TYPES: tuple[str, ...] = get_args(EvidenceSourceType)


class EvidenceItem(BaseModel):
    # Stable key of the item: "<source_type>:<id>[:<detail>]". Unique within one assessment.
    item_id: str
    source_type: EvidenceSourceType
    assurance: EvidenceAssurance
    origin: EvidenceOrigin
    organization_id: UUID
    assessment_id: UUID
    # Every source keeps only the assessment's in-scope controls.
    assessment_control_id: UUID
    control_code: str
    # Trace-schema reference to the original source (interview_turn:, document_span:, tenant_configuration:).
    reference: str
    content: str
    outcome: str | None = None
    confidence: float | None = None
    author_user_id: UUID | None = None
    collected_at: datetime | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class EvidenceItemsRead(BaseModel):
    organization_id: UUID
    assessment_id: UUID
    items: list[EvidenceItem]
    counts: dict[str, int]
    # In-scope controls the document matcher has no terms for, so it never finds passages for them.
    controls_without_terms: list[str]
