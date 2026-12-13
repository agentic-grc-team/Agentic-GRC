"""Interview steps. Each method is a LangGraph node: it receives the state and
returns only the keys it changes. They are plain functions, so they can be
unit-tested without LangGraph."""

from __future__ import annotations

import operator
from dataclasses import dataclass, field
from typing import Annotated, TypedDict

from . import aggregation, consistency, prompts
from .fallback import heuristic_interpret
from .llm import LLM, LLMError
from .rules import decide_next_step
from .schemas import (
    Action,
    AnswerInterpretation,
    Clarification,
    ControlResult,
    ControlStatus,
    DocumentAnswer,
    FollowUpQuestion,
    KnowledgeBase,
    Missing,
    NextStep,
    Question,
)
from .trace import DecisionTrace, TraceRecorder, TraceSource


def _merge(a: dict, b: dict) -> dict:
    return {**a, **b}


class InterviewState(TypedDict, total=False):
    organization_id: str
    assessment_id: str
    kb_version: str
    question_codes: list[str]
    in_scope_control_codes: list[str]
    # Questions an earlier session of the assessment already closed (AGRC-228): left out of
    # question_codes when this session started, so it does not ask them again.
    skipped_question_codes: list[str]
    current_index: int
    follow_ups_used: int
    ambiguity_clarifications_used: int
    clarifications_used: int  # explanations given because the participant asked what the question means
    evidence_asked: bool  # an evidence request was already made for the current question
    # Answers accepted from documents for the current question (HU-13 D2), fixed when it is asked.
    document_answers: list[dict]
    pending_message: str  # what the agent says next to the participant
    turns: Annotated[list[dict], operator.add]  # full transcript, append-only
    traces: Annotated[list[dict], operator.add]  # checkpointed so DB persistence can be retried idempotently
    last_interpretation: dict
    last_step: dict
    last_fallback: bool  # the last interpretation came from the keyword fallback
    results: Annotated[dict, _merge]  # question_code -> ControlResult dump, as that question closed it
    # question_code -> {turns, documents (each with its control_code), requires_human_review} of that
    # question's answer, so a later question that maps to the same subcategory can combine with it and
    # cite only the documents about that subcategory.
    answer_sources: Annotated[dict, _merge]


def initial_state(
    organization_id: str,
    assessment_id: str,
    question_codes: list[str],
    in_scope_control_codes: list[str] | None = None,
    kb_version: str | None = None,
    skipped_question_codes: list[str] | None = None,
    earlier_answers: dict[str, dict] | None = None,
) -> InterviewState:
    """The state a new session starts from.

    `earlier_answers` (AGRC-260) maps a question an earlier session of the assessment answered to
    {"result": its ControlResult dump, "sources": its answer_sources entry}. They are the answers a
    question of this session combines with when it maps to the same subcategory, as if they had been
    answered earlier in this session; this session never asks them again (skipped_question_codes).
    """
    if not question_codes:
        raise ValueError("Assessment has no interview questions configured.")
    if in_scope_control_codes is not None and not in_scope_control_codes:
        raise ValueError("Assessment has no in-scope controls configured.")
    state: InterviewState = {
        "organization_id": organization_id,
        "assessment_id": assessment_id,
        "question_codes": question_codes,
        "current_index": 0,
        "follow_ups_used": 0,
        "ambiguity_clarifications_used": 0,
        "clarifications_used": 0,
        "turns": [],
        "traces": [],
        "results": {},
        "answer_sources": {},
    }
    if kb_version is not None:
        state["kb_version"] = kb_version
    if in_scope_control_codes is not None:
        state["in_scope_control_codes"] = list(dict.fromkeys(in_scope_control_codes))
    if skipped_question_codes:
        state["skipped_question_codes"] = list(skipped_question_codes)
    if earlier_answers:
        state["results"] = {code: answer["result"] for code, answer in earlier_answers.items()}
        state["answer_sources"] = {code: answer["sources"] for code, answer in earlier_answers.items()}
    return state


@dataclass
class Deps:
    llm: LLM
    kb: KnowledgeBase
    tracer: TraceRecorder
    max_follow_ups: int = 3
    # Answers the organization accepted from its documents, by control code (HU-13 D2).
    document_answers: dict[str, list[DocumentAnswer]] = field(default_factory=dict)



_FALLBACK_NOTES = {
    "timeout": "model timed out; deterministic fallback used",
    "invalid_output": "model output was invalid; deterministic fallback used",
    "unavailable": "model unavailable; deterministic fallback used",
}


def _timings(meta) -> dict:
    """Where the time of a successful model call went, as reported by the provider (AGRC-262)."""
    t = meta.timings
    return {
        "load_ms": t.load_ms,
        "prompt_tokens": t.prompt_tokens,
        "prompt_ms": t.prompt_ms,
        "output_tokens": t.output_tokens,
        "generation_ms": t.generation_ms,
        **({"thinking_tokens": t.thinking_tokens} if t.thinking_tokens is not None else {}),
        "attempts": meta.attempts,
    }

class InterviewNodes:
    def __init__(self, deps: Deps):
        self.d = deps

    # ------------------------------------------------------------- helpers
    def _question_codes(self, s: InterviewState) -> list[str]:
        scope = s.get("in_scope_control_codes")
        if scope is None:
            return s["question_codes"]
        allowed = set(scope)
        codes = [
            code
            for code in s["question_codes"]
            if any(mapping.node_code in allowed for mapping in self.d.kb.get(code).mappings)
        ]
        if not codes:
            raise ValueError("No configured interview questions map to the assessment's in-scope controls.")
        return codes

    def _question(self, s: InterviewState) -> Question:
        question = self.d.kb.get(self._question_codes(s)[s["current_index"]])
        scope = s.get("in_scope_control_codes")
        if scope is None:
            return question
        allowed = set(scope)
        return question.model_copy(
            update={"mappings": [mapping for mapping in question.mappings if mapping.node_code in allowed]}
        )

    @staticmethod
    def _turns_for(s: InterviewState, code: str) -> list[dict]:
        return [t for t in s.get("turns", []) if t["question_code"] == code]

    @staticmethod
    def _turn(s: InterviewState, code: str, speaker: str, turn_type: str, content: str) -> dict:
        return {
            "seq": len(s.get("turns", [])) + 1,
            "question_code": code,
            "speaker": speaker,
            "turn_type": turn_type,
            "content": content,
        }

    def _trace(self, s: InterviewState, q: Question, control_ids: list[str] | None = None, **fields) -> dict:
        trace = DecisionTrace(
            organization_id=s["organization_id"],
            assessment_id=s["assessment_id"],
            control_ids=control_ids if control_ids is not None else [m.node_code for m in q.mappings],
            module=q.module,
            kb_version=self.d.kb.kb_version,
            **fields,
        )
        self.d.tracer.record(trace)
        return trace.model_dump(mode="json")

    def _sources(self, s: InterviewState, code: str) -> list[TraceSource]:
        return [
            TraceSource(type="interview_turn", ref=f"turn:{t['seq']}")
            for t in self._turns_for(s, code)
            if t["speaker"] == "participant"
        ]

    @staticmethod
    def _document_sources(s: InterviewState, control_ids: list[str] | None = None) -> list[TraceSource]:
        """The accepted document answers shown with the question, or only those for these controls."""
        return [
            # The passage as it is in the document. A corrected answer is the representative's own
            # words, so it is never presented as a quote from the file.
            TraceSource(type="document_span", ref=answer["reference"], excerpt=answer["excerpt"])
            for answer in s.get("document_answers", [])
            if control_ids is None or answer["control_code"] in control_ids
        ]

    def _document_answers_for(self, s: InterviewState, q: Question) -> list[DocumentAnswer]:
        """The accepted document answers to show with this question: each one only once (AGRC-228).

        A subcategory can be informed by several questions (csf-0.3). An accepted answer is shown with
        the question of this session that maps to its subcategory most strongly, the earliest one on a
        tie, and on no other: the later questions combine with that answer instead of repeating it.
        """
        answers = []
        for mapping in q.mappings:
            if self._document_question(s, mapping.node_code) == q.code:
                answers.extend(self.d.document_answers.get(mapping.node_code, []))
        return answers

    def _document_question(self, s: InterviewState, control_code: str) -> str | None:
        """The question of this session that shows the accepted answers about this subcategory."""
        best: tuple[float, int] | None = None
        chosen = None
        for position, code in enumerate(self._question_codes(s)):
            for mapping in self.d.kb.get(code).mappings:
                if mapping.node_code == control_code:
                    rank = (-mapping.confidence, position)
                    if best is None or rank < best:
                        best, chosen = rank, code
        return chosen

    @staticmethod
    def _document_decisions(s: InterviewState) -> list[dict]:
        """Which accepted proposals were shown, and what the representative accepted, for the trace."""
        return [
            {"proposal_id": answer["proposal_id"], "state": answer["state"], "text": answer["text"]}
            for answer in s.get("document_answers", [])
        ]

    @staticmethod
    def _shown_answer(answer: DocumentAnswer) -> str:
        where = answer.file_name
        if answer.state == "corrected":
            return f'- Your organization\'s own words, correcting {where}: "{answer.text}"'
        return f'- {where} says: "{answer.excerpt}"'

    def _model_dialogue(self, q: Question, turns: list[dict]) -> list[dict]:
        """The dialogue every model prompt reads: the plain question, never the accepted answers.

        The interpreter and the follow-up writer get the same input as in an interview without
        documents. Otherwise a follow-up could repeat details from the document as if the
        participant had said them, and the next interpretation would read them (#99 review).
        """
        return [
            {**turn, "content": q.text} if turn["turn_type"] == "question" else turn
            for turn in turns
        ]

    # --------------------------------------------------------------- nodes
    def ask_question(self, s: InterviewState) -> dict:
        q = self._question(s)
        prefix = ""
        if s["current_index"] > 0:
            previous_code = self._question_codes(s)[s["current_index"] - 1]
            previous = s.get("results", {}).get(previous_code, {})
            if previous.get("status") == "not_assessed":
                prefix = (
                    "There isn't enough information to assess this question yet. "
                    "It has been left unassessed for consultant review. "
                    "Let's move on to the next question.\n\n"
                )
            else:
                prefix = "Thank you. Let's move on to the next question.\n\n"
        answers = self._document_answers_for(s, q)
        if answers:
            # The question text stays last, so the turn is still recognised as this question.
            confirmed = "\n".join(self._shown_answer(answer) for answer in answers)
            prefix += (
                "Your organization already confirmed this from its documents:\n"
                f"{confirmed}\n\n"
                "Please tell me whether it still holds in practice and add anything it leaves out.\n\n"
            )
        text = prefix + q.text
        return {
            "pending_message": text,
            "follow_ups_used": 0,
            "ambiguity_clarifications_used": 0,
            "clarifications_used": 0,
            "evidence_asked": False,
            "document_answers": [answer.model_dump() for answer in answers],
            "turns": [self._turn(s, q.code, "agent", "question", text)],
        }

    def record_answer(self, s: InterviewState, answer: str) -> dict:
        q = self._question(s)
        return {"turns": [self._turn(s, q.code, "participant", "answer", answer)]}

    def interpret(self, s: InterviewState) -> dict:
        q = self._question(s)
        turns = self._turns_for(s, q.code)
        system, user = prompts.interpret(q, self._model_dialogue(q, turns))
        meta, fallback, failure = None, False, None
        try:
            interp, meta = self.d.llm.structured(
                prompt_id=prompts.INTERPRET_ID, prompt_version=prompts.INTERPRET_VERSION,
                system=system, user=user, schema=AnswerInterpretation,
            )
        except LLMError as error:
            interp, fallback = heuristic_interpret(turns[-1]["content"]), True
            # Provider exceptions can contain endpoint URLs or response bodies. Keep the durable
            # trace free of that detail: only the failure reason and the time spent (AGRC-262).
            failure = {
                "reason": getattr(error, "reason", "unavailable"),
                "elapsed_ms": getattr(error, "elapsed_ms", None),
                "model_name": getattr(self.d.llm, "model_name", None),
            }
            interp.rationale += f" ({_FALLBACK_NOTES.get(failure['reason'], _FALLBACK_NOTES['unavailable'])})"

        step = decide_next_step(
            interp,
            s.get("follow_ups_used", 0),
            self.d.max_follow_ups,
            s.get("evidence_asked", False),
            s.get("ambiguity_clarifications_used", 0),
            s.get("clarifications_used", 0),
        )
        trace = self._trace(
            s, q,
            decision_type="answer_interpreted",
            sources=self._sources(s, q.code) + self._document_sources(s),
            evidence_nature="attestation",
            model_name=meta.model_name if meta else None,
            prompt_id=meta.prompt_id if meta else "rule:keyword_fallback",
            prompt_version=meta.prompt_version if meta else "0.1.0",
            output={
                "interpretation": interp.model_dump(mode="json"),
                "next_step": step.model_dump(mode="json"),
                **({"document_answers": self._document_decisions(s)} if s.get("document_answers") else {}),
                # AGRC-262: why the model was not used, or where the time of a model call went.
                **({"fallback": failure} if failure else {}),
                **({"model_timings": _timings(meta)} if meta and getattr(meta, "timings", None) else {}),
            },
            rationale=f"{interp.rationale} → {step.reason} [{step.rule_id}]",
            confidence=interp.confidence,
            requires_human_review=step.requires_human_review,
            # A fallback keeps the time the failed call took, so a timeout shows as ~AGRC_LLM_TIMEOUT_S.
            latency_ms=meta.latency_ms if meta else (failure or {}).get("elapsed_ms"),
            fallback_used=fallback,
        )
        return {
            "last_interpretation": interp.model_dump(mode="json"),
            "last_step": step.model_dump(mode="json"),
            "last_fallback": fallback,
            "traces": [trace],
        }

    def clarify(self, s: InterviewState) -> dict:
        q = self._question(s)
        step = NextStep.model_validate(s["last_step"])
        turns = self._turns_for(s, q.code)
        latest_answer = next((t["content"] for t in reversed(turns) if t["speaker"] == "participant"), "")

        if step.rule_id == "rule:low_confidence_clarify":
            system, user = prompts.ambiguity_clarification(
                q, latest_answer, s["last_interpretation"].get("summary", "")
            )
            quote = latest_answer[:80].replace("\n", " ").strip()
            fallback = (
                f'I want to make sure I understood "{quote}". Could you clarify your answer about: '
                f"{q.intent}"
            )
            try:
                out, _ = self.d.llm.structured(
                    prompt_id=prompts.CLARIFY_ID,
                    prompt_version=prompts.CLARIFY_VERSION,
                    system=system,
                    user=user,
                    schema=FollowUpQuestion,
                )
                text = out.question.strip()
                if not text.endswith("?") or len(text) > 400:
                    raise LLMError("clarification is not a single short question")
            except LLMError:
                text = fallback
            updates = {"ambiguity_clarifications_used": s.get("ambiguity_clarifications_used", 0) + 1}
        else:
            earlier = [t["content"] for t in turns if t["speaker"] == "agent" and t["turn_type"] == "clarification"]
            system, user = prompts.clarify(q, latest_answer, earlier)
            try:
                out, _ = self.d.llm.structured(
                    prompt_id=prompts.CLARIFY_ID,
                    prompt_version=prompts.CLARIFY_VERSION,
                    system=system,
                    user=user,
                    schema=Clarification,
                )
                text = out.explanation.strip() or q.clarification
            except LLMError:
                text = q.clarification
            text = f"{text}\n\n{q.text}"
            updates = {"clarifications_used": s.get("clarifications_used", 0) + 1}

        return {
            **updates,
            "pending_message": text,
            "turns": [self._turn(s, q.code, "agent", "clarification", text)],
        }

    def follow_up(self, s: InterviewState) -> dict:
        q = self._question(s)
        step = NextStep.model_validate(s["last_step"])
        missing = step.missing or Missing.redirect
        quote = (
            s["last_interpretation"].get("key_quote")
            or self._turns_for(s, q.code)[-1]["content"][:80]
        )

        if missing is Missing.evidence:
            text = prompts.evidence_request(q, quote)
        else:
            system, user = prompts.follow_up(q, self._model_dialogue(q, self._turns_for(s, q.code)), quote, missing)
            try:
                out, _ = self.d.llm.structured(
                    prompt_id=prompts.FOLLOW_UP_ID,
                    prompt_version=prompts.FOLLOW_UP_VERSION,
                    system=system,
                    user=user,
                    schema=FollowUpQuestion,
                )
                text = out.question.strip()
                if not text.endswith("?") or len(text) > 400:
                    raise LLMError("follow-up is not a single short question")
            except LLMError:
                text = prompts.FALLBACK_FOLLOW_UPS[missing].format(quote=quote, question=q.text)

        turn_type = "evidence_request" if missing is Missing.evidence else "follow_up"
        turn = self._turn(s, q.code, "agent", turn_type, text)

        trace_update = {}
        if missing is Missing.evidence:
            sources = self._sources(s, q.code)
            sources.append(TraceSource(type="interview_turn", ref=f"turn:{turn['seq']}"))
            trace = self._trace(
                s,
                q,
                decision_type="evidence_requested",
                sources=sources,
                prompt_id=step.rule_id,
                prompt_version="0.1.0",
                output={"request": text, "evidence_examples": q.evidence_examples},
                rationale=step.reason,
            )
            trace_update = {"traces": [trace]}

        return {
            **trace_update,
            "pending_message": text,
            "follow_ups_used": s.get("follow_ups_used", 0) + 1,
            "evidence_asked": s.get("evidence_asked", False) or missing is Missing.evidence,
            "turns": [turn],
        }
    def close_control(self, s: InterviewState) -> dict:
        q = self._question(s)
        step = NextStep.model_validate(s["last_step"])
        interp = AnswerInterpretation.model_validate(s["last_interpretation"])
        sources = self._sources(s, q.code)
        # HU-13 design, section 5: a result reached with an answer accepted from a document goes to
        # human review, whatever its status. A "no" that contradicts the document is reviewed too.
        # A document answer belongs to one subcategory, so it only counts for that subcategory.
        review = step.requires_human_review or bool(s.get("document_answers"))
        # HU-07: an answer that contradicts an earlier answer of this interview goes to review too.
        contradictions = self._answer_contradictions(s, q, step.status.value)
        review = review or bool(contradictions)
        result = ControlResult(
            question_code=q.code,
            control_ids=[m.node_code for m in q.mappings],
            status=step.status,
            confidence=interp.confidence,
            reason=step.reason,
            summary=interp.summary,
            follow_ups_used=s.get("follow_ups_used", 0),
            requires_human_review=review,
            evidence_pending=step.status.value in ("implemented", "partially_implemented"),
            supporting_turns=[int(src.ref.split(":")[1]) for src in sources],
        )

        # Many-to-many (AGRC-172): a subcategory that earlier questions of this interview already
        # assessed gets one status from all of those answers. The others keep this answer's status.
        traces = []
        for control_ids, earlier_codes in self._control_groups(s, result.control_ids):
            documents = self._document_sources(s, control_ids)
            group_review = step.requires_human_review or bool(documents) or bool(contradictions)
            if not earlier_codes:
                output = result.model_copy(
                    update={"control_ids": control_ids, "requires_human_review": group_review}
                )
                traces.append(self._trace(
                    s, q, control_ids=control_ids, decision_type="status_assessed", sources=sources + documents,
                    evidence_nature="attestation",
                    prompt_id=step.rule_id, prompt_version="0.1.0",
                    output=output.model_dump(mode="json"), rationale=step.reason,
                    confidence=interp.confidence, requires_human_review=group_review,
                    fallback_used=s.get("last_fallback", False),
                ))
            else:
                answer = (sources + documents, group_review)
                traces.append(self._combined_trace(s, q, result, answer, control_ids, earlier_codes))
        traces += [self._contradiction_trace(s, q, found, sources) for found in contradictions]
        return {
            "results": {q.code: result.model_dump(mode="json")},
            # What a later question needs to combine with this answer, per subcategory.
            "answer_sources": {
                q.code: {
                    "turns": [source.model_dump(mode="json") for source in sources],
                    "documents": [
                        {"control_code": shown["control_code"], "source": source.model_dump(mode="json")}
                        for shown, source in zip(s.get("document_answers", []), self._document_sources(s))
                    ],
                    # A later answer combined with a contradicted one goes to review too: the
                    # combined status rests on an answer in doubt.
                    "requires_human_review": step.requires_human_review or bool(contradictions),
                }
            },
            "current_index": s["current_index"] + 1,
            "traces": traces,
        }

    def _answer_contradictions(
        self, s: InterviewState, q: Question, status: str
    ) -> list[consistency.AnswerContradiction]:
        """HU-07: the contradictions between this answer and the earlier answers of this interview."""
        rules = self.d.kb.consistency_rules
        if not rules:
            return []
        statuses = {code: closed["status"] for code, closed in s.get("results", {}).items()}
        statuses[q.code] = status
        return consistency.find_contradictions(rules, statuses, q.code, self._question_codes(s))

    def _contradiction_trace(
        self,
        s: InterviewState,
        q: Question,
        found: consistency.AnswerContradiction,
        current_sources: list[TraceSource],
    ) -> dict:
        """The contradiction_detected decision: both answers, with the turns of each.

        The sources list the turns of the dependent answer first, then those of each required answer,
        and each side records how many it has, so the turns of every answer can be told apart.
        """
        sources: list[TraceSource] = []
        sides = []
        control_ids: list[str] = []
        for code, status in (found.dependent, *found.required):
            if code == q.code:
                turns = current_sources
                controls = [mapping.node_code for mapping in q.mappings]
            else:
                turns, _ = self._earlier_answer(s, code, [])
                controls = s["results"][code]["control_ids"]
            turns = [source for source in turns if source.type == "interview_turn"]
            sources += turns
            control_ids += [code for code in controls if code not in control_ids]
            sides.append(
                {
                    "question_code": code,
                    "question": self.d.kb.get(code).text,
                    "status": status,
                    "source_count": len(turns),
                }
            )
        dependent, required = sides[0], sides[1:]
        required_codes = [side["question_code"] for side in required]
        rationale = (
            f"{dependent['question_code']} was answered {dependent['status'].replace('_', ' ')}, but "
            f"{' and '.join(required_codes)} {'was' if len(required) == 1 else 'were'} answered not "
            f"implemented. {found.rule.justification}"
        )
        return self._trace(
            s,
            q,
            control_ids=control_ids,
            decision_type="contradiction_detected",
            sources=sources,
            evidence_nature="attestation",
            prompt_id=consistency.RULE_ID,
            prompt_version=consistency.RULE_VERSION,
            output={
                "kind": "answer_vs_answer",
                "rule_id": found.rule.id,
                "rule_confirmation": found.rule.confirmation,
                "dependent": dependent,
                "required": required,
                "justification": found.rule.justification,
            },
            rationale=rationale,
            requires_human_review=True,
        )

    def _control_groups(
        self, s: InterviewState, control_ids: list[str]
    ) -> list[tuple[list[str], tuple[str, ...]]]:
        """The question's controls grouped by what their result rests on.

        Controls assessed by the same earlier questions, and with the same accepted documents, get
        the same status, sources and review flag, so they share one result. A document answer is
        about one subcategory, so it never puts another subcategory of the question into review.
        The groups keep the order of the question's mappings; earlier questions are in interview
        order.
        """
        # Answers from earlier sessions (AGRC-260) were given before any question of this session.
        order = list(s.get("skipped_question_codes", [])) + self._question_codes(s)
        groups: dict[tuple, list[str]] = {}
        for control_id in control_ids:
            earlier = tuple(
                sorted(
                    (code for code, closed in s.get("results", {}).items() if control_id in closed["control_ids"]),
                    key=lambda code: order.index(code) if code in order else len(order),
                )
            )
            documents = [source.ref for source in self._document_sources(s, [control_id])]
            for code in earlier:
                sources, _ = self._earlier_answer(s, code, [control_id])
                documents += [source.ref for source in sources if source.type == "document_span"]
            groups.setdefault((earlier, tuple(sorted(set(documents)))), []).append(control_id)
        return [(controls, earlier) for (earlier, _), controls in groups.items()]

    def _earlier_answer(
        self, s: InterviewState, code: str, control_ids: list[str]
    ) -> tuple[list[TraceSource], bool]:
        """Sources and review flag of an earlier question's answer, for these subcategories only."""
        recorded = s.get("answer_sources", {}).get(code)
        if recorded is None:  # closed before answer_sources was recorded: its turns are still known
            return self._sources(s, code), s["results"][code]["requires_human_review"]
        documents = [
            TraceSource.model_validate(document["source"])
            for document in recorded["documents"]
            if document["control_code"] in control_ids
        ]
        turns = [TraceSource.model_validate(source) for source in recorded["turns"]]
        return turns + documents, recorded["requires_human_review"] or bool(documents)

    def _combined_trace(
        self,
        s: InterviewState,
        q: Question,
        result: ControlResult,
        answer: tuple[list[TraceSource], bool],
        control_ids: list[str],
        earlier_codes: tuple[str, ...],
    ) -> dict:
        earlier = [ControlResult.model_validate(s["results"][code]) for code in earlier_codes]
        closed = [*earlier, result]
        # Sources and review flag of each answer, counting only documents about these subcategories.
        answers = [self._earlier_answer(s, code, control_ids) for code in earlier_codes] + [answer]
        combined = aggregation.combine_answers(
            [
                aggregation.Answer(
                    question_code=item.question_code,
                    status=item.status,
                    confidence=item.confidence,
                    requires_human_review=review,
                )
                for item, (_, review) in zip(closed, answers)
            ]
        )
        # Every answer is cited once: the earlier answers' turns and documents first, then this one's.
        sources: list[TraceSource] = []
        for source in (source for answer_sources, _ in answers for source in answer_sources):
            if source not in sources:
                sources.append(source)
        combined_result = ControlResult(
            question_code=q.code,
            control_ids=control_ids,
            status=combined.status,
            confidence=combined.confidence,
            reason=combined.reason,
            # What the participant said for each question, so the explanation covers every answer.
            summary=" ".join(f"{item.question_code}: {item.summary}" for item in closed),
            follow_ups_used=result.follow_ups_used,
            requires_human_review=combined.requires_human_review,
            evidence_pending=combined.status in (ControlStatus.implemented, ControlStatus.partially_implemented),
            supporting_turns=sorted({turn for item in closed for turn in item.supporting_turns}),
        )
        output = combined_result.model_dump(mode="json")
        output["combined_from"] = [
            {"question_code": item.question_code, "status": item.status.value, "reason": item.reason}
            for item in closed
        ]
        return self._trace(
            s, q, control_ids=control_ids, decision_type="status_assessed", sources=sources,
            evidence_nature="attestation",
            prompt_id=aggregation.RULE_ID, prompt_version=aggregation.RULE_VERSION,
            output=output, rationale=combined.reason,
            confidence=combined.confidence, requires_human_review=combined.requires_human_review,
            fallback_used=s.get("last_fallback", False),
        )

    # -------------------------------------------------------------- routes
    @staticmethod
    def route_after_interpret(s: InterviewState) -> str:
        return Action(s["last_step"]["action"]).value  # "clarify" | "follow_up" | "close"

    def route_after_close(self, s: InterviewState) -> str:
        return "next" if s["current_index"] < len(self._question_codes(s)) else "done"
