"""Data contracts for the interview agent.

Everything the LLM returns is validated against one of these models, so the
rest of the code never parses free text.
"""

from __future__ import annotations

import re
from datetime import date
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Knowledge base: versioned YAML files (app/services/knowledge_bases.py) until E0-03 exists
# ---------------------------------------------------------------------------


# Same pattern as CSF_CODE_REGEX in app/db/models.py (the agent package does not import the app).
CSF_SUBCATEGORY_CODE = re.compile(r"^(GV|ID|PR|DE|RS|RC)\.[A-Z]{2}-[0-9]{2}$")

# Aligo groups its topical modules into six blocks by who can answer them (handover,
# 02_assessment_process: A identity and workstation, B infrastructure and cloud, C detection,
# response and data, D governance and continuity, E people and assets, F development and AI).
InterviewBlock = Literal["A", "B", "C", "D", "E", "F"]


class ControlMapping(BaseModel):
    """One question-to-subcategory link. A question can map to several subcategories, and a
    subcategory can be mapped from several questions (many-to-many, AGRC-172).

    A mapping is provisional until the client confirms it; a confirmed one records the date.
    """

    node_code: str  # NIST CSF 2.0 subcategory, e.g. PR.AA-03
    justification: str  # why an answer to the question tells us something about the outcome
    confidence: float = Field(ge=0, le=1)
    confirmation: Literal["provisional", "client_confirmed"] = "provisional"
    confirmed_on: date | None = None

    @field_validator("node_code")
    @classmethod
    def check_node_code(cls, value: str) -> str:
        if not CSF_SUBCATEGORY_CODE.fullmatch(value):
            raise ValueError(f"{value!r} is not a NIST CSF 2.0 subcategory code (e.g. PR.AA-03).")
        return value

    @field_validator("justification")
    @classmethod
    def check_justification(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Every mapping needs a justification.")
        return value.strip()

    @model_validator(mode="after")
    def check_confirmation(self) -> ControlMapping:
        if self.confirmation == "client_confirmed" and self.confirmed_on is None:
            raise ValueError(f"The client-confirmed mapping to {self.node_code} needs confirmed_on.")
        if self.confirmation == "provisional" and self.confirmed_on is not None:
            raise ValueError(f"The provisional mapping to {self.node_code} cannot have confirmed_on.")
        return self


class Question(BaseModel):
    code: str
    module: str
    text: str  # business language, never the text of the standard
    intent: str  # what we actually need to learn (shown to the LLM, not the user)
    detail_needed: str  # what makes an affirmative answer "detailed"
    clarification: str  # static fallback explanation
    evidence_examples: list[str] = []
    mappings: list[ControlMapping] = Field(min_length=1)

    @model_validator(mode="after")
    def check_mappings(self) -> Question:
        codes = [mapping.node_code for mapping in self.mappings]
        if len(codes) != len(set(codes)):
            raise ValueError(f"Question {self.code} maps to the same subcategory more than once.")
        return self


class ConsistencyRule(BaseModel):
    """HU-07: an answer that says a practice is in place needs another practice to be in place too.

    If the participant says `question` is implemented or partially implemented, but every question in
    `requires_any` that was answered in the same interview is not implemented, the two answers
    cannot both be true. That is recorded as a contradiction for a consultant to review; no status
    is changed. A rule is provisional until the client confirms it, like a mapping.
    """

    id: str
    question: str
    requires_any: list[str] = Field(min_length=1)
    justification: str
    confirmation: Literal["provisional", "client_confirmed"] = "provisional"
    confirmed_on: date | None = None

    @field_validator("justification")
    @classmethod
    def check_justification(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Every consistency rule needs a justification.")
        return value.strip()

    @model_validator(mode="after")
    def check_rule(self) -> ConsistencyRule:
        if self.question in self.requires_any:
            raise ValueError(f"Consistency rule {self.id} makes {self.question} depend on itself.")
        if len(self.requires_any) != len(set(self.requires_any)):
            raise ValueError(f"Consistency rule {self.id} lists a required question more than once.")
        if self.confirmation == "client_confirmed" and self.confirmed_on is None:
            raise ValueError(f"The client-confirmed consistency rule {self.id} needs confirmed_on.")
        if self.confirmation == "provisional" and self.confirmed_on is not None:
            raise ValueError(f"The provisional consistency rule {self.id} cannot have confirmed_on.")
        return self


class KBModule(BaseModel):
    """A topical module of the questionnaire (Aligo's interview axis) and the block it belongs to."""

    name: str
    block: InterviewBlock


class DocumentAnswer(BaseModel):
    """An answer the organization accepted from one of its documents (HU-13, decision D2).

    The interview shows it to the participant and cites the document, but the interpreter never
    reads it: only what the participant types decides the next step, so a document cannot turn
    "I don't know" or "no" into a positive answer. A result reached with one goes to human review.
    """

    proposal_id: str
    state: Literal["confirmed", "corrected"]
    control_code: str
    file_name: str
    reference: str  # document_span:<file id>[#page=<n>]
    excerpt: str  # the passage as it is in the document
    text: str  # what the representative accepted: the proposal, or their own corrected words


class KnowledgeBase(BaseModel):
    kb_version: str
    title: str | None = None  # shown when the knowledge base of a new assessment is chosen
    is_provisional: bool = True
    language_code: str = "en"
    # The topical modules, in interview order. Optional: without them a question's module is free text.
    modules: list[KBModule] = []
    questions: list[Question] = Field(min_length=1)
    # HU-07: pairs of answers that cannot both be true. Optional.
    consistency_rules: list[ConsistencyRule] = []

    @model_validator(mode="after")
    def check_structure(self) -> KnowledgeBase:
        codes = [question.code for question in self.questions]
        repeated = sorted({code for code in codes if codes.count(code) > 1})
        if repeated:
            raise ValueError(f"Question codes must be unique: {', '.join(repeated)}.")
        rule_ids = [rule.id for rule in self.consistency_rules]
        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError("Consistency rule ids must be unique.")
        for rule in self.consistency_rules:
            unknown_questions = [code for code in [rule.question, *rule.requires_any] if code not in codes]
            if unknown_questions:
                raise ValueError(
                    f"Consistency rule {rule.id} names unknown questions: {', '.join(unknown_questions)}."
                )
        if self.modules:
            names = [module.name for module in self.modules]
            if len(names) != len(set(names)):
                raise ValueError("Module names must be unique.")
            unknown = sorted({q.module for q in self.questions} - set(names))
            if unknown:
                raise ValueError(f"Questions use modules that are not declared: {', '.join(unknown)}.")
            unused = [name for name in names if name not in {q.module for q in self.questions}]
            if unused:
                raise ValueError(f"Declared modules without questions: {', '.join(unused)}.")
        if not self.is_provisional:
            provisional = sorted(
                {
                    f"{question.code} -> {mapping.node_code}"
                    for question in self.questions
                    for mapping in question.mappings
                    if mapping.confirmation != "client_confirmed"
                }
            )
            if provisional:
                raise ValueError(
                    "A knowledge base marked as not provisional cannot contain provisional mappings: "
                    f"{', '.join(provisional)}."
                )
            provisional_rules = sorted(
                rule.id for rule in self.consistency_rules if rule.confirmation != "client_confirmed"
            )
            if provisional_rules:
                raise ValueError(
                    "A knowledge base marked as not provisional cannot contain provisional consistency "
                    f"rules: {', '.join(provisional_rules)}."
                )
        return self

    def get(self, code: str) -> Question:
        for q in self.questions:
            if q.code == code:
                return q
        raise KeyError(code)

    def subcategory_codes(self) -> set[str]:
        """Every NIST CSF 2.0 subcategory that at least one question maps to."""
        return {mapping.node_code for question in self.questions for mapping in question.mappings}


# ---------------------------------------------------------------------------
# What the LLM returns
# ---------------------------------------------------------------------------


class Intent(str, Enum):
    answer = "answer"
    clarification_request = "clarification_request"
    off_topic = "off_topic"


class AnswerCategory(str, Enum):
    yes = "yes"
    no = "no"
    partial = "partial"
    unsure = "unsure"
    not_applicable = "not_applicable"


class Specificity(str, Enum):
    detailed = "detailed"
    vague = "vague"


class AnswerInterpretation(BaseModel):
    """Interpretation of everything the participant said about ONE question."""

    intent: Intent
    category: AnswerCategory = AnswerCategory.unsure
    specificity: Specificity = Specificity.vague
    mentions_scope: bool = False
    mentions_evidence: bool = False
    summary: str = Field(description="One sentence paraphrasing the participant")
    key_quote: str = Field(
        default="",
        description="Short literal fragment of the participant's last message to reference in a follow-up",
    )
    rationale: str
    confidence: float = Field(ge=0, le=1)


class FollowUpQuestion(BaseModel):
    question: str


class Clarification(BaseModel):
    explanation: str


# ---------------------------------------------------------------------------
# Decisions made by deterministic code
# ---------------------------------------------------------------------------


class ControlStatus(str, Enum):
    implemented = "implemented"
    partially_implemented = "partially_implemented"
    not_implemented = "not_implemented"
    not_applicable = "not_applicable"
    not_assessed = "not_assessed"


class Action(str, Enum):
    clarify = "clarify"
    follow_up = "follow_up"
    close = "close"


class Missing(str, Enum):
    """What a follow-up has to obtain. Code decides WHAT to ask; the LLM decides HOW."""

    scope = "scope"
    evidence = "evidence"
    detail = "detail"
    gap = "gap"
    justification = "justification"
    knowledge_owner = "knowledge_owner"
    redirect = "redirect"


class NextStep(BaseModel):
    action: Action
    missing: Missing | None = None
    status: ControlStatus | None = None
    reason: str
    requires_human_review: bool = False
    rule_id: str  # recorded in the trace as the rule applied


class ControlResult(BaseModel):
    """Status proposed by the agent for one question. A draft until an expert reviews it."""

    question_code: str
    control_ids: list[str]  # NIST CSF 2.0 subcategories the question maps to
    status: ControlStatus
    is_preliminary: Literal[True] = True  # review state lives with the expert reviews, not here
    confidence: float = Field(ge=0, le=1)  # of the interpretation the status is based on
    reason: str
    summary: str
    follow_ups_used: int
    requires_human_review: bool
    evidence_pending: bool
    supporting_turns: list[int]  # sequence numbers of the participant turns
