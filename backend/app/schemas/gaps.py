"""Response of the gap list (HU-17): the gaps of an assessment ordered by criticality."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.report import (
    ControlStatus,
    EvidenceReference,
    FinalBasis,
    GapPriorityReview,
    LinkedEvidenceFile,
    ReportView,
)
from app.schemas.risk_plan import RemediationByRisk
from app.schemas.roadmap import RemediationRoadmap


class GapRisk(BaseModel):
    name: str
    # Extreme, High, Medium or Low. None for a risk named in Aligo's guide whose severity Aligo has
    # not given yet: it is shown as pending, never invented (AGRC-202).
    severity: str | None = None


class GapRemediation(BaseModel):
    """HU-18: what to do about the gap and why, from the provisional template of its control."""

    # The issue (consequence of the gap) and the requirement (target state) are a matched pair.
    statement: str
    issue: str
    requirement: str
    task: str
    task_description: str
    # Ordered steps. A partially implemented control gets steps that start from what exists.
    how_to: list[str]
    dependency: str  # People, Process or Technology
    time_horizon: str  # Short term, Mid term or Long term
    # The proof that will show the gap is closed (the KB evidence examples of the control's question).
    evidence_to_close: list[str]
    # Cites the control, its status and KB question, the recommended task, the HU-17 priority reason
    # and the input that showed the gap: the reviewed result (version, explanation) and its evidence.
    justification: str


class Gap(BaseModel):
    control_code: str
    control_title: str
    control_status: ControlStatus
    status_label: str
    # False when the control has no classification rule: no priority or risks are invented.
    classified: bool
    priority: str | None = None
    risks: list[GapRisk] = []
    reason: str | None = None
    # The control result the gap is based on: its version and how it became final.
    result_version: int
    basis: FinalBasis
    explanation: str
    evidence_pending: bool = False
    # HU-16: the evidence behind the result, or an explicit statement that there is none. Files
    # linked after the review are listed (marked added_after_review) but do not count against evidence_absent.
    evidence: list[EvidenceReference] = []
    linked_evidence: list[LinkedEvidenceFile] = []
    evidence_absent: bool
    # HU-18: null when the gap is not classified or its control has no remediation template, so no
    # recommendation is invented. The recommendation never changes the status, priority or risks.
    remediation: GapRemediation | None = None
    # True when no recommendation could be produced: a person must decide what to do about the gap.
    remediation_needs_review: bool
    # AGRC-276: the consultant's change or confirmation of the priority, when one applies. Left out
    # of the JSON when there is none, so the digests of reports signed before it stay the same.
    priority_review: GapPriorityReview | None = Field(default=None, exclude_if=lambda value: value is None)


class GapList(BaseModel):
    organization_id: UUID
    assessment_id: UUID
    generated_at: datetime
    rules_id: str
    rules_version: str
    rules_provisional: bool
    # HU-18: the remediation templates the recommendations come from. Every recommendation is
    # preliminary until a consultant reviews it, and provisional until Aligo confirms the templates.
    remediation_rules_id: str
    remediation_rules_version: str
    remediation_rules_provisional: bool
    gaps: list[Gap]
    # Controls without a final result yet (no result, awaiting review, or rejected or modified and
    # waiting for a new version). They are not gaps until a consultant has confirmed them.
    pending_controls: int


class GapAnalysisRunRead(BaseModel):
    id: UUID
    organization_id: UUID
    assessment_id: UUID
    trigger: str
    requested_by_user_id: UUID | None
    # AGRC-272: whether the caller started this run, so the history can say "you" without naming others.
    requested_by_you: bool = False
    created_at: datetime
    gap_count: int
    gap_list: GapList


class ReportPreview(ReportView):
    """The report page's data: the report view plus the gap list built from that same view.

    The PDF and JSON exports also carry the same reviewed gap analysis.
    """

    gap_list: GapList
    # AGRC-274: the gap list's actions as a roadmap, in the same order as the CSV export.
    roadmap: RemediationRoadmap
    # AGRC-281: the recommendations grouped by risk level, with the risks they mitigate.
    remediation_by_risk: RemediationByRisk


PRIORITY_VALUES = ("Critical", "High", "Medium", "Low")
PRIORITY_REASON_MAX_LENGTH = 1000


class GapPriorityReviewRequest(BaseModel):
    """AGRC-276: the consultant's priority for one gap. Only the priority: severity is fixed.

    The same priority as the rule confirms it (a reason is optional); another priority changes
    it and needs a written reason.
    """

    model_config = ConfigDict(extra="forbid")

    priority: str
    reason: str | None = Field(default=None, max_length=PRIORITY_REASON_MAX_LENGTH)

    @field_validator("priority")
    @classmethod
    def known_priority(cls, value: str) -> str:
        if value not in PRIORITY_VALUES:
            raise ValueError("priority must be one of: " + ", ".join(PRIORITY_VALUES) + ".")
        return value

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None
