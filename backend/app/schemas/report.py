from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.maturity import MaturityEvidence, MaturitySummary

ControlStatus = Literal[
    "implemented",
    "partially_implemented",
    "not_implemented",
    "not_assessed",
    "not_applicable",
]
AuthorActor = Literal["agent", "aligo_consultant"]
ReviewOutcome = Literal["accepted", "modified", "rejected"]
AssessmentStatus = Literal["draft", "in_progress", "awaiting_review", "completed"]
EvidenceSourceType = Literal[
    "interview_turn", "document_span", "tenant_configuration", "prior_phase_evidence"
]
EvidenceNature = Literal["intent", "implementation", "attestation"]

ASSESSMENT_STATUS_LABELS: dict[str, str] = {
    "draft": "Draft",
    "in_progress": "In progress",
    "awaiting_review": "Awaiting review",
    "completed": "Completed",
}

STATUS_LABELS: dict[str, str] = {
    "implemented": "Implemented",
    "partially_implemented": "Partially implemented",
    "not_implemented": "Not implemented",
    "not_assessed": "Not assessed",
    "not_applicable": "Not applicable",
}

PENDING_REASON_LABELS: dict[str, str] = {
    "awaiting_review": "Awaiting expert review",
    "rejected_awaiting_new_version": "Rejected by reviewer — consultant version pending",
    "modified_awaiting_consultant_version": "Modified by reviewer — consultant version pending",
    "no_result": "Not yet assessed",
}


class OrganizationInfo(BaseModel):
    id: UUID
    name: str
    sector: str  # human label, e.g. "Financial services"
    size: str  # human label, e.g. "51-250 employees"


class AssessmentInfo(BaseModel):
    id: UUID
    title: str
    framework: str = "NIST CSF 2.0"
    kb_version: str
    status: AssessmentStatus
    started_at: datetime | None = None
    completed_at: datetime | None = None


class EvidenceReference(BaseModel):
    source_type: EvidenceSourceType
    reference: str  # e.g. "Access Control Policy v2.pdf, p. 4, §3.2"
    excerpt: str | None = None  # short quoted text, max 300 chars
    nature: EvidenceNature

    @field_validator("excerpt")
    @classmethod
    def validate_excerpt(cls, v: str | None) -> str | None:
        if v is not None and len(v) > 300:
            raise ValueError("Excerpt must not exceed 300 characters")
        return v


# "verified": a consultant verified the linked file in expert review (AGRC-269). Passages and
# document answers are never verified this way, so they stay "not_verified".
LinkedEvidenceVerification = Literal["not_verified", "verified"]

LINKED_EVIDENCE_VERIFICATION_LABELS: dict[str, str] = {
    "not_verified": "Not yet verified by Aligo",
    "verified": "Verified by Aligo",
}


class LinkedEvidenceFile(BaseModel):
    """A file the organization uploaded and linked to a control (evidence_control_links).

    Only metadata goes to the report: never the extracted text. A linked file supports a result
    without changing its evidence_pending flag, verified or not.
    """

    id: UUID  # the evidence file's id: stable even when the same file is uploaded twice
    file_name: str
    file_type: str  # extension in upper case, e.g. "PDF"
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    uploaded_at: datetime
    linked_at: datetime  # when the file was linked to the control
    # True when the file was linked after the result was reviewed, so the reviewer did not see it.
    added_after_review: bool = False
    verification: LinkedEvidenceVerification = "not_verified"
    verification_label: str = LINKED_EVIDENCE_VERIFICATION_LABELS["not_verified"]
    verified_at: datetime | None = None  # AGRC-269: when a consultant verified it


class ResultReview(BaseModel):
    outcome: ReviewOutcome
    reviewer_name: str
    reviewed_at: datetime
    comment: str = ""


class ResultVersion(BaseModel):
    """One immutable version of the result for one control (mirrors control_results in schema v0.3)."""

    version_no: int = Field(ge=1)
    author_actor: AuthorActor
    author_name: str | None = None  # required when author_actor == "aligo_consultant"
    control_status: ControlStatus
    explanation: str
    justification: str | None = (
        None  # required (non-blank) when control_status == "not_applicable"
    )
    not_assessed_reason: str | None = (
        None  # required (non-blank) when control_status == "not_assessed"
    )
    confidence: float | None = Field(default=None, ge=0, le=1)
    evidence: list[EvidenceReference] = []
    evidence_pending: bool = (
        False  # True = status rests on an attestation not yet validated
    )
    created_at: datetime
    review: ResultReview | None = None  # only meaningful for agent versions
    maturity_current: int | None = Field(
        default=None, ge=1, le=5
    )  # set by a consultant; None = derive by rule
    maturity_target: int | None = Field(default=None, ge=1, le=5)

    @model_validator(mode="after")
    def validate_version_constraints(self) -> "ResultVersion":
        if self.author_actor == "aligo_consultant":
            if not self.author_name or not self.author_name.strip():
                raise ValueError(
                    "author_name is required and must not be blank when author_actor is aligo_consultant"
                )

        if self.control_status == "not_applicable":
            if not self.justification or not self.justification.strip():
                raise ValueError(
                    "justification is required and must not be blank when control_status is not_applicable"
                )

        if self.control_status == "not_assessed":
            if not self.not_assessed_reason or not self.not_assessed_reason.strip():
                raise ValueError(
                    "not_assessed_reason is required and must not be blank when control_status is not_assessed"
                )

        if self.review is not None and self.author_actor != "agent":
            raise ValueError("review is only allowed when author_actor is agent")

        return self


class ControlInScope(BaseModel):
    code: str = Field(pattern=r"^(GV|ID|PR|DE|RS|RC)\.[A-Z]{2}-\d{2}$")
    title: str
    versions: list[ResultVersion] = []  # any order; builder sorts by version_no
    linked_evidence: list[
        LinkedEvidenceFile
    ] = []  # files linked to the control, oldest first

    @model_validator(mode="after")
    def validate_unique_versions(self) -> "ControlInScope":
        version_nos = [v.version_no for v in self.versions]
        if len(version_nos) != len(set(version_nos)):
            raise ValueError(f"Control {self.code} has duplicate version_no values.")
        return self


TenantCheckOutcome = Literal["pass", "fail", "not_available"]

TENANT_CHECK_OUTCOME_LABELS: dict[str, str] = {
    "pass": "Pass",
    "fail": "Fail",
    "not_available": "Not available",
}

TENANT_CHECK_TITLES: dict[str, str] = {
    "mfa_required": "MFA is required for all users",
    "global_admin_count": "Number of Global Administrators",
    "inactive_accounts": "Accounts inactive for 90+ days",
    "mfa_registration": "Accounts without an MFA method",
}

TENANT_SOURCE_LABELS: dict[str, str] = {
    "microsoft_graph": "Microsoft Graph",
    "sample": "Sample data (not a real tenant)",
}


class TenantSettingReference(BaseModel):
    reference: str  # tenant_configuration:<snapshot_id>/<path>
    excerpt: str | None = None


class TenantCheckEvidence(BaseModel):
    """One identity check over the snapshot (AGRC-162). It is evidence only: it never sets a status."""

    check_id: str
    title: str
    control_code: str
    outcome: TenantCheckOutcome
    outcome_label: str
    summary: str
    settings: list[
        TenantSettingReference
    ] = []  # the snapshot settings the result came from


class TenantEvidence(BaseModel):
    """Microsoft 365 configuration evidence from the assessment's newest snapshot (AGRC-161/162/163)."""

    snapshot_id: UUID
    collected_at: datetime
    source: Literal["microsoft_graph", "sample"]
    source_label: str
    tenant_name: str | None = None
    checks: list[TenantCheckEvidence] = []  # sorted by control code


PriorityReviewAction = Literal["changed", "confirmed"]


class GapPriorityReview(BaseModel):
    """AGRC-276: a consultant changed or confirmed the priority of a gap in this assessment.

    Aligo, 7 December 2026 (Q3): the consultant may change a priority within an assessment, with
    a written reason kept in the trace; severity cannot be edited; priorities, risks and
    recommendations stay provisional until a consultant confirms them. A confirmation keeps the
    rule's priority. The review applies to the result version it was made on and to the rule's
    priority at that time: if either changes, the review no longer applies and the gap shows the
    rule's priority again, provisional.
    """

    action: PriorityReviewAction
    rule_priority: str
    priority: str
    reason: str | None = None
    result_version: int = Field(ge=1)
    reviewed_by: str
    reviewed_at: datetime


class ReportInput(BaseModel):
    organization: OrganizationInfo
    assessment: AssessmentInfo
    controls: list[ControlInScope]
    is_demo_data: bool = False
    tenant_evidence: TenantEvidence | None = None
    # What the evidence of each subcategory shows, by code (AGRC-192). Empty: maturity uses statuses only.
    maturity_evidence: dict[str, MaturityEvidence] = {}
    # AGRC-278: for a control whose latest version is an agent result, the status each interview
    # question closed with, read from that result's own trace (control code -> question code ->
    # status). Empty for a control whose latest version a consultant wrote.
    question_statuses: dict[str, dict[str, str]] = {}
    # AGRC-276: the newest priority review of each control in this assessment, by control code.
    priority_reviews: dict[str, GapPriorityReview] = {}


FinalBasis = Literal["accepted_agent_result", "consultant_version"]
PendingReason = Literal[
    "awaiting_review",
    "rejected_awaiting_new_version",
    "modified_awaiting_consultant_version",
    "no_result",
]


class PartialAssessment(BaseModel):
    """AGRC-277: the status rests on part of the subcategory (Aligo's Q1 condition)."""

    label: str = "Partially assessed"
    questions: list[str]
    covered: str
    left_out: list[str]


class FinalResult(BaseModel):
    code: str
    title: str
    control_status: ControlStatus
    status_label: str  # from STATUS_LABELS
    basis: FinalBasis
    reviewed_by: str  # reviewer_name (accepted) or author_name (consultant version)
    reviewed_at: datetime  # review.reviewed_at or version.created_at
    explanation: str
    not_assessed_reason: str | None = None
    evidence: list[EvidenceReference] = []
    linked_evidence: list[LinkedEvidenceFile] = []
    evidence_pending: bool = False
    maturity_current: int | None = (
        None  # from the final version, when a consultant set it
    )
    maturity_target: int | None = None
    # AGRC-277: set when the knowledge base assesses only part of this subcategory.
    partial_assessment: PartialAssessment | None = None


class PendingItem(BaseModel):
    code: str
    title: str
    reason: PendingReason
    reason_label: str  # see 5.3


class Exclusion(BaseModel):
    code: str
    title: str
    justification: str
    reviewed_by: str
    reviewed_at: datetime


COMPLIANCE_PARTIAL_WEIGHT = 0.5
COMPLIANCE_DEFINITION = (
    "Compliance = (Implemented + 0.5 × Partially implemented) / "
    "(Implemented + Partially implemented + Not implemented), over final reviewed results only. "
    "Not applicable exclusions, Not assessed results and controls pending review are left out of "
    "both numerator and denominator and are reported next to the figure."
)


class ComplianceSummary(BaseModel):
    """One compliance figure for the assessment (HU-23), with everything needed to explain it.

    Only final reviewed results count. When no final result is Implemented, Partially implemented or
    Not implemented, the figure is unavailable (value_pct None), never 0% or 100%.
    """

    available: bool
    value_pct: float | None = (
        None  # numerator / denominator * 100, rounded to 1 decimal
    )
    numerator: float = 0.0  # implemented + 0.5 * partially_implemented
    denominator: int = 0  # implemented + partially_implemented + not_implemented
    implemented: int = 0
    partially_implemented: int = 0
    not_implemented: int = 0
    excluded_not_applicable: int = 0  # final exclusions, outside the figure
    not_assessed: int = 0  # final results marked not assessed, outside the figure
    pending: int = 0  # controls without a final result yet, outside the figure
    definition: str = COMPLIANCE_DEFINITION


class ReportSummary(BaseModel):
    controls_in_scope: int
    finalized: int  # final results + exclusions
    pending: int
    final_with_evidence_pending: int = 0
    partially_assessed: int = 0  # AGRC-277: final results that rest on part of their subcategory
    coverage_pct: float  # finalized / controls_in_scope * 100, rounded to 1 decimal; 0.0 if no controls
    status_counts: dict[
        str, int
    ]  # keys: implemented, partially_implemented, not_implemented, not_assessed (always all 4, zero if none). Excludes not_applicable.
    compliance: ComplianceSummary | None = None  # HU-23; always set by the builder


class ScopeItem(BaseModel):
    code: str
    title: str


class ReportView(BaseModel):
    organization: OrganizationInfo
    assessment: AssessmentInfo
    generated_at: datetime
    is_demo_data: bool
    scope: list[
        ScopeItem
    ]  # code + title only, sorted by code. Never include versions (drafts must not leak).
    results: list[FinalResult]  # sorted by control code
    pending: list[PendingItem]  # sorted by control code
    exclusions: list[Exclusion]  # sorted by control code
    summary: ReportSummary
    tenant_evidence: TenantEvidence | None = (
        None  # None until a Microsoft 365 snapshot is collected
    )
    maturity: MaturitySummary | None = None  # AGRC-193; always set by the builder


REPORT_EXPORT_FORMAT = "agentic-grc.assessment-report"
# 1.5 added the reviewed gap, risk and remediation list; 1.6 adds verified linked files (AGRC-269).
# AGRC-275: languages the PDF can be rendered and signed in. The data is the same in both.
ReportLanguage = Literal["en", "es"]

REPORT_EXPORT_VERSION = "1.7"  # 1.7 adds partially assessed results (AGRC-277)


ComparisonChange = Literal["improved", "declined", "unchanged", "not_comparable"]
ComparisonWarningCode = Literal[
    "current_not_completed",
    "framework_differs",
    "kb_version_differs",
    "scope_differs",
    "compliance_unavailable",
]


class ComparedAssessment(BaseModel):
    id: UUID
    title: str
    status: AssessmentStatus
    completed_at: datetime | None = None
    framework: str
    kb_version: str
    compliance: ComplianceSummary


class ComparisonWarning(BaseModel):
    code: ComparisonWarningCode
    message: str


class ComparisonScope(BaseModel):
    added: list[str] = []  # control codes only in the current assessment
    removed: list[str] = []  # control codes only in the previous assessment
    common: int = 0


class ControlComparison(BaseModel):
    code: str
    title: str
    # Final status, or "pending" when the control has no final result in that assessment.
    previous_status: str
    current_status: str
    change: ComparisonChange


class AssessmentComparison(BaseModel):
    """Current assessment against an earlier completed one of the same organization (HU-24)."""

    current: ComparedAssessment
    previous: ComparedAssessment
    # Percentage points, current minus previous, rounded to 1 decimal. None when either is unavailable.
    compliance_change_pct: float | None = None
    warnings: list[ComparisonWarning] = []
    scope: ComparisonScope
    changed_controls: int = 0  # controls in both assessments whose status changed
    controls: list[
        ControlComparison
    ] = []  # controls in both assessments, sorted by code


class ComparisonCandidate(BaseModel):
    id: UUID
    title: str
    completed_at: datetime
    framework: str
    kb_version: str


class ReportExport(BaseModel):
    """Structured export of a report view (HU-21). Same content as the preview and the PDF."""

    export_format: Literal["agentic-grc.assessment-report"] = REPORT_EXPORT_FORMAT
    export_version: Literal["1.7"] = REPORT_EXPORT_VERSION
    report: ReportView
    comparison: AssessmentComparison | None = None  # only when ?compare_with= is given
    # The typed GapList is built from this exact ReportView at the endpoint. Kept at the top level
    # to preserve the existing report.results path for consumers of earlier export versions.
    # GapList lives in schemas/gaps.py, which imports ReportView from this module; typing it here
    # directly would create a circular import. The endpoint validates it before serialization.
    gap_list: dict | None = None


SignedReportStatus = Literal["active", "revoked"]
ReportVerificationResult = Literal["valid", "modified", "revoked", "invalid_signature"]


class SignedReportSummary(BaseModel):
    report_id: UUID
    assessment_id: UUID
    version_no: int = Field(ge=1)
    status: SignedReportStatus
    finalized_by: str
    signed_at: datetime
    key_id: str
    pdf_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    fingerprint: str
    verification_url: str
    revoked_at: datetime | None = None
    revocation_reason: str | None = None
    language: ReportLanguage = "en"  # AGRC-275: the language the PDF was signed in
    certificate_sha256: str | None = None


class FinalizeSignedReportRequest(BaseModel):
    approval_name: str = Field(min_length=1, max_length=200)

    @field_validator("approval_name")
    @classmethod
    def validate_approval_name(cls, value: str) -> str:
        name = value.strip()
        if not name or any(not char.isprintable() for char in name):
            raise ValueError("Enter the approving consultant's name.")
        return name


class RevokeSignedReportRequest(BaseModel):
    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 3:
            raise ValueError("Revocation reason must contain at least 3 characters.")
        return normalized


class SignedReportState(BaseModel):
    """The signature of the report in one PDF language (AGRC-275).

    `latest` and `active` are the newest signed and newest active versions in `language`, so the
    PDF downloaded in that language is the active signed one, or an unsigned draft when `active`
    is empty. `signed_languages` lists every language that has an active signed PDF.
    """

    signing_available: bool
    can_finalize: bool
    language: ReportLanguage = "en"
    latest: SignedReportSummary | None = None
    active: SignedReportSummary | None = None
    is_outdated: bool = False
    signed_languages: list[ReportLanguage] = Field(default_factory=list)
    certificate_signing: bool = False


class ReportSignatureStamp(BaseModel):
    report_id: UUID
    version_no: int = Field(ge=1)
    finalized_by: str
    signed_at: datetime
    key_id: str
    verification_url: str
    approval_name: str | None = None


class ReportVerification(BaseModel):
    report_id: UUID
    version_no: int = Field(ge=1)
    language: ReportLanguage = "en"
    status: SignedReportStatus
    signed_at: datetime
    key_id: str
    expected_fingerprint: str
    revoked_at: datetime | None = None
    revocation_reason: str | None = None
    uploaded_fingerprint: str | None = None
    result: ReportVerificationResult | None = None
