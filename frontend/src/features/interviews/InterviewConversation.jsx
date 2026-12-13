import { useEffect, useRef, useState } from "react";

import InterviewAvatar from "./InterviewAvatar.jsx";
import { getInterview, submitInterviewTurn } from "./api.js";
import { loadInterviewDraft, saveInterviewDraft } from "./draftStorage.js";
import { describeInterviewError, isRetryableInterviewError } from "./errors.js";
import EvidenceUpload from "../organizations/EvidenceUpload.jsx";

const MAX_ANSWER_LENGTH = 10000;

const TURN_TYPE_LABELS = {
  follow_up: "Follow-up",
  clarification: "Clarification",
  evidence_request: "Evidence request",
  contradiction_prompt: "Clarifying a difference",
  summary: "Summary",
};

const EVIDENCE_EXAMPLES = {
  "PR.AA-01":
    "A copy of your offboarding procedure or a redacted record showing when a former employee’s access was disabled.",
  "PR.AA-03":
    "A redacted screenshot or export of the policy requiring MFA for administrator accounts.",
  "PR.AA-05":
    "A redacted record of the last access review showing when it took place and who approved it.",
};
const GENERAL_EVIDENCE_EXAMPLE =
  "A redacted policy, screenshot, or dated record showing how your organization handles the practice described above.";

function newRequestId() {
  if (globalThis.crypto?.randomUUID) {
    return globalThis.crypto.randomUUID();
  }
  return `${Date.now().toString(16)}-${Math.random().toString(16).slice(2)}`;
}

function mergeTurns(current, incoming) {
  const byId = new Map(current.map((turn) => [turn.id, turn]));
  incoming.filter(Boolean).forEach((turn) => byId.set(turn.id, turn));
  return Array.from(byId.values()).sort((a, b) => a.sequence_no - b.sequence_no);
}

export default function InterviewConversation({
  organizationId,
  assessmentId,
  interview,
  accessToken,
  onSessionClosed,
  participantName,
}) {
  const session = interview.session;
  const [savedDraft] = useState(() => {
    if (session?.closed) return null;
    const draft = loadInterviewDraft(session.id);
    const openTurn = mergeTurns([], interview.turns || []).at(-1);
    // Only restore a draft written for the question that is still open.
    return draft && openTurn?.speaker === "agent" && draft.turnId === openTurn.id ? draft : null;
  });
  const [turns, setTurns] = useState(() => mergeTurns([], interview.turns || []));
  const [progress, setProgress] = useState(interview.progress ?? null);
  const [closed, setClosed] = useState(Boolean(session?.closed));
  const [answer, setAnswer] = useState(savedDraft?.content ?? "");
  const [isTyping, setIsTyping] = useState(false);
  const [hasProcessedEvidence, setHasProcessedEvidence] = useState(false);
  const typingTimerRef = useRef(null);
  const [isSending, setIsSending] = useState(false);
  const [waitSeconds, setWaitSeconds] = useState(0);
  const [error, setError] = useState("");
  const [canRetry, setCanRetry] = useState(false);
  const accessTokenRef = useRef(accessToken);
  const pendingRequestRef = useRef(savedDraft?.pending ?? null);
  const sendingRef = useRef(false);
  const activeRef = useRef(true);
  const endRef = useRef(null);
  const answerRef = useRef(null);

  useEffect(() => {
    accessTokenRef.current = accessToken;
  }, [accessToken]);

  useEffect(() => {
    activeRef.current = true;
    return () => {
      activeRef.current = false;
      clearTimeout(typingTimerRef.current);
    };
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [turns.length]);

  const latestTurn = turns[turns.length - 1];
  const latestAgentTurn = [...turns].reverse().find((turn) => turn.speaker === "agent");
  const awaitingAnswer = !closed && latestTurn?.speaker === "agent";
  const showEvidenceUpload = awaitingAnswer && latestTurn?.turn_type === "evidence_request";
  // Model turns take ~20–40 s on the Beta GPU: show how long the current one has been running.
  useEffect(() => {
    if (!isSending) {
      setWaitSeconds(0);
      return undefined;
    }
    const startedAt = Date.now();
    const timer = setInterval(
      () => setWaitSeconds(Math.floor((Date.now() - startedAt) / 1000)),
      1000,
    );
    return () => clearInterval(timer);
  }, [isSending]);

  useEffect(() => {
    if (awaitingAnswer && !isSending) {
      answerRef.current?.focus();
    }
  }, [awaitingAnswer, isSending, turns.length]);

  function storeDraft(content) {
    const pending =
      pendingRequestRef.current?.content === content.trim() ? pendingRequestRef.current : null;
    saveInterviewDraft(
      session.id,
      content.trim() && latestAgentTurn ? { content, pending, turnId: latestAgentTurn.id } : null,
    );
  }

  function updateAnswer(event) {
    const value = event.target.value;
    setAnswer(value);
    storeDraft(value);
    setIsTyping(Boolean(value.trim()));
    setHasProcessedEvidence(false);
    clearTimeout(typingTimerRef.current);
    typingTimerRef.current = setTimeout(() => setIsTyping(false), 1800);
  }

  function stopTyping() {
    clearTimeout(typingTimerRef.current);
    setIsTyping(false);
  }

  async function submit(event) {
    event.preventDefault();
    const content = answer.trim();
    if (!content || !awaitingAnswer || sendingRef.current) {
      return;
    }

    stopTyping();
    sendingRef.current = true;
    setIsSending(true);
    setError("");
    setCanRetry(false);

    const pending =
      pendingRequestRef.current?.content === content
        ? pendingRequestRef.current
        : { content, id: newRequestId() };
    pendingRequestRef.current = pending;
    storeDraft(answer);

    try {
      const receipt = await submitInterviewTurn(
        organizationId,
        assessmentId,
        {
          session_id: session.id,
          content,
          question_id: latestAgentTurn.question_id ?? null,
          replies_to_turn_id: latestAgentTurn.id,
          client_request_id: pending.id,
        },
        accessTokenRef.current,
      );
      if (!activeRef.current) {
        return;
      }
      pendingRequestRef.current = null;
      setAnswer("");
      saveInterviewDraft(session.id, null);

      if (receipt.idempotent_replay) {
        try {
          const refreshed = await getInterview(
            organizationId,
            assessmentId,
            session.id,
            accessTokenRef.current,
          );
          if (!activeRef.current) {
            return;
          }
          setTurns(mergeTurns([], refreshed.turns || []));
          setProgress(refreshed.progress ?? null);
          setClosed(Boolean(refreshed.session?.closed));
          if (refreshed.session?.closed) onSessionClosed?.(session.id);
        } catch {
          if (!activeRef.current) {
            return;
          }
          setTurns((current) => mergeTurns(current, [receipt.turn]));
          setError(
            "Your answer was saved, but the conversation could not be refreshed. Reopen the interview to continue.",
          );
        }
      } else {
        setTurns((current) => mergeTurns(current, [receipt.turn, ...(receipt.agent_turns || [])]));
        if (receipt.progress) setProgress(receipt.progress);
        setClosed(Boolean(receipt.session_closed));
        if (receipt.session_closed) onSessionClosed?.(session.id);
      }
    } catch (caught) {
      if (!activeRef.current) {
        return;
      }
      setError(describeInterviewError(caught));
      setCanRetry(isRetryableInterviewError(caught));
    } finally {
      sendingRef.current = false;
      if (activeRef.current) {
        setIsSending(false);
      }
    }
  }

  const scopeCount = interview.in_scope_controls?.length;
  const avatarState = closed
    ? "completed"
    : isSending
      ? "processing"
      : isTyping && awaitingAnswer
        ? "typing"
        : hasProcessedEvidence
          ? "success"
          : "idle";

  return (
    <section className="interview-conversation" aria-label="Interview">
      <header className="interview-header">
        <div>
          <p className="eyebrow">INTERVIEW</p>
          <h2>{interview.assessment_title || "Assessment interview"}</h2>
          {interview.organization_name && (
            <p className="interview-organization">{interview.organization_name}</p>
          )}
        </div>
        {progress && progress.total > 0 && (
          <div className="interview-progress" aria-label="Assessment progress">
            <div className="interview-progress-label">
              <strong>
                Assessment progress: {progress.completed} of {progress.total} questions
              </strong>
              <span>
                {progress.remaining} remaining · {progress.percentage}%
              </span>
            </div>
            <p>
              Progress counts processed questions, including those left unassessed.
              {progress.not_assessed > 0 && (
                <> {progress.not_assessed} questions not assessed · consultant review required.</>
              )}
            </p>
            <progress value={progress.completed} max={progress.total}>
              {progress.percentage}%
            </progress>
            <details>
              <summary>View completed and remaining questions</summary>
              <ol>
                {progress.questions.map((question) => (
                  <li key={question.code}>
                    {question.code} · {question.module} —{" "}
                    {question.not_assessed
                      ? "Not assessed · consultant review required"
                      : question.completed
                        ? "Completed"
                        : "Remaining"}
                  </li>
                ))}
              </ol>
            </details>
          </div>
        )}
        {typeof scopeCount === "number" && (
          <span className="interview-scope">
            {scopeCount} {scopeCount === 1 ? "control" : "controls"} in scope
          </span>
        )}
      </header>

      <div className="interview-layout">
        <div className="interview-avatar-panel">
          <InterviewAvatar state={avatarState} />
        </div>
        <div className="interview-chat-panel">
          <ol
            className="interview-turns"
            role="log"
            aria-label="Interview conversation"
            aria-live="polite"
          >
            {turns.map((turn) => (
              <li
                key={turn.id}
                className={`interview-turn is-${turn.speaker === "agent" ? "agent" : "participant"}`}
              >
                <div className="interview-turn-meta">
                  <span className="interview-speaker">
                    {turn.speaker === "agent"
                      ? "Agentic GRC Assistant"
                      : turn.participant_id && turn.participant_id === interview.participant_id
                        ? participantName || "You"
                        : "Participant"}
                  </span>
                  {turn.speaker === "agent" && TURN_TYPE_LABELS[turn.turn_type] && (
                    <span className="interview-turn-type">{TURN_TYPE_LABELS[turn.turn_type]}</span>
                  )}
                </div>
                <p>{turn.content}</p>
              </li>
            ))}
            <li ref={endRef} className="interview-end" aria-hidden="true" />
          </ol>
          {showEvidenceUpload && (
            <EvidenceUpload
              key={latestTurn.id}
              organizationId={organizationId}
              assessmentId={assessmentId}
              accessToken={accessToken}
              interviewContext={{
                sessionId: session.id,
                requestTurnId: latestTurn.id,
              }}
              onUploaded={() => setHasProcessedEvidence(true)}
              example={
                EVIDENCE_EXAMPLES[latestTurn.evidence_control_code] ?? GENERAL_EVIDENCE_EXAMPLE
              }
              title={
                latestTurn.evidence_control_code
                  ? `Upload evidence for ${latestTurn.evidence_control_code}`
                  : "Upload evidence"
              }
            />
          )}
          {isSending && (
            <p className="interview-status" role="status">
              Thinking… The assistant is reviewing your answer.
              <span className="interview-status-hint" aria-hidden="true">
                {" "}
                {waitSeconds}s · this usually takes 20–40 seconds
              </span>
            </p>
          )}
          {error && (
            <p className="inline-error" role="alert">
              {error}
            </p>
          )}

          {closed ? (
            <p className="interview-complete" role="status">
              The interview is complete. Your answers were saved and will go to an expert for
              review.
            </p>
          ) : (
            <form className="interview-form" onSubmit={submit}>
              <label htmlFor="interview-answer">Your answer</label>
              <textarea
                id="interview-answer"
                ref={answerRef}
                value={answer}
                onChange={updateAnswer}
                onBlur={stopTyping}
                maxLength={MAX_ANSWER_LENGTH}
                rows={3}
                disabled={isSending || !awaitingAnswer}
                placeholder={awaitingAnswer ? "Describe how this works in your organization." : ""}
              />
              <div className="interview-form-footer">
                <span>
                  {answer.length} / {MAX_ANSWER_LENGTH}
                </span>
                <button
                  className="primary-button"
                  type="submit"
                  disabled={isSending || !awaitingAnswer || !answer.trim()}
                >
                  {isSending ? "Sending…" : canRetry ? "Retry sending" : "Send answer"}
                </button>
              </div>
              {!awaitingAnswer && (
                <p className="interview-hint">
                  There is no open question. Reopen the interview to continue.
                </p>
              )}
            </form>
          )}
        </div>
      </div>
    </section>
  );
}
