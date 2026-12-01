"""Answers proposed from uploaded documents (HU-13, AGRC-129), part 1.

Design: Natalia's docs/design/hu13-evidence-answer-proposals.md.

For an in-scope control the interview has not reached yet, the passages HU-12 found in the
uploaded documents become proposals: a short text with the file and passage it comes from. A
proposal is not an answer. It becomes the representative's statement only when they confirm or
correct it. Until then nothing is attributed to them.

This module stores proposals and decisions. It never creates an interview turn or a control
result. An accepted answer reaches the result through the interview (decision D2): when the
interview gets to the control's question, the agent shows the answer, interprets only what the
participant replies, and sends the result to human review (see _accepted_document_answers in
interview_agent.py).

The text is a fixed template that quotes the document, not a model call, so it cannot claim more
than the passage says and it adds no model latency. A model can word it later behind the same
table, with its own prompt_id and prompt_version.

Generating and deciding both lock the assessment row, so they run one at a time. They also wait
for interview turns that are running on the assessment, and the next turn waits for them (see
hold_document_answers), so a turn never asks a question with an answer that is accepted while it
runs.
"""

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.knowledge import load_kb
from app.agent.schemas import KnowledgeBase
from app.core.config import get_settings
from app.db.models import (
    ANSWER_PROPOSAL_ACCEPTED,
    Assessment,
    AssessmentControl,
    AssessmentSession,
    ControlResult,
    EvidenceAnswerProposal,
    EvidenceFile,
    InterviewTurn,
    Question,
)
from app.schemas.answer_proposals import AnswerProposalDecision, AnswerProposalRead
from app.schemas.decision_trace import DecisionTrace, TraceSource
from app.schemas.passage_matches import PassageLocator
from app.services.assessment_status import accepts_interviews
from app.services.decision_traces import record_trace
from app.services.evidence_links import document_reference
from app.services.passage_matching import MATCHER_VERSION, PassageMatch, find_passage_matches

PROMPT_ID = "rule:evidence-answer-proposal"
PROMPT_VERSION = "0.1"

# One core term alone scores 0.55 in HU-12, so 0.65 asks for a core term and one more signal.
MIN_PROPOSAL_CONFIDENCE = 0.65

_DEFAULT_KB_PATH = Path(__file__).resolve().parents[1] / "agent" / "data" / "kb_demo.yaml"
_STATE_BY_ACTION = {"confirm": "confirmed", "correct": "corrected", "reject": "rejected"}


class AnswerProposalError(Exception):
    """Base class. The message is safe to show to the user."""


class AssessmentNotFoundError(AnswerProposalError):
    pass


class ProposalNotFoundError(AnswerProposalError):
    pass


class ProposalConflictError(AnswerProposalError):
    pass


class KnowledgeBaseUnavailableError(AnswerProposalError):
    pass


def passage_key(match: PassageMatch) -> str:
    """Identifies a passage, so processing the same evidence again finds the same proposal."""
    passage = match.match.passage
    parts = (match.evidence_file_id, passage.char_start, passage.char_end, match.match.excerpt)
    return hashlib.sha256("\n".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def proposal_text(file_name: str, page: int | None, excerpt: str) -> str:
    """Says only what the document says. It never claims that the control is implemented."""
    where = f" (p. {page})" if page is not None else ""
    return f'Our {file_name}{where} states: "{excerpt}"'


def hold_document_answers(db: Session, assessment_id: UUID, *, exclusive: bool) -> None:
    """Hold the assessment's accepted document answers until the transaction ends (AGRC-227).

    An interview turn loads the accepted answers when it starts and may ask a new question at the
    end, after a model call. If a proposal for that question's control were accepted in between,
    the question would go out without it, and the answer would never be shown or cited. So a turn
    holds this lock shared, which lets turns of other sessions run together, and generating or
    deciding proposals holds it exclusively: a decision waits for the running turns, then sees
    the questions they asked, and a turn that starts later loads the answers the decision kept.

    It is a transaction-level advisory lock, so it adds no wait to the other writers of the
    assessment row. Callers take it before any row lock.
    """
    lock = func.pg_advisory_xact_lock if exclusive else func.pg_advisory_xact_lock_shared
    db.execute(select(lock(func.hashtextextended(f"document-answers:{assessment_id}", 0))))


def _lock_open_assessment(db: Session, organization_id: UUID, assessment_id: UUID) -> Assessment:
    hold_document_answers(db, assessment_id, exclusive=True)
    assessment = db.scalar(
        select(Assessment)
        .where(Assessment.organization_id == organization_id, Assessment.id == assessment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if assessment is None:
        raise AssessmentNotFoundError("Assessment not found.")
    if not accepts_interviews(assessment.status):
        raise ProposalConflictError("This assessment is not accepting answers.")
    return assessment


def _knowledge_base(assessment: Assessment) -> KnowledgeBase:
    try:
        knowledge_base = load_kb(get_settings().agrc_kb_path or _DEFAULT_KB_PATH)
    except (OSError, ValueError) as exc:
        raise KnowledgeBaseUnavailableError("The assessment knowledge base is unavailable.") from exc
    if knowledge_base.kb_version != assessment.kb_version:
        raise ProposalConflictError("The assessment's knowledge-base version is not configured.")
    return knowledge_base


def _controls_reached_by_interviews(
    db: Session, assessment: Assessment, knowledge_base: KnowledgeBase
) -> set[str]:
    """Codes of the controls whose question was already asked, in any session of the assessment.

    An answer always follows its question, so this covers the answered controls too. It also
    leaves out a question that is waiting for its answer, so a proposal never competes with what
    the participant is saying (decision D3).

    Questions stored in the database are found by id. With the YAML knowledge base question_id is
    null, and the agent's question turn ends with the exact question text. A question that cannot
    be identified is refused rather than guessed: callers check this before they change anything,
    so the existing proposals stay as they are.
    """
    rows = db.execute(
        select(InterviewTurn.content, Question.code)
        .join(
            AssessmentSession,
            (AssessmentSession.id == InterviewTurn.session_id)
            & (AssessmentSession.organization_id == InterviewTurn.organization_id),
        )
        .outerjoin(Question, Question.id == InterviewTurn.question_id)
        .where(
            InterviewTurn.organization_id == assessment.organization_id,
            AssessmentSession.assessment_id == assessment.id,
            InterviewTurn.speaker == "agent",
            InterviewTurn.turn_type == "question",
        )
    ).all()

    reached: set[str] = set()
    for content, code in rows:
        asked = [
            question
            for question in knowledge_base.questions
            if (question.code == code if code is not None else content.endswith(question.text))
        ]
        if len(asked) != 1:
            raise ProposalConflictError(
                "Some interview questions could not be identified, so no proposals were changed."
            )
        reached.update(mapping.node_code for mapping in asked[0].mappings)
    return reached


def _open_control_ids(db: Session, assessment: Assessment) -> set[UUID]:
    """In-scope controls that nobody has answered, so a document may propose an answer."""
    reached = _controls_reached_by_interviews(db, assessment, _knowledge_base(assessment))
    with_result = select(ControlResult.assessment_control_id).where(
        ControlResult.organization_id == assessment.organization_id,
        ControlResult.assessment_id == assessment.id,
    )
    with_accepted_answer = select(EvidenceAnswerProposal.assessment_control_id).where(
        EvidenceAnswerProposal.organization_id == assessment.organization_id,
        EvidenceAnswerProposal.assessment_id == assessment.id,
        EvidenceAnswerProposal.state.in_(ANSWER_PROPOSAL_ACCEPTED),
    )
    return set(
        db.scalars(
            select(AssessmentControl.id).where(
                AssessmentControl.organization_id == assessment.organization_id,
                AssessmentControl.assessment_id == assessment.id,
                AssessmentControl.in_scope.is_(True),
                AssessmentControl.control_code.not_in(reached),
                AssessmentControl.id.not_in(with_result),
                AssessmentControl.id.not_in(with_accepted_answer),
            )
        )
    )


def _create(db: Session, assessment: Assessment, match: PassageMatch, key: str) -> None:
    passage = match.match.passage
    proposal = EvidenceAnswerProposal(
        id=uuid4(),
        organization_id=assessment.organization_id,
        assessment_id=assessment.id,
        assessment_control_id=match.assessment_control_id,
        evidence_file_id=match.evidence_file_id,
        locator=PassageLocator(
            page=passage.page,
            section=passage.section,
            char_start=passage.char_start,
            char_end=passage.char_end,
        ).model_dump(),
        excerpt=match.match.excerpt,
        passage_key=key,
        proposed_text=proposal_text(match.file_name, passage.page, match.match.excerpt),
        match_confidence=match.match.confidence,
        matcher_version=MATCHER_VERSION,
        prompt_id=PROMPT_ID,
        prompt_version=PROMPT_VERSION,
        state="proposed",
    )
    db.add(proposal)
    db.flush()
    record_trace(
        db,
        DecisionTrace(
            organization_id=assessment.organization_id,
            assessment_id=assessment.id,
            decision_type="evidence_extracted",
            control_ids=[match.control_code],
            sources=[
                TraceSource(
                    type="document_span",
                    ref=document_reference(match.evidence_file_id, passage.page),
                    excerpt=match.match.excerpt,
                )
            ],
            evidence_nature="intent",
            actor_type="agent",
            prompt_id=PROMPT_ID,
            prompt_version=PROMPT_VERSION,
            kb_version=assessment.kb_version,
            output={
                "kind": "answer_proposal",
                "proposal_id": str(proposal.id),
                "excerpt": match.match.excerpt,
                "locator": proposal.locator,
                "matched_terms": list(match.match.matched_terms),
                "matcher_version": MATCHER_VERSION,
            },
            rationale=(
                f"A passage of {match.file_name} mentions {', '.join(match.match.matched_terms)}, "
                f"so it may answer {match.control_code}. It is a proposal, not an answer, until a "
                "representative accepts it."
            ),
            confidence=match.match.confidence,
            requires_human_review=True,
        ),
    )


def generate_proposals(
    db: Session, organization_id: UUID, assessment_id: UUID
) -> list[AnswerProposalRead]:
    """Bring the undecided proposals in line with the current documents and answers, and list all.

    Running it again changes nothing. An undecided proposal whose passage no longer matches, or
    whose control has been reached by the interview or answered, becomes superseded, and returns
    if it applies again. A decided proposal never changes, so a rejected passage stays rejected.
    """
    assessment = _lock_open_assessment(db, organization_id, assessment_id)
    open_controls = _open_control_ids(db, assessment)

    current: dict[tuple[UUID, str], PassageMatch] = {}
    if open_controls:
        found = find_passage_matches(
            db, organization_id, assessment_id, min_confidence=MIN_PROPOSAL_CONFIDENCE
        )
        for match in found.matches:
            if match.assessment_control_id in open_controls:
                current.setdefault((match.assessment_control_id, passage_key(match)), match)

    known = set()
    for proposal in db.scalars(
        select(EvidenceAnswerProposal).where(
            EvidenceAnswerProposal.organization_id == organization_id,
            EvidenceAnswerProposal.assessment_id == assessment_id,
        )
    ):
        identity = (proposal.assessment_control_id, proposal.passage_key)
        known.add(identity)
        if proposal.state in ("proposed", "superseded"):
            proposal.state = "proposed" if identity in current else "superseded"

    for identity, match in current.items():
        if identity not in known:
            _create(db, assessment, match, identity[1])

    db.commit()
    return list_proposals(db, organization_id, assessment_id)


def list_proposals(
    db: Session,
    organization_id: UUID,
    assessment_id: UUID,
    proposal_id: UUID | None = None,
) -> list[AnswerProposalRead]:
    """Proposals of one assessment, by control and then the most confident first."""
    statement = (
        select(EvidenceAnswerProposal, AssessmentControl, EvidenceFile.original_filename)
        .join(
            AssessmentControl,
            (AssessmentControl.id == EvidenceAnswerProposal.assessment_control_id)
            & (AssessmentControl.organization_id == EvidenceAnswerProposal.organization_id),
        )
        .join(
            EvidenceFile,
            (EvidenceFile.id == EvidenceAnswerProposal.evidence_file_id)
            & (EvidenceFile.organization_id == EvidenceAnswerProposal.organization_id),
        )
        .where(
            EvidenceAnswerProposal.organization_id == organization_id,
            EvidenceAnswerProposal.assessment_id == assessment_id,
        )
        .order_by(
            AssessmentControl.control_code,
            EvidenceAnswerProposal.match_confidence.desc(),
            EvidenceAnswerProposal.created_at,
            EvidenceAnswerProposal.id,
        )
    )
    if proposal_id is not None:
        statement = statement.where(EvidenceAnswerProposal.id == proposal_id)

    proposals = []
    for proposal, control, file_name in db.execute(statement):
        locator = PassageLocator.model_validate(proposal.locator)
        proposals.append(
            AnswerProposalRead(
                id=proposal.id,
                organization_id=proposal.organization_id,
                assessment_id=proposal.assessment_id,
                assessment_control_id=control.id,
                control_code=control.control_code,
                control_title=control.control_title,
                evidence_file_id=proposal.evidence_file_id,
                file_name=file_name,
                reference=document_reference(proposal.evidence_file_id, locator.page),
                locator=locator,
                excerpt=proposal.excerpt,
                proposed_text=proposal.proposed_text,
                match_confidence=float(proposal.match_confidence),
                matcher_version=proposal.matcher_version,
                prompt_id=proposal.prompt_id,
                prompt_version=proposal.prompt_version,
                state=proposal.state,
                final_text=proposal.final_text,
                decided_by_user_id=proposal.decided_by_user_id,
                decided_at=proposal.decided_at,
                created_at=proposal.created_at,
            )
        )
    return proposals


def decide_proposal(
    db: Session,
    organization_id: UUID,
    assessment_id: UUID,
    proposal_id: UUID,
    user_id: UUID,
    decision: AnswerProposalDecision,
) -> AnswerProposalRead:
    """Record the representative's decision. The caller has checked that they are one.

    Accepting a proposal supersedes the other open proposals of the same control. Sending the
    same decision again returns the stored one, so a retry is safe; a different one is refused.
    """
    assessment = _lock_open_assessment(db, organization_id, assessment_id)
    proposal = db.scalar(
        select(EvidenceAnswerProposal)
        .where(
            EvidenceAnswerProposal.organization_id == organization_id,
            EvidenceAnswerProposal.assessment_id == assessment_id,
            EvidenceAnswerProposal.id == proposal_id,
        )
        .execution_options(populate_existing=True)
    )
    if proposal is None:
        raise ProposalNotFoundError("Proposal not found.")

    state = _STATE_BY_ACTION[decision.action]
    final_text = {
        "confirm": proposal.proposed_text,
        "correct": decision.text,
        "reject": None,
    }[decision.action]

    if proposal.state != "proposed":
        same_decision = (proposal.state, proposal.final_text, proposal.decided_by_user_id) == (
            state,
            final_text,
            user_id,
        )
        if not same_decision:
            raise ProposalConflictError("This proposal is no longer open for a decision.")
    else:
        accepted = state in ANSWER_PROPOSAL_ACCEPTED
        if accepted and proposal.assessment_control_id not in _open_control_ids(db, assessment):
            raise ProposalConflictError(
                "The interview has already reached this control, or it already has an answer."
            )
        proposal.state = state
        proposal.final_text = final_text
        proposal.decided_by_user_id = user_id
        proposal.decided_at = datetime.now(timezone.utc)
        if accepted:
            for other in db.scalars(
                select(EvidenceAnswerProposal).where(
                    EvidenceAnswerProposal.organization_id == organization_id,
                    EvidenceAnswerProposal.assessment_control_id == proposal.assessment_control_id,
                    EvidenceAnswerProposal.id != proposal.id,
                    EvidenceAnswerProposal.state == "proposed",
                )
            ):
                other.state = "superseded"

    db.commit()
    return list_proposals(db, organization_id, assessment_id, proposal_id)[0]
