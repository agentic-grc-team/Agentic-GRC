"""Answers proposed from uploaded documents, and the representative's decision on them (HU-13)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.db.models import ANSWER_MAX_CHARS
from app.schemas.passage_matches import PassageLocator
from app.schemas.report import LinkedEvidenceVerification

ProposalState = Literal["proposed", "confirmed", "corrected", "rejected", "superseded"]
ProposalAction = Literal["confirm", "correct", "reject"]


class AnswerProposalRead(BaseModel):
    id: UUID
    organization_id: UUID
    assessment_id: UUID
    assessment_control_id: UUID
    control_code: str
    control_title: str
    evidence_file_id: UUID
    file_name: str
    # document_span:<file id>[#page=<n>], the reference format of traces and evidence_refs.
    reference: str
    locator: PassageLocator
    excerpt: str
    proposed_text: str
    match_confidence: float
    matcher_version: str
    prompt_id: str
    prompt_version: str
    # A document says what is intended. It never proves that the control is implemented, and
    # accepting a proposal does not verify the document.
    evidence_nature: Literal["intent"] = "intent"
    verification: LinkedEvidenceVerification = "not_verified"
    state: ProposalState
    # The representative's statement: set only when they confirmed or corrected the proposal.
    final_text: str | None
    decided_by_user_id: UUID | None
    decided_at: datetime | None
    created_at: datetime


class AnswerProposalDecision(BaseModel):
    action: ProposalAction
    # Only for "correct": the representative's own words.
    text: str | None = Field(default=None, max_length=ANSWER_MAX_CHARS)

    @model_validator(mode="after")
    def check_text(self) -> "AnswerProposalDecision":
        if self.action == "correct":
            if self.text is None or not self.text.strip():
                raise ValueError("A correction needs the corrected text.")
            self.text = self.text.strip()
        elif self.text is not None:
            raise ValueError("Only a correction can include text.")
        return self
