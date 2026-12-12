import { useEffect, useRef, useState } from "react";

import { decideAnswerProposal, generateAnswerProposals, listAnswerProposals } from "./api.js";

import { loadInterviewDraft, saveInterviewDraft } from "./draftStorage.js";

const STATE_LABELS = {
  proposed: "Awaiting your decision",
  confirmed: "Confirmed",
  corrected: "Corrected and confirmed",
  rejected: "Rejected",
};

function proposalError(error) {
  if (error?.status === 401) {
    return "Your session has expired. Sign in again to review document suggestions.";
  }
  if (error?.status === 403) {
    return "Only an organization representative can decide these suggestions.";
  }
  if (error?.status === 404) {
    return "These document suggestions were not found, or you no longer have access.";
  }
  return error?.message || "Document suggestions could not be loaded. Try again.";
}

function sourceLocation(proposal) {
  if (proposal.locator?.page) {
    return `page ${proposal.locator.page}`;
  }
  if (proposal.locator?.section) {
    return proposal.locator.section;
  }
  return null;
}

export default function AnswerProposalReview({
  organizationId,
  assessmentId,
  accessToken,
  onBlockingChange,
  sessionId = "",
}) {
  const [proposals, setProposals] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [skipped, setSkipped] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [correction, setCorrection] = useState("");
  const [pendingId, setPendingId] = useState(null);
  const [reloadSequence, setReloadSequence] = useState(0);
  const [notice, setNotice] = useState("");
  const [stateUnknown, setStateUnknown] = useState(false);
  const draftKey = `proposal:${JSON.stringify([sessionId, organizationId, assessmentId])}`;
  const draftRef = useRef(null);
  const accessTokenRef = useRef(accessToken);
  const onBlockingChangeRef = useRef(onBlockingChange);
  const pendingRef = useRef(false);
  const selectionSequenceRef = useRef(0);

  useEffect(() => {
    accessTokenRef.current = accessToken;
  }, [accessToken]);

  useEffect(() => {
    onBlockingChangeRef.current = onBlockingChange;
  }, [onBlockingChange]);

  useEffect(() => {
    let active = true;
    selectionSequenceRef.current += 1;
    setIsLoading(true);
    setSkipped(false);
    setError("");
    setProposals([]);
    setNotice("");
    setStateUnknown(true);
    if (draftRef.current?.key !== draftKey) {
      draftRef.current = { key: draftKey, draft: sessionId ? loadInterviewDraft(draftKey) : null };
    }
    setEditingId(null);
    setCorrection("");
    pendingRef.current = false;
    setPendingId(null);
    onBlockingChangeRef.current?.(true);

    generateAnswerProposals(organizationId, assessmentId, accessTokenRef.current)
      .then((items) => {
        if (!active) return;
        if (!Array.isArray(items)) throw new Error("Invalid document suggestions response.");
        const next = items;
        const draft = draftRef.current?.draft;
        if (
          draft &&
          next.some((item) => item.id === draft.proposalId && item.state === "proposed")
        ) {
          setEditingId(draft.proposalId);
          setCorrection(draft.correctionText ?? draft.content);
        } else if (draft) {
          draftRef.current.draft = null;
          if (sessionId) saveInterviewDraft(draftKey, null);
        }
        setProposals(next);
        setStateUnknown(false);
        onBlockingChangeRef.current?.(next.some((item) => item.state === "proposed"));
      })
      .catch((caught) => {
        if (!active) return;
        setError(proposalError(caught));
        // Do not let the interview make existing proposals stale while their state is unknown.
        onBlockingChangeRef.current?.(true);
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
      selectionSequenceRef.current += 1;
    };
  }, [organizationId, assessmentId, reloadSequence, draftKey, sessionId]);

  function rememberCorrection(proposalId, content) {
    const draft = { proposalId, content, correctionText: content };
    draftRef.current = { key: draftKey, draft };
    if (sessionId) saveInterviewDraft(draftKey, { ...draft, content: content || " " });
  }

  function clearCorrection() {
    draftRef.current = { key: draftKey, draft: null };
    if (sessionId) saveInterviewDraft(draftKey, null);
    setEditingId(null);
    setCorrection("");
  }

  function matchesDecision(decided, proposalId, action, text) {
    const expected = { confirm: "confirmed", correct: "corrected", reject: "rejected" }[action];
    return (
      decided?.id === proposalId &&
      decided.state === expected &&
      (action !== "correct" || decided.final_text === text?.trim())
    );
  }

  function applyAuthoritativeState(next, proposalId, action, text, showNotice = true) {
    setProposals(next);
    setStateUnknown(false);
    const draft = draftRef.current?.draft;
    if (draft && !next.some((item) => item.id === draft.proposalId && item.state === "proposed")) {
      clearCorrection();
    }
    const decided = next.find((item) => item.id === proposalId);
    const matches = matchesDecision(decided, proposalId, action, text);
    if (matches && showNotice) {
      if (action === "confirm") setNotice("Suggestion confirmed.");
      if (action === "correct") setNotice("Corrected answer saved.");
      if (action === "reject") setNotice("Suggestion rejected.");
    }
    onBlockingChangeRef.current?.(next.some((item) => item.state === "proposed"));
    return matches;
  }

  async function decide(proposal, action, text) {
    if (pendingRef.current || stateUnknown) return;
    const selectionSequence = selectionSequenceRef.current;
    pendingRef.current = true;
    setPendingId(proposal.id);
    setError("");
    setNotice("");
    try {
      const updated = await decideAnswerProposal(
        organizationId,
        assessmentId,
        proposal.id,
        text === undefined ? { action } : { action, text: text.trim() },
        accessTokenRef.current,
      );
      if (selectionSequence !== selectionSequenceRef.current) return;
      if (!matchesDecision(updated, proposal.id, action, text)) {
        throw new Error("The decision response could not be verified.");
      }
      const next = proposals.map((item) => (item.id === updated.id ? updated : item));
      const mayHaveSupersededSibling =
        action !== "reject" &&
        proposals.some(
          (item) =>
            item.id !== proposal.id &&
            item.state === "proposed" &&
            item.assessment_control_id === proposal.assessment_control_id,
        );
      if (mayHaveSupersededSibling) {
        const current = await listAnswerProposals(
          organizationId,
          assessmentId,
          accessTokenRef.current,
        );
        if (selectionSequence !== selectionSequenceRef.current) return;
        if (!Array.isArray(current)) throw new Error("Invalid document suggestions response.");
        if (!applyAuthoritativeState(current, proposal.id, action, text)) {
          setError("Your decision could not be confirmed. The latest saved suggestions are shown.");
        }
      } else {
        applyAuthoritativeState(next, proposal.id, action, text);
      }
    } catch (caught) {
      if (selectionSequence !== selectionSequenceRef.current) return;
      const message = proposalError(caught);
      setError(message);
      setStateUnknown(true);
      onBlockingChangeRef.current?.(true);
      try {
        // A failed response does not establish whether the decision was committed.
        const refresh = caught?.status === 409 ? generateAnswerProposals : listAnswerProposals;
        const current = await refresh(organizationId, assessmentId, accessTokenRef.current);
        if (selectionSequence !== selectionSequenceRef.current) return;
        if (!Array.isArray(current))
          throw new Error("Invalid document suggestions response.", { cause: caught });
        const matches = applyAuthoritativeState(
          current,
          proposal.id,
          action,
          text,
          caught?.status !== 409,
        );
        if (caught?.status !== 409 && matches) {
          setError("");
        }
      } catch (refreshError) {
        if (selectionSequence !== selectionSequenceRef.current) return;
        setError(`${message} Refresh failed: ${proposalError(refreshError)}`);
      }
    } finally {
      if (selectionSequence === selectionSequenceRef.current) {
        pendingRef.current = false;
        setPendingId(null);
      }
    }
  }

  const visibleProposals = proposals.filter((item) => item.state !== "superseded");

  return (
    <section className="answer-proposal-review" aria-labelledby="answer-proposal-title">
      <p className="eyebrow">UPLOADED DOCUMENTS</p>
      <h2 id="answer-proposal-title">Review document suggestions</h2>
      <p className="answer-proposal-review-intro">
        A document can suggest an answer, but it is not your organization’s answer until you confirm
        or correct it. Document text remains unverified evidence.
      </p>

      {notice && <p role="status">{notice}</p>}

      {error && (
        <p className="inline-error" role="alert">
          {error}
        </p>
      )}
      {error && !isLoading && !pendingId && (
        <button
          className="secondary-button"
          type="button"
          onClick={() => setReloadSequence((current) => current + 1)}
        >
          Try loading suggestions again
        </button>
      )}
      {(error || skipped) && !isLoading && !pendingId && (
        <div className="answer-proposal-empty">
          <p>
            Continuing without suggestions means suggestions for controls the interview reaches can
            no longer be accepted.
          </p>
          {!skipped && (
            <button
              type="button"
              className="secondary-button"
              onClick={() => {
                setSkipped(true);
                clearCorrection();
                onBlockingChangeRef.current?.(false);
              }}
            >
              Continue without suggestions
            </button>
          )}
          {skipped && <p role="status">You can now continue with the interview.</p>}
        </div>
      )}
      {isLoading && (
        <p className="answer-proposal-empty" role="status">
          Checking uploaded documents…
        </p>
      )}
      {!isLoading && !error && visibleProposals.length === 0 && (
        <p className="answer-proposal-empty">
          No document-based answer suggestions are available. Continue with the interview.
        </p>
      )}

      {!skipped && visibleProposals.length > 0 && (
        <ol className="answer-proposal-list">
          {visibleProposals.map((proposal) => {
            const location = sourceLocation(proposal);
            const isOpen = proposal.state === "proposed";
            const isEditing = editingId === proposal.id;
            const isPending = pendingId === proposal.id;
            return (
              <li className="answer-proposal-card" key={proposal.id}>
                <div className="answer-proposal-card-header">
                  <h3>
                    {proposal.control_code} · {proposal.control_title}
                  </h3>
                  <div className="answer-proposal-tags">
                    <span className="answer-proposal-tag">Document-derived proposal</span>
                    <span className="answer-proposal-tag is-unverified">Unverified</span>
                    <span className={`answer-proposal-tag answer-proposal-tag--${proposal.state}`}>
                      {STATE_LABELS[proposal.state] || proposal.state}
                    </span>
                  </div>
                </div>
                <p className="answer-proposal-text">{proposal.proposed_text}</p>
                <p className="answer-proposal-source">
                  Source: {proposal.file_name}
                  {location ? ` · ${location}` : ""}
                </p>
                <blockquote className="answer-proposal-excerpt">{proposal.excerpt}</blockquote>

                {isOpen && !isEditing && (
                  <div className="answer-proposal-actions">
                    <button
                      type="button"
                      disabled={Boolean(pendingId) || stateUnknown}
                      onClick={() => decide(proposal, "confirm")}
                    >
                      {isPending ? "Saving…" : "Confirm suggestion"}
                    </button>
                    <button
                      type="button"
                      disabled={Boolean(pendingId) || stateUnknown || Boolean(editingId)}
                      onClick={() => {
                        setEditingId(proposal.id);
                        setCorrection(proposal.proposed_text);
                        rememberCorrection(proposal.id, proposal.proposed_text);
                        setError("");
                      }}
                    >
                      Edit and confirm
                    </button>
                    <button
                      className="answer-proposal-reject"
                      type="button"
                      disabled={Boolean(pendingId) || stateUnknown}
                      onClick={() => decide(proposal, "reject")}
                    >
                      Reject suggestion
                    </button>
                  </div>
                )}

                {isOpen && isEditing && (
                  <div className="answer-proposal-edit">
                    <label htmlFor={`proposal-correction-${proposal.id}`}>Corrected answer</label>
                    <textarea
                      id={`proposal-correction-${proposal.id}`}
                      value={correction}
                      maxLength={2000}
                      disabled={Boolean(pendingId)}
                      onChange={(event) => {
                        setCorrection(event.target.value);
                        rememberCorrection(proposal.id, event.target.value);
                      }}
                    />
                    <div className="answer-proposal-actions">
                      <button
                        type="button"
                        disabled={!correction.trim() || Boolean(pendingId) || stateUnknown}
                        onClick={() => decide(proposal, "correct", correction)}
                      >
                        {isPending ? "Saving…" : "Save corrected answer"}
                      </button>
                      <button
                        type="button"
                        disabled={Boolean(pendingId) || stateUnknown}
                        onClick={() => {
                          clearCorrection();
                        }}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                {!isOpen && proposal.final_text && (
                  <p className="answer-proposal-approved">Approved answer: {proposal.final_text}</p>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
