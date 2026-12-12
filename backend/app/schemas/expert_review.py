from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.report import PartialAssessment
from app.schemas.contradictions import ControlConsistency
from app.schemas.evidence import EvidenceFileRead


ControlStatus = Literal[
    "implemented",
    "partially_implemented",
    "not_implemented",
    "not_applicable",
    "not_assessed",
]


class ReviewItem(BaseModel):
    result_id: str
    organization_id: str
    organization_name: str | None = None
    assessment_id: str
    assessment_title: str | None = None
    control_code: str
    control_title: str
    control_status: str
    maturity_current: int | None = None
    maturity_target: int | None = None
    confidence: float | None = None
    explanation: str
    evidence_summary: str
    requires_human_review: bool
    justification: str | None = None
    not_assessed_reason: str | None = None
    # AGRC-264: the reviewer rejected this result. Only a consultant version can finish the control.
    rejected: bool = False
    rejection_comment: str | None = None
    # AGRC-277: the knowledge base asks about only part of this subcategory (Aligo's Q1 condition).
    partial_assessment: PartialAssessment | None = None


class ReviewedItem(ReviewItem):
    outcome: Literal["accepted", "modified", "rejected"]
    review_comment: str
    reviewed_at: datetime
    resulting_result_id: str | None = None
    final_status: str | None = None
    final_explanation: str | None = None


class ReviewEvidenceSource(BaseModel):
    source_type: Literal["document_span", "interview_turn", "other"]
    reference: str
    excerpt: str | None = None
    from_transcript: bool = False
    document: EvidenceFileRead | None = None


class EvidenceVerificationRead(BaseModel):
    """AGRC-269: a consultant or administrator verified a linked file for this control."""

    verified_at: datetime
    # True when the caller verified it. Other reviewers are not named in expert review.
    verified_by_you: bool = False
    note: str | None = None


class LinkedDocumentRead(EvidenceFileRead):
    """A file linked to the control, with its verification if a consultant verified it."""

    verification: EvidenceVerificationRead | None = None


class EvidenceVerificationRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class EvidenceVerificationResponse(BaseModel):
    result_id: str
    evidence_file_id: UUID
    verification: EvidenceVerificationRead | None = None


class ReviewEvidence(BaseModel):
    result_id: str
    evidence_pending: bool
    sources: list[ReviewEvidenceSource] = Field(default_factory=list)
    linked_documents: list[LinkedDocumentRead] = Field(default_factory=list)
    skipped_source_count: int = 0
    # HU-14: whether the sources of this control agree. A flag to review; it never changes the result.
    consistency: ControlConsistency | None = None


class ModifiedResult(BaseModel):
    control_status: ControlStatus
    explanation: str
    justification: str | None = None
    not_assessed_reason: str | None = None
    # AGRC-192: the consultant's maturity on Aligo's 1-5 scale. Left out: keep the reviewed version's
    # level. null: clear it, so the provisional rule (rule:maturity-0.1) or the default target applies.
    maturity_current: int | None = Field(default=None, ge=1, le=5)
    maturity_target: int | None = Field(default=None, ge=1, le=5)

    @field_validator(
        "explanation",
        "justification",
        "not_assessed_reason",
    )
    @classmethod
    def trim_text(cls, value: str | None) -> str | None:
        if value is None:
            return None

        return value.strip()

    @model_validator(mode="after")
    def validate_modified_result(self):
        if not self.explanation:
            raise ValueError(
                "An explanation is required for a modified result."
            )

        if (
            self.control_status == "not_applicable"
            and not self.justification
        ):
            raise ValueError(
                "A justification is required for not_applicable."
            )

        if (
            self.control_status == "not_assessed"
            and not self.not_assessed_reason
        ):
            raise ValueError(
                "A reason is required for not_assessed."
            )

        if self.control_status == "not_applicable" and (
            self.maturity_current is not None or self.maturity_target is not None
        ):
            raise ValueError(
                "A not_applicable result has no maturity."
            )

        return self


class ReviewDecision(BaseModel):
    outcome: Literal["accepted", "modified", "rejected"]
    comment: str = ""
    modified_result: ModifiedResult | None = None
    # AGRC-270: the consultant's maturity while accepting the agent's result (Aligo's 1-5 scale).
    # A modified result carries its levels in modified_result instead (AGRC-192).
    maturity_current: int | None = Field(default=None, ge=1, le=5)
    maturity_target: int | None = Field(default=None, ge=1, le=5)

    @field_validator("comment")
    @classmethod
    def trim_comment(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_decision(self):
        if self.outcome in ("modified", "rejected") and not self.comment:
            raise ValueError(
                "A review comment is required when modifying or rejecting a result."
            )

        if self.outcome == "modified":
            if self.modified_result is None:
                raise ValueError(
                    "A modified result is required for a modified decision."
                )
        elif self.modified_result is not None:
            raise ValueError(
                "Only a modified decision can include a modified result."
            )

        if self.outcome != "accepted" and (
            self.maturity_current is not None or self.maturity_target is not None
        ):
            raise ValueError(
                "Maturity levels go in the modified result; a rejection has none."
            )

        return self


class ReviewDecisionResponse(BaseModel):
    result_id: str
    outcome: Literal["accepted", "modified", "rejected"]
    comment: str
    message: str
