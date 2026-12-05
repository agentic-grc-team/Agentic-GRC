"""Bridge authenticated interview sessions to LangGraph and durable domain records."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    ANSWER_PROPOSAL_ACCEPTED,
    Assessment,
    AssessmentControl,
    AssessmentModule,
    AssessmentSession,
    ControlResult,
    DecisionTraceRecord,
    EvidenceAnswerProposal,
    EvidenceFile,
    InterviewTurn,
    KBVersion,
    Question as DBQuestion,
)
from app.schemas.agent_results import AgentControlResult
from app.schemas.decision_trace import DecisionTrace, TraceSource
from app.schemas.interviews import InterviewTurnRead
from app.services.agent_results import save_agent_result
from app.services.answer_proposals import hold_document_answers
from app.services.assessment_status import accepts_interviews
from app.services.decision_traces import record_interview_trace
from app.services.knowledge_bases import UnknownKnowledgeBaseVersion, load_knowledge_base
from app.services.langgraph_checkpointer import (
    interview_thread_config,
    open_interview_checkpointer,
)
from app.services.evidence_links import document_reference, resolve_requested_evidence_control

_TURN_REF = re.compile(r"^turn:(\d+)$")
# A turn of an earlier session of the same assessment, cited by an answer it combines with (AGRC-260).
_PERSISTED_TURN_REF = re.compile(r"^interview_turn:([0-9a-f-]{36})$")


@dataclass(frozen=True)
class _AgentContext:
    assessment: Assessment
    session: AssessmentSession
    knowledge_base: Any
    question_codes: list[str]
    control_codes: list[str]
    question_ids: dict[str, UUID]
    document_answers: dict[str, list[Any]]


def start_interview_agent(db: Session, session_id: UUID) -> list[InterviewTurnRead]:
    """Create the first agent prompt, or reconcile an already checkpointed session."""
    return _run_interview_graph(db, session_id, answer_turn_id=None)


def advance_interview_agent(
    db: Session,
    organization_id: UUID,
    assessment_id: UUID,
    session_id: UUID,
    answer_turn_id: UUID,
) -> list[InterviewTurnRead]:
    """Resume a session from one durable participant answer and persist graph output."""
    return _run_interview_graph(
        db,
        session_id,
        answer_turn_id=answer_turn_id,
        organization_id=organization_id,
        assessment_id=assessment_id,
    )


def _run_interview_graph(
    db: Session,
    session_id: UUID,
    *,
    answer_turn_id: UUID | None,
    organization_id: UUID | None = None,
    assessment_id: UUID | None = None,
) -> list[InterviewTurnRead]:
    # Hold the domain session row while invoking the graph. This serializes distinct
    # answer requests for one thread across API workers and protects checkpoint order.
    with db.begin():
        # Before the session row: hold the accepted document answers for the whole turn, so a
        # proposal cannot be accepted between loading them and asking the next question (AGRC-227).
        session_assessment_id = db.scalar(
            select(AssessmentSession.assessment_id).where(AssessmentSession.id == session_id)
        )
        if session_assessment_id is not None:
            hold_document_answers(db, session_assessment_id, exclusive=False)
        interview_session = db.scalar(
            select(AssessmentSession)
            .where(
                AssessmentSession.id == session_id,
                *(
                    [AssessmentSession.organization_id == organization_id]
                    if organization_id is not None
                    else []
                ),
                *(
                    [AssessmentSession.assessment_id == assessment_id]
                    if assessment_id is not None
                    else []
                ),
            )
            .with_for_update()
        )
        if interview_session is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
        if interview_session.ended_at is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This interview session is closed.",
            )

        context = _load_agent_context(db, interview_session)
        if not accepts_interviews(context.assessment.status):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This assessment is no longer accepting interview answers.",
            )
        answer_turn = None
        if answer_turn_id is not None:
            answer_turn = db.scalar(
                select(InterviewTurn).where(
                    InterviewTurn.id == answer_turn_id,
                    InterviewTurn.organization_id == interview_session.organization_id,
                    InterviewTurn.session_id == interview_session.id,
                    InterviewTurn.speaker == "participant",
                )
            )
            if answer_turn is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview answer not found.")

        config = interview_thread_config(interview_session.id)
        with open_interview_checkpointer() as checkpointer:
            graph, _tracer = _build_graph(context, checkpointer=checkpointer)
            snapshot = graph.get_state(config)
            saved_turns = list(
                db.scalars(
                    select(InterviewTurn)
                    .where(
                        InterviewTurn.organization_id == interview_session.organization_id,
                        InterviewTurn.session_id == interview_session.id,
                    )
                    .order_by(InterviewTurn.sequence_no)
                )
            )

            if not snapshot.values:
                if saved_turns:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Interview turns exist without a resumable agent checkpoint.",
                    )
                from app.agent.nodes import initial_state

                # AGRC-228: a new session does not ask again what an earlier one already answered.
                remaining, skipped = _remaining_question_codes(db, context)
                graph.invoke(
                    initial_state(
                        str(interview_session.organization_id),
                        str(interview_session.assessment_id),
                        remaining,
                        in_scope_control_codes=context.control_codes,
                        kb_version=context.knowledge_base.kb_version,
                        skipped_question_codes=skipped,
                        # AGRC-260: and it combines with those answers instead of overwriting them.
                        earlier_answers=_earlier_answers(db, context, graph, skipped),
                    ),
                    config,
                )
                snapshot = graph.get_state(config)
            else:
                _validate_checkpoint_scope(snapshot.values, context)

            if answer_turn is not None:
                _resume_for_saved_answer(graph, snapshot, config, answer_turn)
                snapshot = graph.get_state(config)
            elif snapshot.values:
                checkpoint_sequence = max(
                    (int(turn["seq"]) for turn in snapshot.values.get("turns", [])),
                    default=0,
                )
                unprocessed_answers = [
                    turn
                    for turn in saved_turns
                    if turn.speaker == "participant" and turn.sequence_no > checkpoint_sequence
                ]
                if len(unprocessed_answers) > 1:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Multiple saved answers are ahead of the interview checkpoint.",
                    )
                if unprocessed_answers:
                    _resume_for_saved_answer(graph, snapshot, config, unprocessed_answers[0])
                    snapshot = graph.get_state(config)

            graph_state = snapshot.values
            sequence_to_turn = _persist_graph_turns(db, context, graph_state.get("turns", []))
            _persist_graph_traces(db, context, graph_state.get("traces", []), sequence_to_turn)

            # An empty `next` tuple means LangGraph reached END rather than
            # pausing at its answer interrupt. Persist that state on the domain
            # session so the API can distinguish a finished interview from one
            # that is merely waiting for another answer.
            if not snapshot.next and interview_session.ended_at is None:
                interview_session.ended_at = datetime.now(timezone.utc)

            first_generated_sequence = (
                answer_turn.sequence_no + 1 if answer_turn is not None else 1
            )
            generated_rows = list(
                db.scalars(
                    select(InterviewTurn)
                    .where(
                        InterviewTurn.organization_id == interview_session.organization_id,
                        InterviewTurn.session_id == interview_session.id,
                        InterviewTurn.speaker == "agent",
                        InterviewTurn.sequence_no >= first_generated_sequence,
                    )
                    .order_by(InterviewTurn.sequence_no)
                )
            )

        return [_turn_read(turn, db, interview_session.assessment_id) for turn in generated_rows]


def _load_agent_context(db: Session, interview_session: AssessmentSession) -> _AgentContext:
    assessment = db.scalar(
        select(Assessment).where(
            Assessment.id == interview_session.assessment_id,
            Assessment.organization_id == interview_session.organization_id,
        )
    )
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found.")

    controls = list(
        db.scalars(
            select(AssessmentControl)
            .where(
                AssessmentControl.organization_id == assessment.organization_id,
                AssessmentControl.assessment_id == assessment.id,
                AssessmentControl.in_scope.is_(True),
            )
            .order_by(AssessmentControl.control_code)
        )
    )
    control_codes = [control.control_code for control in controls]
    if not control_codes:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This assessment has no in-scope controls configured for an interview.",
        )

    app_settings = get_settings()
    # The questions of the version the assessment was started with (AGRC-172).
    try:
        knowledge_base = load_knowledge_base(assessment.kb_version, app_settings.agrc_kb_path)
    except UnknownKnowledgeBaseVersion as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The assessment knowledge-base version is not configured for the interview agent.",
        ) from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The assessment knowledge base is unavailable.",
        ) from exc
    if knowledge_base.language_code != "en":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The configured interview agent currently supports English only.",
        )

    stored_kb_version = db.scalar(
        select(KBVersion).where(KBVersion.label == assessment.kb_version)
    )
    if stored_kb_version is not None and stored_kb_version.status != "published":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The assessment knowledge-base version is not published for interviews.",
        )

    question_query = (
        select(DBQuestion, AssessmentModule)
        .join(AssessmentModule, AssessmentModule.id == DBQuestion.module_id)
        .join(KBVersion, KBVersion.id == AssessmentModule.kb_version_id)
        .where(
            KBVersion.label == assessment.kb_version,
            KBVersion.status == "published",
        )
        .order_by(AssessmentModule.sort_order, DBQuestion.sort_order, DBQuestion.code)
    )
    if interview_session.block_id is not None:
        question_query = question_query.where(AssessmentModule.block_id == interview_session.block_id)
    db_questions = db.execute(question_query).all()

    yaml_by_code = {question.code: question for question in knowledge_base.questions}
    question_ids: dict[str, UUID] = {}
    selected_codes: list[str] = []
    selected_questions = []
    if db_questions:
        for db_question, module in db_questions:
            if db_question.code not in yaml_by_code:
                continue
            if db_question.code in question_ids:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="The configured knowledge base contains duplicate question codes.",
                )
            base_question = yaml_by_code[db_question.code]
            selected_codes.append(db_question.code)
            question_ids[db_question.code] = db_question.id
            selected_questions.append(
                base_question.model_copy(
                    update={"text": db_question.question_text, "module": module.name}
                )
            )
    else:
        if interview_session.block_id is not None or app_settings.interview_data_mode != "synthetic":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This interview requires questions stored in the assessment knowledge base.",
            )
        selected_codes = [question.code for question in knowledge_base.questions]
        selected_questions = list(knowledge_base.questions)

    if not selected_codes:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No interview questions are configured for the assessment knowledge-base version.",
        )
    if not any(
        mapping.node_code in set(control_codes)
        for question in selected_questions
        for mapping in question.mappings
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No configured interview questions map to the assessment's in-scope controls.",
        )

    scoped_kb = knowledge_base.model_copy(update={"questions": selected_questions})
    return _AgentContext(
        assessment=assessment,
        session=interview_session,
        knowledge_base=scoped_kb,
        question_codes=selected_codes,
        control_codes=control_codes,
        question_ids=question_ids,
        document_answers=_accepted_document_answers(db, assessment),
    )


ALL_QUESTIONS_ANSWERED = "Every interview question of this assessment has already been answered."


def ensure_questions_remain(
    db: Session, organization_id: UUID, assessment_id: UUID, block_id: UUID | None
) -> None:
    """Refuse a new session (409) when earlier sessions already answered every question (AGRC-228).

    Called before a new session is written, so a refused request leaves nothing behind.
    """
    # An unsaved session only carries what the context needs: it is never added to the database.
    probe = AssessmentSession(organization_id=organization_id, assessment_id=assessment_id, block_id=block_id)
    _remaining_question_codes(db, _load_agent_context(db, probe))


def _remaining_question_codes(db: Session, context: _AgentContext) -> tuple[list[str], list[str]]:
    """The questions a new session asks, and those it skips because an earlier session answered them."""
    answered = _questions_answered_in_assessment(db, context.assessment)
    remaining = [code for code in context.question_codes if code not in answered]
    scope = set(context.control_codes)
    if not any(
        mapping.node_code in scope for code in remaining for mapping in context.knowledge_base.get(code).mappings
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=ALL_QUESTIONS_ANSWERED)
    return remaining, [code for code in context.question_codes if code in answered]


def _earlier_answers(db: Session, context: _AgentContext, graph, skipped: list[str]) -> dict[str, dict]:
    """The answers earlier sessions gave to the questions this session skips (AGRC-260).

    They come from those sessions' checkpoints: the question's own result, as it closed, and the
    turns and documents behind it. Without them a question of this session that maps to the same
    subcategory would replace the earlier answer instead of combining with it.

    A turn of an earlier session is cited by its persisted id (interview_turn:<uuid>), since turn
    numbers only mean something inside their own session. For the same reason the result's
    supporting_turns are dropped. An answer whose turns cannot all be found is left out, so nothing
    is cited that does not exist; that question then behaves as before AGRC-260.
    """
    wanted = set(skipped)
    if not wanted:
        return {}
    sessions = db.scalars(
        select(AssessmentSession)
        .where(
            AssessmentSession.organization_id == context.session.organization_id,
            AssessmentSession.assessment_id == context.assessment.id,
            AssessmentSession.id != context.session.id,
        )
        .order_by(AssessmentSession.started_at.asc().nulls_first(), AssessmentSession.id)
    ).all()
    answers: dict[str, dict] = {}
    for earlier in sessions:  # oldest first, so a later answer to the same question wins
        state = graph.get_state(interview_thread_config(earlier.id)).values
        if (
            not state
            or state.get("assessment_id") != str(context.assessment.id)
            or state.get("kb_version") != context.knowledge_base.kb_version
        ):
            continue
        turn_ids = {
            turn.sequence_no: turn.id
            for turn in db.scalars(
                select(InterviewTurn).where(
                    InterviewTurn.organization_id == earlier.organization_id,
                    InterviewTurn.session_id == earlier.id,
                )
            )
        }
        for code in state.get("results", {}):
            if code in wanted:
                answer = _answer_from_checkpoint(state, code, turn_ids)
                if answer is not None:
                    answers[code] = answer
    return answers


def _answer_from_checkpoint(state: dict, code: str, turn_ids: dict[int, UUID]) -> dict | None:
    """One question's answer in an earlier session's checkpoint, ready for a new session's state.

    None when the question was closed without an answer (not assessed) or when one of its turns was
    never saved, so a new session never cites a turn that does not exist.
    """
    result = state["results"][code]
    if result.get("status") == "not_assessed":
        return None
    recorded = state.get("answer_sources", {}).get(code)
    if recorded is None:  # closed before answer_sources was recorded: its turns are still known
        recorded = {
            "turns": [
                {"type": "interview_turn", "ref": f"turn:{turn['seq']}"}
                for turn in state.get("turns", [])
                if turn["question_code"] == code and turn["speaker"] == "participant"
            ],
            "documents": [],
            "requires_human_review": result["requires_human_review"],
        }
    turns = [_persisted_turn_source(source, turn_ids) for source in recorded["turns"]]
    if not turns or None in turns:
        return None
    return {"result": {**result, "supporting_turns": []}, "sources": {**recorded, "turns": turns}}


def _persisted_turn_source(source: dict, turn_ids: dict[int, UUID]) -> dict | None:
    """An earlier session's turn source with the turn's persisted id, or None if it was not saved."""
    ref = source.get("ref", "")
    if _PERSISTED_TURN_REF.fullmatch(ref):
        return {"type": "interview_turn", "ref": ref}
    match = _TURN_REF.fullmatch(ref)
    turn_id = turn_ids.get(int(match.group(1))) if match else None
    return {"type": "interview_turn", "ref": f"interview_turn:{turn_id}"} if turn_id else None


def _questions_answered_in_assessment(db: Session, assessment: Assessment) -> set[str]:
    """Questions an interview of this assessment already closed with an answer (AGRC-228).

    A question closed as not assessed (the participant did not know, or the limits were reached)
    is not counted: another participant may know the answer, so a new session asks it again.
    """
    outputs = db.scalars(
        select(DecisionTraceRecord.output).where(
            DecisionTraceRecord.organization_id == assessment.organization_id,
            DecisionTraceRecord.assessment_id == assessment.id,
            DecisionTraceRecord.decision_type == "status_assessed",
            DecisionTraceRecord.actor_type == "agent",
        )
    )
    answered = set()
    for output in outputs:
        code = output.get("question_code")
        # A combined result (csf-0.3) carries every question's own status in combined_from.
        own = next(
            (item["status"] for item in output.get("combined_from", []) if item.get("question_code") == code),
            output.get("status"),
        )
        if code and own != "not_assessed":
            answered.add(code)
    return answered


def _accepted_document_answers(db: Session, assessment: Assessment) -> dict[str, list[Any]]:
    """Answers the representative accepted from documents, by control code (HU-13, decision D2).

    The interview shows them when it reaches the control's question and cites the document in its
    traces. Only what the participant types is interpreted, so a document never decides the
    answer, and a result reached with one goes to human review.
    """
    from app.agent.schemas import DocumentAnswer

    rows = db.execute(
        select(EvidenceAnswerProposal, AssessmentControl.control_code, EvidenceFile.original_filename)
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
            EvidenceAnswerProposal.organization_id == assessment.organization_id,
            EvidenceAnswerProposal.assessment_id == assessment.id,
            EvidenceAnswerProposal.state.in_(ANSWER_PROPOSAL_ACCEPTED),
            AssessmentControl.in_scope.is_(True),
        )
        .order_by(AssessmentControl.control_code, EvidenceAnswerProposal.decided_at)
    ).all()
    answers: dict[str, list[Any]] = {}
    for proposal, control_code, file_name in rows:
        answers.setdefault(control_code, []).append(
            DocumentAnswer(
                proposal_id=str(proposal.id),
                state=proposal.state,
                control_code=control_code,
                file_name=file_name,
                reference=document_reference(proposal.evidence_file_id, proposal.locator.get("page")),
                excerpt=proposal.excerpt,
                text=proposal.final_text,
            )
        )
    return answers


def _build_graph(context: _AgentContext, checkpointer=None, tracer=None):
    from app.agent.graph import build_graph
    from app.agent.llm import OllamaLLM
    from app.agent.nodes import Deps
    from app.agent.trace import TraceRecorder

    settings = get_settings()
    try:
        llm = OllamaLLM(
            settings.agrc_llm_model,
            settings.agrc_ollama_host,
            settings.agrc_llm_timeout_s,
            settings.agrc_llm_retries,
            keep_alive=settings.agrc_llm_keep_alive,
            num_predict=settings.agrc_llm_num_predict,
            api_key=settings.ollama_api_key,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The interview model runtime is unavailable.",
        ) from exc

    if tracer is None:
        tracer = TraceRecorder()
    deps = Deps(
        llm=llm,
        kb=context.knowledge_base,
        tracer=tracer,
        max_follow_ups=settings.agrc_max_follow_ups,
        document_answers=context.document_answers,
    )
    return build_graph(deps, checkpointer=checkpointer), tracer


def _validate_checkpoint_scope(state: dict, context: _AgentContext) -> None:
    existing_scope = state.get("in_scope_control_codes")
    if existing_scope is None or set(existing_scope) != set(context.control_codes):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The saved interview checkpoint does not match the assessment's current control scope.",
        )
    if (
        state.get("organization_id") != str(context.session.organization_id)
        or state.get("assessment_id") != str(context.assessment.id)
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Interview checkpoint mismatch.")
    if state.get("kb_version") != context.knowledge_base.kb_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The saved interview checkpoint uses a different knowledge-base version.",
        )
    skipped = set(state.get("skipped_question_codes", []))
    if state.get("question_codes") != [code for code in context.question_codes if code not in skipped]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The saved interview question scope no longer matches the assessment.",
        )


def _resume_for_saved_answer(graph, snapshot, config: dict, answer_turn: InterviewTurn) -> None:
    turns = snapshot.values.get("turns", [])
    graph_by_sequence = {int(turn["seq"]): turn for turn in turns}
    graph_sequence = max(graph_by_sequence, default=0)
    graph_answer = graph_by_sequence.get(answer_turn.sequence_no)

    if answer_turn.sequence_no <= graph_sequence:
        if (
            graph_answer is None
            or graph_answer.get("speaker") != "participant"
            or graph_answer.get("content") != answer_turn.content
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The saved answer does not match the resumable interview checkpoint.",
            )
        return

    if answer_turn.sequence_no != graph_sequence + 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The interview checkpoint is behind the saved answer history.",
        )
    if not any(task.interrupts for task in snapshot.tasks):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The interview agent is not waiting for an answer.",
        )
    graph.invoke(Command(resume=answer_turn.content), config)


def _persist_graph_turns(db: Session, context: _AgentContext, graph_turns: list[dict]) -> dict[int, InterviewTurn]:
    existing_rows = list(
        db.scalars(
            select(InterviewTurn)
            .where(
                InterviewTurn.organization_id == context.session.organization_id,
                InterviewTurn.session_id == context.session.id,
            )
            .order_by(InterviewTurn.sequence_no)
        )
    )
    by_sequence = {turn.sequence_no: turn for turn in existing_rows}
    max_sequence = max(by_sequence, default=0)
    for graph_turn in graph_turns:
        sequence_no = int(graph_turn["seq"])
        speaker = graph_turn["speaker"]
        turn_type = graph_turn["turn_type"]
        content = graph_turn["content"]
        question_id = context.question_ids.get(graph_turn["question_code"])
        existing = by_sequence.get(sequence_no)
        if existing is not None:
            if (
                existing.speaker != speaker
                or existing.turn_type != turn_type
                or existing.content != content
                or existing.question_id != question_id
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Persisted interview turns do not match the agent checkpoint.",
                )
            continue
        if speaker != "agent" or sequence_no != max_sequence + 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The agent checkpoint contains an unpersisted participant turn or a sequence gap.",
            )

        turn = InterviewTurn(
            organization_id=context.session.organization_id,
            session_id=context.session.id,
            sequence_no=sequence_no,
            speaker="agent",
            participant_id=None,
            turn_type=turn_type,
            question_id=question_id,
            replies_to_turn_id=None,
            content=content,
            language_code=context.knowledge_base.language_code,
        )
        db.add(turn)
        db.flush()
        by_sequence[sequence_no] = turn
        max_sequence = sequence_no
    return by_sequence


def _persist_graph_traces(
    db: Session,
    context: _AgentContext,
    trace_rows: list[dict],
    sequence_to_turn: dict[int, InterviewTurn],
) -> None:
    for raw_trace in trace_rows:
        trace_id = UUID(raw_trace["id"])
        source_ids: list[UUID] = []
        sources = []
        for raw_source in raw_trace.get("sources", []):
            if raw_source.get("type") == "document_span":
                # An answer accepted from a document (HU-13 D2): kept as cited, never as a turn.
                sources.append(TraceSource.model_validate(raw_source))
                continue
            if raw_source.get("type") != "interview_turn":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="The interview agent emitted an unsupported trace source.",
                )
            persisted = _PERSISTED_TURN_REF.fullmatch(raw_source.get("ref", ""))
            if persisted:
                # A turn of an earlier session, cited by the answer this one combines with (AGRC-260).
                # record_interview_trace checks it belongs to this organization and assessment.
                source_ids.append(UUID(persisted.group(1)))
                sources.append(TraceSource(type="interview_turn", ref=raw_source["ref"]))
                continue
            match = _TURN_REF.fullmatch(raw_source.get("ref", ""))
            turn = sequence_to_turn.get(int(match.group(1))) if match else None
            if turn is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="The interview trace references a turn that was not persisted.",
                )
            source_ids.append(turn.id)
            sources.append(TraceSource(type="interview_turn", ref=f"interview_turn:{turn.id}"))

        if not source_ids:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The interview agent emitted a decision without a persisted source turn.",
            )

        trace = DecisionTrace(
            organization_id=UUID(raw_trace["organization_id"]),
            assessment_id=UUID(raw_trace["assessment_id"]),
            decision_type=raw_trace["decision_type"],
            control_ids=raw_trace["control_ids"],
            module=raw_trace.get("module"),
            sources=sources,
            evidence_nature=raw_trace.get("evidence_nature"),
            actor_type=raw_trace["actor_type"],
            actor_user_id=raw_trace.get("actor_user_id"),
            model_name=raw_trace.get("model_name"),
            prompt_id=raw_trace.get("prompt_id"),
            prompt_version=raw_trace.get("prompt_version"),
            kb_version=raw_trace["kb_version"],
            output=raw_trace["output"],
            rationale=raw_trace["rationale"],
            confidence=raw_trace.get("confidence"),
            requires_human_review=raw_trace.get("requires_human_review", False),
            latency_ms=raw_trace.get("latency_ms"),
            fallback_used=raw_trace.get("fallback_used", False),
        )

        if trace.decision_type == "status_assessed":
            result = AgentControlResult.from_agent_output(trace.output)
            existing_result = db.scalar(
                select(ControlResult.id).where(
                    ControlResult.organization_id == context.session.organization_id,
                    ControlResult.assessment_id == context.session.assessment_id,
                    ControlResult.trace_id == trace_id,
                )
            )
            if existing_result is None:
                save_agent_result(
                    db,
                    context.session.organization_id,
                    context.session.assessment_id,
                    result,
                    trace,
                    source_turn_ids=source_ids,
                    trace_record_id=trace_id,
                )
        else:
            record_interview_trace(db, trace, source_ids, record_id=trace_id)


def _turn_read(
    turn: InterviewTurn,
    db: Session | None = None,
    assessment_id: UUID | None = None,
) -> InterviewTurnRead:
    control = None
    if (
        turn.turn_type == "evidence_request"
        and db is not None
        and assessment_id is not None
    ):
        control = resolve_requested_evidence_control(
            db,
            turn.organization_id,
            assessment_id,
            turn.id,
        )

    return InterviewTurnRead(
        id=turn.id,
        sequence_no=turn.sequence_no,
        speaker=turn.speaker,
        participant_id=turn.participant_id,
        turn_type=turn.turn_type,
        question_id=turn.question_id,
        replies_to_turn_id=turn.replies_to_turn_id,
        content=turn.content,
        language_code=turn.language_code,
        created_at=turn.created_at,
        evidence_control_code=control.control_code if control is not None else None,
        source_references=[
            {"type": "interview_turn", "ref": f"interview_turn:{turn.id}"}
        ],
    )
