"""Every piece of evidence of an assessment in one shape, with its provenance (AGRC-182).

Evidence is stored in several places, each with its own format: interview turns cited by agent
decisions, uploaded files and their links to controls, passages found by the HU-12 matcher (never
stored), answers proposed from documents (HU-13) and Microsoft 365 check results. This module reads
them all and returns `EvidenceItem`s, so later steps (contradiction detection, maturity) can compare
sources without knowing where each one lives.

It is a read model: nothing is copied or stored, so it is never stale and existing data keeps working
as it is. Every query is filtered by organization and assessment.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import (
    AssessmentControl,
    AssessmentSession,
    DecisionTraceRecord,
    DecisionTraceSourceRecord,
    EvidenceAnswerProposal,
    EvidenceControlLink,
    EvidenceFile,
    InterviewTurn,
    OrganizationMembership,
    TenantCheckResult,
    TenantConfigurationSnapshot,
    User,
)
from app.schemas.evidence_items import EVIDENCE_SOURCE_TYPES, EvidenceItem
from app.services.evidence_links import document_reference
from app.services.m365.snapshots import snapshot_reference
from app.services.passage_matching import MATCHER_VERSION, find_passage_matches

# Proposal states that still count as evidence. Rejected and superseded proposals do not.
_PROPOSAL_ASSURANCE = {
    "proposed": "proposed",
    "confirmed": "stated",
    "corrected": "stated",
}
_EXPERT_ROLES = ("administrator", "consultant")


@dataclass(frozen=True)
class EvidenceCollection:
    items: list[EvidenceItem]
    controls_without_terms: list[str]

    @property
    def counts(self) -> dict[str, int]:
        counted = Counter(item.source_type for item in self.items)
        return {source_type: counted.get(source_type, 0) for source_type in EVIDENCE_SOURCE_TYPES}


def collect_evidence(
    db: Session,
    organization_id: UUID,
    assessment_id: UUID,
    *,
    control_code: str | None = None,
) -> EvidenceCollection:
    """All evidence of one assessment, or of one of its controls, ordered by control and source."""
    controls = {
        control.control_code: control
        for control in db.scalars(
            select(AssessmentControl).where(
                AssessmentControl.organization_id == organization_id,
                AssessmentControl.assessment_id == assessment_id,
                AssessmentControl.in_scope.is_(True),
            )
        )
    }
    passages = find_passage_matches(db, organization_id, assessment_id)

    items: list[EvidenceItem] = []
    items += _interview_answers(db, organization_id, assessment_id, controls)
    items += _document_passages(db, organization_id, assessment_id, passages.matches)
    items += _document_links(db, organization_id, assessment_id, controls)
    items += _document_answers(db, organization_id, assessment_id, controls)
    items += _tenant_checks(db, organization_id, assessment_id, controls)

    if control_code is not None:
        items = [item for item in items if item.control_code == control_code]
    order = {source_type: index for index, source_type in enumerate(EVIDENCE_SOURCE_TYPES)}
    items.sort(
        key=lambda item: (
            item.control_code,
            order[item.source_type],
            item.collected_at.isoformat() if item.collected_at else "",
            item.item_id,
        )
    )
    return EvidenceCollection(items=items, controls_without_terms=passages.controls_without_terms)


def _interview_answers(
    db: Session, organization_id: UUID, assessment_id: UUID, controls: dict[str, AssessmentControl]
) -> list[EvidenceItem]:
    """Participant answers cited by an agent decision about the control."""
    rows = db.execute(
        select(
            InterviewTurn,
            DecisionTraceRecord.id,
            DecisionTraceRecord.control_ids,
            DecisionTraceRecord.decision_type,
            DecisionTraceRecord.output,
            DecisionTraceRecord.created_at,
        )
        .join(
            AssessmentSession,
            and_(
                AssessmentSession.organization_id == InterviewTurn.organization_id,
                AssessmentSession.id == InterviewTurn.session_id,
            ),
        )
        .join(
            DecisionTraceSourceRecord,
            and_(
                DecisionTraceSourceRecord.organization_id == InterviewTurn.organization_id,
                DecisionTraceSourceRecord.interview_turn_id == InterviewTurn.id,
            ),
        )
        .join(
            DecisionTraceRecord,
            and_(
                DecisionTraceRecord.organization_id == DecisionTraceSourceRecord.organization_id,
                DecisionTraceRecord.id == DecisionTraceSourceRecord.trace_id,
            ),
        )
        .where(
            InterviewTurn.organization_id == organization_id,
            InterviewTurn.speaker == "participant",
            AssessmentSession.assessment_id == assessment_id,
            DecisionTraceRecord.assessment_id == assessment_id,
        )
    ).all()

    cited: dict[tuple[UUID, str], tuple[InterviewTurn, set[str]]] = {}
    # The newest status decision that cites the answer for the control: (decided_at, status).
    decided: dict[tuple[UUID, str], tuple] = {}
    for turn, trace_id, control_ids, decision_type, output, created_at in rows:
        for code in control_ids or []:
            if code not in controls:
                continue
            _, trace_ids = cited.setdefault((turn.id, code), (turn, set()))
            trace_ids.add(str(trace_id))
            status = (output or {}).get("status") if decision_type == "status_assessed" else None
            if isinstance(status, str) and ((turn.id, code) not in decided or decided[turn.id, code][0] < created_at):
                decided[turn.id, code] = (created_at, status)

    return [
        EvidenceItem(
            item_id=f"interview_answer:{turn.id}:{code}",
            source_type="interview_answer",
            assurance="stated",
            origin="representative",
            organization_id=organization_id,
            assessment_id=assessment_id,
            assessment_control_id=controls[code].id,
            control_code=code,
            reference=f"interview_turn:{turn.id}",
            content=turn.content,
            # The status the agent concluded from the answer, so it can be compared with other sources.
            outcome=decided[turn.id, code][1] if (turn.id, code) in decided else None,
            collected_at=turn.created_at,
            details={
                "status_decided_at": (
                    decided[turn.id, code][0].isoformat() if (turn.id, code) in decided else None
                ),
                "interview_turn_id": str(turn.id),
                "session_id": str(turn.session_id),
                "participant_id": str(turn.participant_id) if turn.participant_id else None,
                "trace_ids": sorted(trace_ids),
            },
        )
        for (_, code), (turn, trace_ids) in cited.items()
    ]


def _document_passages(db: Session, organization_id: UUID, assessment_id: UUID, matches) -> list[EvidenceItem]:
    """Every passage the HU-12 matcher finds, as proposed evidence (computed, never stored)."""
    file_ids = {match.evidence_file_id for match in matches}
    uploaded_at = (
        dict(
            db.execute(
                select(EvidenceFile.id, EvidenceFile.created_at).where(
                    EvidenceFile.organization_id == organization_id, EvidenceFile.id.in_(file_ids)
                )
            ).all()
        )
        if file_ids
        else {}
    )
    items = []
    for match in matches:
        passage = match.match.passage
        items.append(
            EvidenceItem(
                item_id=(
                    f"document_passage:{match.evidence_file_id}:{match.control_code}:"
                    f"{passage.char_start}-{passage.char_end}"
                ),
                source_type="document_passage",
                assurance="proposed",
                origin="system",
                organization_id=organization_id,
                assessment_id=assessment_id,
                assessment_control_id=match.assessment_control_id,
                control_code=match.control_code,
                reference=document_reference(match.evidence_file_id, passage.page),
                content=match.match.excerpt,
                confidence=match.match.confidence,
                collected_at=uploaded_at.get(match.evidence_file_id),
                details={
                    "evidence_file_id": str(match.evidence_file_id),
                    "file_name": match.file_name,
                    "page": passage.page,
                    "section": passage.section,
                    "char_start": passage.char_start,
                    "char_end": passage.char_end,
                    "matched_terms": list(match.match.matched_terms),
                    "matcher_version": MATCHER_VERSION,
                    "linked": match.linked,
                },
            )
        )
    return items


def _linker_roles(db: Session, organization_id: UUID, user_ids: set[UUID]) -> dict[UUID, str]:
    """Current role of each user who linked a file: platform administrators count as administrators."""
    if not user_ids:
        return {}
    roles = dict(
        db.execute(
            select(OrganizationMembership.user_id, OrganizationMembership.role).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id.in_(user_ids),
                OrganizationMembership.status == "active",
            )
        ).all()
    )
    for user_id in db.scalars(select(User.id).where(User.id.in_(user_ids), User.is_platform_admin.is_(True))):
        roles[user_id] = "administrator"
    return roles


def _document_links(
    db: Session, organization_id: UUID, assessment_id: UUID, controls: dict[str, AssessmentControl]
) -> list[EvidenceItem]:
    """Files linked to an in-scope control. A link attaches a file; it never verifies it.

    Linking is not verifying (the report says "Not yet verified by Aligo"), so every link has the
    same assurance, `linked`, whoever made it. Origin and `linked_by_role` use the linker's current
    role, which is context only: a later role change does not change the assurance. Only a
    consultant's verification in expert review (AGRC-269) makes a link `expert_verified`.
    """
    rows = db.execute(
        select(EvidenceControlLink, AssessmentControl.control_code, EvidenceFile)
        .join(
            AssessmentControl,
            and_(
                AssessmentControl.organization_id == EvidenceControlLink.organization_id,
                AssessmentControl.id == EvidenceControlLink.assessment_control_id,
            ),
        )
        .join(
            EvidenceFile,
            and_(
                EvidenceFile.organization_id == EvidenceControlLink.organization_id,
                EvidenceFile.id == EvidenceControlLink.evidence_file_id,
            ),
        )
        .where(
            EvidenceControlLink.organization_id == organization_id,
            EvidenceControlLink.assessment_id == assessment_id,
            AssessmentControl.assessment_id == assessment_id,
        )
    ).all()
    roles = _linker_roles(db, organization_id, {link.linked_by_user_id for link, _, _ in rows if link.linked_by_user_id})

    items = []
    for link, code, evidence_file in rows:
        if code not in controls:
            continue
        role = roles.get(link.linked_by_user_id) if link.linked_by_user_id else None
        verified = link.verified_at is not None
        items.append(
            EvidenceItem(
                item_id=f"document_link:{link.id}",
                source_type="document_link",
                assurance="expert_verified" if verified else "linked",
                origin="consultant" if role in _EXPERT_ROLES else "representative",
                organization_id=organization_id,
                assessment_id=assessment_id,
                assessment_control_id=link.assessment_control_id,
                control_code=code,
                reference=document_reference(evidence_file.id),
                content=f"{evidence_file.original_filename} is linked to {code}.",
                author_user_id=link.linked_by_user_id,
                collected_at=link.created_at,
                details={
                    "link_id": str(link.id),
                    "evidence_file_id": str(evidence_file.id),
                    "file_name": evidence_file.original_filename,
                    "sha256": evidence_file.sha256,
                    "linked_by_role": role,
                    "verified_at": link.verified_at.isoformat() if verified else None,
                    "verified_by_user_id": str(link.verified_by_user_id) if link.verified_by_user_id else None,
                    "verification_note": link.verification_note,
                },
            )
        )
    return items


def _document_answers(
    db: Session, organization_id: UUID, assessment_id: UUID, controls: dict[str, AssessmentControl]
) -> list[EvidenceItem]:
    """HU-13 answers: proposed ones stay proposed; confirmed or corrected ones are stated."""
    rows = db.execute(
        select(EvidenceAnswerProposal, AssessmentControl.control_code)
        .join(
            AssessmentControl,
            and_(
                AssessmentControl.organization_id == EvidenceAnswerProposal.organization_id,
                AssessmentControl.id == EvidenceAnswerProposal.assessment_control_id,
            ),
        )
        .where(
            EvidenceAnswerProposal.organization_id == organization_id,
            EvidenceAnswerProposal.assessment_id == assessment_id,
            EvidenceAnswerProposal.state.in_(tuple(_PROPOSAL_ASSURANCE)),
        )
    ).all()

    items = []
    for proposal, code in rows:
        if code not in controls:
            continue
        accepted = proposal.state != "proposed"
        locator = proposal.locator or {}
        items.append(
            EvidenceItem(
                item_id=f"document_answer:{proposal.id}",
                source_type="document_answer",
                assurance=_PROPOSAL_ASSURANCE[proposal.state],
                origin="representative" if accepted else "system",
                organization_id=organization_id,
                assessment_id=assessment_id,
                assessment_control_id=proposal.assessment_control_id,
                control_code=code,
                reference=document_reference(proposal.evidence_file_id, locator.get("page")),
                content=(proposal.final_text or proposal.proposed_text) if accepted else proposal.proposed_text,
                outcome=proposal.state,
                confidence=float(proposal.match_confidence),
                author_user_id=proposal.decided_by_user_id if accepted else None,
                collected_at=proposal.decided_at if accepted else proposal.created_at,
                details={
                    "proposal_id": str(proposal.id),
                    "evidence_file_id": str(proposal.evidence_file_id),
                    "locator": locator,
                    "excerpt": proposal.excerpt,
                    "matcher_version": proposal.matcher_version,
                },
            )
        )
    return items


def _tenant_checks(
    db: Session, organization_id: UUID, assessment_id: UUID, controls: dict[str, AssessmentControl]
) -> list[EvidenceItem]:
    """Check results of the newest Microsoft 365 snapshot; older snapshots are superseded by it."""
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
        return []
    results = db.scalars(
        select(TenantCheckResult)
        .where(
            TenantCheckResult.organization_id == organization_id,
            TenantCheckResult.assessment_id == assessment_id,
            TenantCheckResult.snapshot_id == snapshot.id,
        )
        .order_by(TenantCheckResult.control_code, TenantCheckResult.check_id)
    ).all()

    items = []
    for result in results:
        control = controls.get(result.control_code)
        if control is None:
            continue  # every source keeps only in-scope controls
        items.append(
            EvidenceItem(
                item_id=f"tenant_check:{result.id}",
                source_type="tenant_check",
                assurance="observed",
                origin="system",
                organization_id=organization_id,
                assessment_id=assessment_id,
                assessment_control_id=control.id,
                control_code=result.control_code,
                reference=snapshot_reference(snapshot.id),
                content=result.summary,
                outcome=result.outcome,
                author_user_id=snapshot.collected_by_user_id,
                collected_at=snapshot.collected_at,
                details={
                    "snapshot_id": str(snapshot.id),
                    "snapshot_source": snapshot.source,
                    "check_id": result.check_id,
                    "check_version": result.check_version,
                    "sources": result.sources,
                },
            )
        )
    return items
