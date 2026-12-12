import logging
from datetime import datetime, timezone
from typing import Protocol
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    Assessment,
    AssessmentControl,
    ControlResult,
    ControlResultReview,
    DecisionTraceRecord,
    EvidenceControlLink,
    EvidenceFile,
    Organization,
    TenantCheckResult,
    TenantConfigurationSnapshot,
)
from app.schemas.report import (
    TENANT_CHECK_OUTCOME_LABELS,
    TENANT_CHECK_TITLES,
    TENANT_SOURCE_LABELS,
    AssessmentInfo,
    ControlInScope,
    EvidenceReference,
    GapPriorityReview,
    LINKED_EVIDENCE_VERIFICATION_LABELS,
    LinkedEvidenceFile,
    OrganizationInfo,
    ReportInput,
    ResultReview,
    ResultVersion,
    TenantCheckEvidence,
    TenantEvidence,
    TenantSettingReference,
)
from app.services.maturity import maturity_evidence

logger = logging.getLogger(__name__)

DEMO_ASSESSMENT_ID = UUID("00000000-0000-4000-8000-000000000014")
CONSULTANT_DISPLAY_NAME = "Aligo consultant"


class ReportDataSource(Protocol):
    def load(self, db: Session | None, organization_id: UUID, assessment_id: UUID) -> ReportInput | None:
        """Return the report input, or None if the assessment does not exist for that organization."""
        ...


class DemoReportSource:
    def load(self, db: Session | None, organization_id: UUID, assessment_id: UUID) -> ReportInput | None:
        if assessment_id != DEMO_ASSESSMENT_ID:
            return None
        if db is None:
            return None

        org = db.get(Organization, organization_id)
        if org is None:
            return None

        org_info = OrganizationInfo(
            id=organization_id,
            name=org.name,
            sector=org.industry_sector.label,
            size=org.organization_size.label,
        )

        assessment_info = AssessmentInfo(
            id=DEMO_ASSESSMENT_ID,
            title="Identity and access — demo assessment",
            framework="NIST CSF 2.0",
            kb_version="kb-demo-0.1",
            status="awaiting_review",
            started_at=datetime(2026, 1, 15, 9, 0, 0, tzinfo=timezone.utc),
            completed_at=None,
        )

        controls = [
            ControlInScope(
                code="PR.AA-01",
                title="Identities and credentials for authorized users, services, and hardware are managed by the organization",
                versions=[
                    ResultVersion(
                        version_no=1,
                        author_actor="agent",
                        control_status="implemented",
                        explanation="Identities and credentials are centrally managed through corporate directory services and single sign-on.",
                        confidence=0.92,
                        evidence=[
                            EvidenceReference(
                                source_type="document_span",
                                reference="Access Control Policy v2.pdf, p. 4, §3.2",
                                excerpt="All employee and service identities must be provisioned and maintained in the primary identity directory.",
                                nature="intent",
                            ),
                            EvidenceReference(
                                source_type="tenant_configuration",
                                reference="Okta Admin Console - Directory Integrations",
                                excerpt="Automated provisioning enabled with daily directory synchronization.",
                                nature="implementation",
                            ),
                        ],
                        evidence_pending=False,
                        created_at=datetime(2026, 1, 16, 10, 0, 0, tzinfo=timezone.utc),
                        review=ResultReview(
                            outcome="accepted",
                            reviewer_name="Aligo Consultant (demo)",
                            reviewed_at=datetime(2026, 1, 17, 14, 0, 0, tzinfo=timezone.utc),
                            comment="Identity governance controls and configuration evidence confirmed.",
                        ),
                    ),
                ],
            ),
            ControlInScope(
                code="PR.AA-03",
                title="Users, services, and hardware are authenticated",
                versions=[
                    ResultVersion(
                        version_no=1,
                        author_actor="agent",
                        control_status="implemented",
                        explanation="Multi-factor authentication is configured across identity provider policies.",
                        confidence=0.88,
                        created_at=datetime(2026, 1, 16, 10, 30, 0, tzinfo=timezone.utc),
                        review=ResultReview(
                            outcome="modified",
                            reviewer_name="Aligo Consultant (demo)",
                            reviewed_at=datetime(2026, 1, 17, 14, 30, 0, tzinfo=timezone.utc),
                            comment="MFA covers standard users but admin account enforcement is incomplete.",
                        ),
                    ),
                    ResultVersion(
                        version_no=2,
                        author_actor="aligo_consultant",
                        author_name="Aligo Consultant (demo)",
                        control_status="partially_implemented",
                        explanation="MFA is enforced for standard users; however, MFA covers only part of admin accounts on legacy infrastructure.",
                        evidence=[
                            EvidenceReference(
                                source_type="tenant_configuration",
                                reference="Azure AD Conditional Access Policy Report",
                                excerpt="Legacy administrative portals allow single-factor authentication.",
                                nature="implementation",
                            ),
                        ],
                        evidence_pending=False,
                        created_at=datetime(2026, 1, 17, 15, 0, 0, tzinfo=timezone.utc),
                    ),
                ],
            ),
            ControlInScope(
                code="PR.AA-05",
                title="Access permissions, entitlements, and authorizations are defined in a policy, managed, enforced, and reviewed",
                versions=[
                    ResultVersion(
                        version_no=1,
                        author_actor="agent",
                        control_status="implemented",
                        explanation="Access control policy defines entitlement assignment and periodic review workflows.",
                        confidence=0.75,
                        evidence=[
                            EvidenceReference(
                                source_type="interview_turn",
                                reference="GRC Lead Interview, Turn 12",
                                excerpt="We perform quarterly user access reviews across all critical databases.",
                                nature="attestation",
                            ),
                        ],
                        evidence_pending=True,
                        created_at=datetime(2026, 1, 16, 11, 0, 0, tzinfo=timezone.utc),
                        review=None,
                    ),
                ],
            ),
            ControlInScope(
                code="ID.AM-01",
                title="Inventories of hardware managed by the organization are maintained",
                versions=[
                    ResultVersion(
                        version_no=1,
                        author_actor="agent",
                        control_status="not_implemented",
                        explanation="No active hardware inventory system was discovered in the uploaded artifacts.",
                        confidence=0.60,
                        created_at=datetime(2026, 1, 16, 11, 30, 0, tzinfo=timezone.utc),
                        review=ResultReview(
                            outcome="rejected",
                            reviewer_name="Aligo Consultant (demo)",
                            reviewed_at=datetime(2026, 1, 17, 16, 0, 0, tzinfo=timezone.utc),
                            comment="Rejected: Asset tracking is handled in Snipe-IT; evidence was omitted during interview.",
                        ),
                    ),
                ],
            ),
            ControlInScope(
                code="PR.PS-06",
                title="Secure software development practices are integrated, and their performance is monitored throughout the software development life cycle",
                versions=[
                    ResultVersion(
                        version_no=1,
                        author_actor="aligo_consultant",
                        author_name="Aligo Consultant (demo)",
                        control_status="not_applicable",
                        explanation="The organization operates as a service provider using third-party SaaS applications exclusively.",
                        justification="organization does not develop software in-house",
                        created_at=datetime(2026, 1, 17, 16, 30, 0, tzinfo=timezone.utc),
                    ),
                ],
            ),
            ControlInScope(
                code="DE.CM-01",
                title="Networks and network services are monitored to find potentially adverse events",
                versions=[],
            ),
        ]

        return ReportInput(
            organization=org_info,
            assessment=assessment_info,
            controls=controls,
            is_demo_data=True,
        )


class DbReportSource:
    def load(
        self, db: Session | None, organization_id: UUID, assessment_id: UUID
    ) -> ReportInput | None:
        if db is None:
            return None

        # 1. Filter by BOTH ids so another organization's assessment can never be read.
        assessment = db.scalar(
            select(Assessment).where(
                Assessment.id == assessment_id,
                Assessment.organization_id == organization_id,
            )
        )
        if assessment is None:
            return None

        # 2. Organization
        org = db.get(Organization, organization_id)
        if org is None:
            return None

        org_info = OrganizationInfo(
            id=organization_id,
            name=org.name,
            sector=org.industry_sector.label,
            size=org.organization_size.label,
        )

        # 3. AssessmentInfo
        if assessment.framework_code == "NIST-CSF":
            framework = "NIST CSF " + assessment.framework_version
        else:
            framework = f"{assessment.framework_code} {assessment.framework_version}"

        assessment_info = AssessmentInfo(
            id=assessment.id,
            title=assessment.title,
            framework=framework,
            kb_version=assessment.kb_version,
            status=assessment.status,
            started_at=assessment.started_at,
            completed_at=assessment.completed_at,
        )

        # 4. Controls in scope (ordered by control_code)
        controls = list(
            db.scalars(
                select(AssessmentControl)
                .where(
                    AssessmentControl.organization_id == organization_id,
                    AssessmentControl.assessment_id == assessment_id,
                    AssessmentControl.in_scope.is_(True),
                )
                .order_by(AssessmentControl.control_code)
            )
        )

        # 5. Results and reviews in bulk (no per-control queries).
        control_ids = [c.id for c in controls]
        if control_ids:
            results = list(
                db.scalars(
                    select(ControlResult)
                    .where(
                        ControlResult.organization_id == organization_id,
                        ControlResult.assessment_id == assessment_id,
                        ControlResult.assessment_control_id.in_(control_ids),
                    )
                    .order_by(ControlResult.assessment_control_id, ControlResult.version_no)
                )
            )
        else:
            results = []

        result_ids = [r.id for r in results]
        if result_ids:
            reviews = list(
                db.scalars(
                    select(ControlResultReview).where(
                        ControlResultReview.organization_id == organization_id,
                        ControlResultReview.assessment_id == assessment_id,
                        ControlResultReview.control_result_id.in_(result_ids),
                    )
                )
            )
        else:
            reviews = []

        reviews_by_result_id = {rev.control_result_id: rev for rev in reviews}

        # 6. Map each ControlResult to ResultVersion
        versions_by_control_id: dict[UUID, list[ResultVersion]] = {c.id: [] for c in controls}

        for result in results:
            # Reports go to the client: show a neutral label, never the consultant's email. Use a display name here once users have one.
            author_name = (
                CONSULTANT_DISPLAY_NAME if result.author_actor == "aligo_consultant" else None
            )

            review = None
            rev = None
            if result.author_actor == "agent":
                rev = reviews_by_result_id.get(result.id)
                if rev is not None:
                    review = ResultReview(
                        outcome=rev.outcome,
                        reviewer_name=CONSULTANT_DISPLAY_NAME,
                        reviewed_at=rev.reviewed_at,
                        comment=rev.comment or "",
                    )

            evidence_items: list[EvidenceReference] = []
            for item in (result.evidence_refs or []):
                # Warnings name the result and the failing fields only: evidence text must not end up in logs.
                if not isinstance(item, dict):
                    logger.warning(
                        "Skipping evidence reference in result %s: expected an object, got %s",
                        result.id,
                        type(item).__name__,
                    )
                    continue
                try:
                    raw_excerpt = item.get("excerpt")
                    if raw_excerpt is not None and isinstance(raw_excerpt, str) and len(raw_excerpt) > 300:
                        raw_excerpt = raw_excerpt[:297] + "..."
                    ev = EvidenceReference(
                        source_type=item.get("source_type"),
                        reference=item.get("reference"),
                        excerpt=raw_excerpt,
                        nature=item.get("nature"),
                    )
                    evidence_items.append(ev)
                except ValidationError as exc:
                    logger.warning(
                        "Skipping invalid evidence reference in result %s: invalid fields %s",
                        result.id,
                        sorted({".".join(str(part) for part in error["loc"]) for error in exc.errors()}),
                    )

            version = ResultVersion(
                version_no=result.version_no,
                author_actor=result.author_actor,
                author_name=author_name,
                control_status=result.control_status,
                explanation=result.explanation,
                justification=result.justification,
                not_assessed_reason=result.not_assessed_reason,
                confidence=float(result.confidence) if result.confidence is not None else None,
                evidence=evidence_items,
                evidence_pending=bool(result.evidence_pending),
                created_at=result.created_at,
                review=review,
                # AGRC-270: levels set while accepting live on the review, since accepting keeps
                # the agent's version, which has none.
                maturity_current=(
                    result.maturity_current
                    if result.maturity_current is not None or rev is None or rev.outcome != "accepted"
                    else rev.maturity_current
                ),
                maturity_target=(
                    result.maturity_target
                    if result.maturity_target is not None or rev is None or rev.outcome != "accepted"
                    else rev.maturity_target
                ),
            )

            if result.assessment_control_id in versions_by_control_id:
                versions_by_control_id[result.assessment_control_id].append(version)

        linked_by_control_id = _linked_evidence_by_control(
            db, organization_id, assessment_id, control_ids
        )

        controls_in_scope = [
            ControlInScope(
                code=control.control_code,
                title=control.control_title,
                versions=versions_by_control_id[control.id],
                linked_evidence=linked_by_control_id.get(control.id, []),
            )
            for control in controls
        ]

        # 7. Return ReportInput
        return ReportInput(
            organization=org_info,
            assessment=assessment_info,
            controls=controls_in_scope,
            is_demo_data=False,
            tenant_evidence=_tenant_evidence(db, organization_id, assessment_id),
            maturity_evidence=maturity_evidence(db, organization_id, assessment_id) if controls else {},
            question_statuses=_question_statuses(db, organization_id, assessment_id, controls, results),
            priority_reviews=priority_reviews(db, organization_id, assessment_id),
        )


# AGRC-276: the trace output of a consultant's priority review (a finding_generated trace).
PRIORITY_REVIEW_KIND = "priority_review"


def priority_reviews(
    db: Session, organization_id: UUID, assessment_id: UUID
) -> dict[str, GapPriorityReview]:
    """The newest priority review of each control in the assessment (AGRC-276).

    The trace is the record: each review is a finding_generated trace by a consultant, so the
    history of changes and confirmations stays in the trace, and the newest one counts. The report
    names the reviewer as "Aligo consultant", like the result reviews.
    """
    rows = db.execute(
        select(DecisionTraceRecord.control_ids, DecisionTraceRecord.output, DecisionTraceRecord.created_at)
        .where(
            DecisionTraceRecord.organization_id == organization_id,
            DecisionTraceRecord.assessment_id == assessment_id,
            DecisionTraceRecord.decision_type == "finding_generated",
            DecisionTraceRecord.actor_type == "aligo_consultant",
            DecisionTraceRecord.output["kind"].astext == PRIORITY_REVIEW_KIND,
        )
        .order_by(DecisionTraceRecord.created_at, DecisionTraceRecord.id)
    ).all()
    reviews: dict[str, GapPriorityReview] = {}
    for control_ids, output, created_at in rows:
        if len(control_ids) != 1:
            continue
        try:
            reviews[control_ids[0]] = GapPriorityReview(
                action=output["action"],
                rule_priority=output["rule_priority"],
                priority=output["priority"],
                reason=output.get("reason"),
                result_version=output["result_version"],
                reviewed_by=CONSULTANT_DISPLAY_NAME,
                reviewed_at=created_at,
            )
        except (KeyError, TypeError, ValidationError):
            logger.warning("Skipping a malformed priority review trace for %s", control_ids[0])
    return reviews


def _tenant_evidence(db: Session, organization_id: UUID, assessment_id: UUID) -> TenantEvidence | None:
    """Identity check results of the assessment's newest Microsoft 365 snapshot, if there is one.

    Only the outcome, summary and setting references go to the report: the snapshot's user lists stay
    in the database, where only administrators and consultants can read them.
    """
    snapshot = db.scalars(
        select(TenantConfigurationSnapshot)
        .where(
            TenantConfigurationSnapshot.organization_id == organization_id,
            TenantConfigurationSnapshot.assessment_id == assessment_id,
        )
        .order_by(TenantConfigurationSnapshot.collected_at.desc(), TenantConfigurationSnapshot.id)
        .limit(1)
    ).first()
    if snapshot is None:
        return None
    results = db.scalars(
        select(TenantCheckResult)
        .where(
            TenantCheckResult.organization_id == organization_id,
            TenantCheckResult.snapshot_id == snapshot.id,
        )
        .order_by(TenantCheckResult.control_code, TenantCheckResult.check_id)
    ).all()
    return TenantEvidence(
        snapshot_id=snapshot.id,
        collected_at=snapshot.collected_at,
        source=snapshot.source,
        source_label=TENANT_SOURCE_LABELS.get(snapshot.source, snapshot.source),
        tenant_name=((snapshot.data or {}).get("tenant") or {}).get("display_name"),
        checks=[
            TenantCheckEvidence(
                check_id=result.check_id,
                title=TENANT_CHECK_TITLES.get(result.check_id, result.check_id),
                control_code=result.control_code,
                outcome=result.outcome,
                outcome_label=TENANT_CHECK_OUTCOME_LABELS[result.outcome],
                summary=result.summary,
                settings=[
                    TenantSettingReference(reference=item["ref"], excerpt=item.get("excerpt"))
                    for item in result.sources or []
                ],
            )
            for result in results
        ],
    )


def _question_statuses(
    db: Session,
    organization_id: UUID,
    assessment_id: UUID,
    controls: list[AssessmentControl],
    results: list[ControlResult],
) -> dict[str, dict[str, str]]:
    """The status each interview question closed with, behind each control's latest result (AGRC-278).

    Read from the result's own status_assessed trace: a combined result (csf-0.3) lists every
    question it combined in combined_from, and an answer to one question names its question_code.
    Only the latest version counts, as it is the one the report shows. A version a consultant
    wrote is the consultant's own finding, so its control is left out.
    """
    latest: dict[UUID, ControlResult] = {}
    for result in results:  # ordered by control and version, so the last one is the latest
        latest[result.assessment_control_id] = result
    trace_by_code = {
        control.control_code: latest[control.id].trace_id
        for control in controls
        if control.id in latest
        and latest[control.id].author_actor == "agent"
        and latest[control.id].trace_id is not None
    }
    if not trace_by_code:
        return {}
    outputs = dict(
        db.execute(
            select(DecisionTraceRecord.id, DecisionTraceRecord.output).where(
                DecisionTraceRecord.organization_id == organization_id,
                DecisionTraceRecord.assessment_id == assessment_id,
                DecisionTraceRecord.id.in_(set(trace_by_code.values())),
            )
        ).all()
    )
    statuses = {}
    for code, trace_id in trace_by_code.items():
        answers = _answers_in_trace(outputs.get(trace_id))
        if answers:
            statuses[code] = answers
    return statuses


def _answers_in_trace(output: object) -> dict[str, str]:
    """Question code -> status in a status_assessed trace output; empty when it names none."""
    if not isinstance(output, dict):
        return {}
    combined = output.get("combined_from")
    items = combined if isinstance(combined, list) else [output]
    answers = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        code, status = item.get("question_code"), item.get("status")
        if isinstance(code, str) and isinstance(status, str):
            answers[code] = status
    return answers


def _linked_evidence_by_control(
    db: Session, organization_id: UUID, assessment_id: UUID, control_ids: list[UUID]
) -> dict[UUID, list[LinkedEvidenceFile]]:
    """Files linked to each control in scope, oldest first, in one query.

    Both the link and the file are filtered by organization, so a file of another tenant can never
    appear. Only metadata is read: the extracted text stays out of the report.
    """
    if not control_ids:
        return {}
    rows = db.execute(
        select(
            EvidenceControlLink.assessment_control_id,
            EvidenceFile.id,
            EvidenceFile.original_filename,
            EvidenceFile.file_extension,
            EvidenceFile.size_bytes,
            EvidenceFile.sha256,
            EvidenceFile.created_at,
            EvidenceControlLink.created_at,
            EvidenceControlLink.verified_at,
        )
        .join(
            EvidenceFile,
            (EvidenceFile.id == EvidenceControlLink.evidence_file_id)
            & (EvidenceFile.organization_id == EvidenceControlLink.organization_id),
        )
        .where(
            EvidenceControlLink.organization_id == organization_id,
            EvidenceControlLink.assessment_id == assessment_id,
            EvidenceControlLink.assessment_control_id.in_(control_ids),
            EvidenceFile.organization_id == organization_id,
        )
        .order_by(EvidenceFile.created_at, EvidenceFile.original_filename, EvidenceFile.id)
    ).all()

    linked: dict[UUID, list[LinkedEvidenceFile]] = {}
    for control_id, file_id, file_name, extension, size_bytes, sha256, uploaded_at, linked_at, verified_at in rows:
        verification = "verified" if verified_at is not None else "not_verified"
        linked.setdefault(control_id, []).append(
            LinkedEvidenceFile(
                id=file_id,
                file_name=file_name,
                file_type=(extension or "").lstrip(".").upper() or "FILE",
                size_bytes=size_bytes,
                sha256=sha256,
                uploaded_at=uploaded_at,
                linked_at=linked_at,
                verification=verification,
                verification_label=LINKED_EVIDENCE_VERIFICATION_LABELS[verification],
                verified_at=verified_at,
            )
        )
    return linked


class CompositeReportSource:
    """Demo assessment outside production; real data otherwise."""

    def __init__(self, allow_demo: bool) -> None:
        self._demo = DemoReportSource()
        self._db = DbReportSource()
        self._allow_demo = allow_demo

    def load(
        self, db: Session | None, organization_id: UUID, assessment_id: UUID
    ) -> ReportInput | None:
        if assessment_id == DEMO_ASSESSMENT_ID:
            return self._demo.load(db, organization_id, assessment_id) if self._allow_demo else None
        return self._db.load(db, organization_id, assessment_id)


def get_report_source() -> ReportDataSource:
    settings = get_settings()
    return CompositeReportSource(
        allow_demo=settings.allow_demo_report and settings.app_environment != "production"
    )

