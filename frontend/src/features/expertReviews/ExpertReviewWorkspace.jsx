import { useEffect, useRef, useState } from "react";

import ReadRecovery from "../../components/ReadRecovery.jsx";

import { listPendingReviews, listReviewedResults, submitReviewDecision } from "./api.js";

import ReviewEvidence from "./ReviewEvidence.jsx";
import ReviewTrace from "./ReviewTrace.jsx";

function formatValue(value) {
  return value.replaceAll("_", " ");
}

const outcomeLabels = {
  accepted: "accepted",
  modified: "marked as modified",
  rejected: "rejected",
};

const DECISION_COOLDOWN_MS = 1000;
const NOTICE_DURATION_MS = 3000;
const NOTICE_EXIT_MS = 250;

// Aligo's maturity scale (handover 06_classification, section 7); 0 is never set by a consultant.
const MATURITY_OPTIONS = [
  ["1", "Performed"],
  ["2", "Documented"],
  ["3", "Managed"],
  ["4", "Quantitatively Managed"],
  ["5", "Optimizing"],
];

// Expert reviews shows one organization at a time (UAT 2026-12-09): it opens on the organization
// active elsewhere in the app, and the consultant switches with the Organization selector.
function reviewOrganizations(pending, reviewed, completed) {
  const names = new Map();
  for (const item of [...pending, ...reviewed, ...(completed ? [completed] : [])]) {
    if (!names.has(item.organization_id)) {
      names.set(item.organization_id, item.organization_name || item.organization_id);
    }
  }
  return Array.from(names, ([id, name]) => ({
    id,
    name,
    pending: pending.filter((item) => item.organization_id === id).length,
  })).sort((left, right) => left.name.localeCompare(right.name));
}

export default function ExpertReviewWorkspace({
  accessToken,
  sessionId,
  initialOrganizationId = "",
  onOrganizationChange,
}) {
  const [reviews, setReviews] = useState([]);
  const [reviewedResults, setReviewedResults] = useState([]);
  const [view, setView] = useState("pending");
  const [selectedReviewedId, setSelectedReviewedId] = useState("");
  const [selectedResultId, setSelectedResultId] = useState("");
  const [comment, setComment] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [reviewsReload, setReviewsReload] = useState(0);
  const [loadFailed, setLoadFailed] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [noticeExiting, setNoticeExiting] = useState(false);
  const [isCoolingDown, setIsCoolingDown] = useState(false);
  const [completedAssessment, setCompletedAssessment] = useState(null);
  const [organizationId, setOrganizationId] = useState(initialOrganizationId);

  const [isEditing, setIsEditing] = useState(false);
  const [editedStatus, setEditedStatus] = useState("");
  const [editedExplanation, setEditedExplanation] = useState("");
  const [justification, setJustification] = useState("");
  const [notAssessedReason, setNotAssessedReason] = useState("");
  const [maturityCurrent, setMaturityCurrent] = useState("");
  const [maturityTarget, setMaturityTarget] = useState("");
  // AGRC-270: optional levels the consultant sets while accepting the agent's result.
  const [acceptCurrent, setAcceptCurrent] = useState("");
  const [acceptTarget, setAcceptTarget] = useState("");

  const sessionRef = useRef(null);
  const accessTokenRef = useRef(accessToken);
  const headingRef = useRef(null);
  const noticeTimerRef = useRef(null);
  const noticeExitTimerRef = useRef(null);
  const cooldownTimerRef = useRef(null);
  const submissionRef = useRef(false);
  const sessionKey = sessionId ?? accessToken;

  function clearTransitionTimers() {
    clearTimeout(noticeTimerRef.current);
    clearTimeout(noticeExitTimerRef.current);
    clearTimeout(cooldownTimerRef.current);
  }

  function clearNotice() {
    clearTimeout(noticeTimerRef.current);
    clearTimeout(noticeExitTimerRef.current);
    setNotice("");
    setNoticeExiting(false);
  }

  useEffect(() => {
    accessTokenRef.current = accessToken;
  }, [accessToken]);

  function resetEditor() {
    setIsEditing(false);
    setEditedStatus("");
    setEditedExplanation("");
    setJustification("");
    setNotAssessedReason("");
    setMaturityCurrent("");
    setMaturityTarget("");
    setAcceptCurrent("");
    setAcceptTarget("");
  }

  useEffect(() => {
    let isActive = true;

    const session = {};
    sessionRef.current = session;

    setReviews([]);
    setReviewedResults([]);
    setSelectedResultId("");
    setComment("");
    setError("");
    setLoadFailed(false);
    setNotice("");
    setNoticeExiting(false);
    setIsCoolingDown(false);
    setCompletedAssessment(null);
    setIsLoading(true);
    setIsSubmitting(false);
    submissionRef.current = false;

    setIsEditing(false);
    setEditedStatus("");
    setEditedExplanation("");
    setJustification("");
    setNotAssessedReason("");
    setMaturityCurrent("");
    setMaturityTarget("");

    async function loadReviews() {
      try {
        const [pendingReviews, reviewed] = await Promise.all([
          listPendingReviews(accessTokenRef.current),
          listReviewedResults(accessTokenRef.current),
        ]);

        if (isActive) {
          setReviews(pendingReviews);
          setReviewedResults(reviewed);
        }
      } catch (requestError) {
        if (isActive) {
          setLoadFailed(true);
          setError(requestError.message || "Unable to load pending reviews.");
        }
      } finally {
        if (isActive) {
          setIsLoading(false);
        }
      }
    }

    loadReviews();

    return () => {
      isActive = false;
      clearTransitionTimers();

      if (sessionRef.current === session) {
        sessionRef.current = null;
      }
    };
  }, [sessionKey, reviewsReload]);

  const organizations = reviewOrganizations(reviews, reviewedResults, completedAssessment);
  const activeOrganizationId = organizations.some((item) => item.id === organizationId)
    ? organizationId
    : (organizations.find((item) => item.pending > 0) ?? organizations[0])?.id || "";
  const visibleReviews = reviews.filter((item) => item.organization_id === activeOrganizationId);
  const visibleReviewed = reviewedResults.filter(
    (item) => item.organization_id === activeOrganizationId,
  );
  const review = completedAssessment
    ? null
    : (visibleReviews.find((item) => item.result_id === selectedResultId) ?? visibleReviews[0]);
  const reviewed =
    visibleReviewed.find((item) => item.result_id === selectedReviewedId) ?? visibleReviewed[0];

  useEffect(() => {
    if (activeOrganizationId) onOrganizationChange?.(activeOrganizationId);
  }, [onOrganizationChange, activeOrganizationId]);

  function selectOrganization(event) {
    setOrganizationId(event.target.value);
    setCompletedAssessment(null);
    setSelectedResultId("");
    setSelectedReviewedId("");
    setComment("");
    resetEditor();
    setError("");
    clearNotice();
  }

  useEffect(() => {
    if (notice) {
      headingRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    }
  }, [notice, review?.result_id, completedAssessment]);

  function selectResult(event) {
    setCompletedAssessment(null);
    setSelectedResultId(event.target.value);
    setComment("");
    resetEditor();
    setError("");
    clearNotice();
  }

  function startEditing() {
    if (!review || isSubmitting || isCoolingDown) {
      return;
    }

    setEditedStatus(review.control_status);
    setEditedExplanation(review.explanation);
    setJustification(review.justification || "");
    setNotAssessedReason(review.not_assessed_reason || "");
    setMaturityCurrent(review.maturity_current == null ? "" : String(review.maturity_current));
    setMaturityTarget(review.maturity_target == null ? "" : String(review.maturity_target));
    setIsEditing(true);
    setError("");
    clearNotice();
  }

  function cancelEditing() {
    resetEditor();
    setError("");
  }

  async function handleDecision(outcome) {
    if (!review || isSubmitting || isCoolingDown || submissionRef.current) {
      return;
    }

    const session = sessionRef.current;
    const resultId = review.result_id;
    const trimmedComment = comment.trim();

    setError("");
    clearNotice();

    if ((outcome === "modified" || outcome === "rejected") && trimmedComment === "") {
      setError("A review comment is required when modifying or rejecting a result.");
      return;
    }

    let modifiedResult = null;

    if (outcome === "modified") {
      if (!isEditing) {
        return;
      }

      const explanation = editedExplanation.trim();

      if (explanation === "") {
        setError("An explanation is required for a modified result.");
        return;
      }

      if (editedStatus === "not_applicable" && justification.trim() === "") {
        setError("A justification is required for not applicable.");
        return;
      }

      if (editedStatus === "not_assessed" && notAssessedReason.trim() === "") {
        setError("A reason is required for not assessed.");
        return;
      }

      modifiedResult = {
        control_status: editedStatus,
        explanation: explanation,
      };

      if (editedStatus === "not_applicable") {
        modifiedResult.justification = justification.trim();
      }

      if (editedStatus === "not_assessed") {
        modifiedResult.not_assessed_reason = notAssessedReason.trim();
      }

      // AGRC-192: only a level the consultant changed is sent, so the server keeps the others.
      // Choosing "Derive by rule" or "Default target" over a saved level sends null to clear it.
      if (editedStatus !== "not_applicable") {
        if (maturityCurrent !== String(review.maturity_current ?? "")) {
          modifiedResult.maturity_current = maturityCurrent === "" ? null : Number(maturityCurrent);
        }
        if (maturityTarget !== String(review.maturity_target ?? "")) {
          modifiedResult.maturity_target = maturityTarget === "" ? null : Number(maturityTarget);
        }
      }
    }

    submissionRef.current = true;
    setIsSubmitting(true);

    try {
      let response;

      const acceptedLevels = {};
      if (outcome === "accepted" && review.control_status !== "not_applicable") {
        if (acceptCurrent !== "") {
          acceptedLevels.maturity_current = Number(acceptCurrent);
        }
        if (acceptTarget !== "") {
          acceptedLevels.maturity_target = Number(acceptTarget);
        }
      }

      if (Object.keys(acceptedLevels).length > 0) {
        response = await submitReviewDecision(
          resultId,
          outcome,
          trimmedComment,
          accessTokenRef.current,
          null,
          acceptedLevels,
        );
      } else if (outcome === "modified") {
        response = await submitReviewDecision(
          resultId,
          outcome,
          trimmedComment,
          accessTokenRef.current,
          modifiedResult,
        );
      } else {
        response = await submitReviewDecision(
          resultId,
          outcome,
          trimmedComment,
          accessTokenRef.current,
        );
      }

      if (sessionRef.current !== session) {
        return;
      }

      const afterRejection = review.rejected === true;
      setNotice(
        response.outcome === "rejected"
          ? "The result was rejected. Provide the consultant version to finish this control."
          : afterRejection
            ? "The consultant version was saved."
            : `The result was successfully ${outcomeLabels[response.outcome]}.`,
      );
      setNoticeExiting(false);
      setIsCoolingDown(true);
      cooldownTimerRef.current = setTimeout(() => setIsCoolingDown(false), DECISION_COOLDOWN_MS);
      noticeTimerRef.current = setTimeout(() => {
        setNoticeExiting(true);
        noticeExitTimerRef.current = setTimeout(() => setNotice(""), NOTICE_EXIT_MS);
      }, NOTICE_DURATION_MS);

      listReviewedResults(accessTokenRef.current)
        .then((items) => {
          if (sessionRef.current === session) setReviewedResults(items);
        })
        .catch(() => {});

      // AGRC-264: a rejected result stays the control's latest version, so it stays in the queue
      // until the consultant gives their version; the assessment cannot be completed before that.
      if (response.outcome === "rejected") {
        setReviews((currentReviews) =>
          currentReviews.map((item) =>
            item.result_id === resultId
              ? { ...item, rejected: true, rejection_comment: trimmedComment }
              : item,
          ),
        );
        setComment("");
        resetEditor();
        return;
      }

      setReviews((currentReviews) => currentReviews.filter((item) => item.result_id !== resultId));

      const nextInAssessment = reviews.find(
        (item) => item.assessment_id === review.assessment_id && item.result_id !== resultId,
      );
      setCompletedAssessment(
        nextInAssessment
          ? null
          : {
              assessment_id: review.assessment_id,
              assessment_title: review.assessment_title,
              organization_id: review.organization_id,
              organization_name: review.organization_name,
            },
      );
      setSelectedResultId(nextInAssessment?.result_id ?? "");
      setComment("");
      resetEditor();
    } catch (requestError) {
      if (sessionRef.current === session) {
        setError(requestError.message || "Unable to submit review.");
      }
    } finally {
      if (sessionRef.current === session) {
        submissionRef.current = false;
        setIsSubmitting(false);
      }
    }
  }

  if (isLoading) {
    return <p role="status">Loading pending reviews...</p>;
  }

  if (loadFailed) {
    return (
      <section className="expert-review-workspace">
        <p className="eyebrow">EXPERT REVIEW</p>
        <h1>Unable to load pending reviews</h1>
        <ReadRecovery
          message={error}
          label="Retry loading reviews"
          onRetry={() => setReviewsReload((count) => count + 1)}
        />
      </section>
    );
  }

  if (error && reviews.length === 0) {
    return <p role="alert">{error}</p>;
  }

  const viewTabs = (
    <div className="review-view-tabs" role="tablist" aria-label="Review results">
      <button
        type="button"
        role="tab"
        aria-selected={view === "pending"}
        onClick={() => setView("pending")}
      >
        Pending ({visibleReviews.length})
      </button>
      <button
        type="button"
        role="tab"
        aria-selected={view === "reviewed"}
        onClick={() => setView("reviewed")}
      >
        Reviewed ({visibleReviewed.length})
      </button>
    </div>
  );

  const organizationPicker = organizations.length > 1 && (
    <label className="review-comment">
      Organization
      <select
        value={activeOrganizationId}
        onChange={selectOrganization}
        disabled={isSubmitting || isCoolingDown}
      >
        {organizations.map((item) => (
          <option key={item.id} value={item.id}>
            {item.pending ? `${item.name} (${item.pending} pending)` : item.name}
          </option>
        ))}
      </select>
    </label>
  );

  if (view === "reviewed") {
    const grouped = new Map();
    for (const item of visibleReviewed) {
      if (!grouped.has(item.assessment_id)) grouped.set(item.assessment_id, []);
      grouped.get(item.assessment_id).push(item);
    }
    return (
      <section className="expert-review-workspace" ref={headingRef}>
        <p className="eyebrow">EXPERT REVIEW</p>
        {viewTabs}
        {organizationPicker}
        {!reviewed ? (
          <div className="review-section">
            <h3>No reviewed results</h3>
            <p>Completed review decisions will appear here.</p>
          </div>
        ) : (
          <>
            <label className="review-comment">
              Reviewed control
              <select
                value={reviewed.result_id}
                onChange={(event) => setSelectedReviewedId(event.target.value)}
              >
                {Array.from(grouped, ([assessmentId, items]) => (
                  <optgroup key={assessmentId} label={items[0].assessment_title || assessmentId}>
                    {items.map((item) => (
                      <option key={item.result_id} value={item.result_id}>
                        {item.control_code} · {item.control_title}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
            <p className="muted-copy">
              Assessment: {reviewed.assessment_title || reviewed.assessment_id}
            </p>
            <h1>{reviewed.control_code}</h1>
            <h2>{reviewed.control_title}</h2>
            <div className="review-section" role="note">
              <h3>Review decision · {formatValue(reviewed.outcome)}</h3>
              <p>Reviewed {new Date(reviewed.reviewed_at).toLocaleString()}.</p>
              <p>
                <strong>Final status:</strong>{" "}
                {formatValue(reviewed.final_status || reviewed.control_status)}
              </p>
              {reviewed.review_comment && (
                <p>
                  <strong>Comment:</strong> {reviewed.review_comment}
                </p>
              )}
              {reviewed.final_explanation && (
                <p>
                  <strong>Final explanation:</strong> {reviewed.final_explanation}
                </p>
              )}
              {reviewed.outcome === "rejected" && !reviewed.resulting_result_id && (
                <p>The consultant version is still pending.</p>
              )}
            </div>
            <div className="review-section">
              <h3>Original AI explanation</h3>
              <p>{reviewed.explanation}</p>
            </div>
            <ReviewEvidence
              resultId={reviewed.result_id}
              organizationId={reviewed.organization_id}
              assessmentId={reviewed.assessment_id}
              controlCode={reviewed.control_code}
              accessToken={accessToken}
              sessionId={sessionKey}
              readOnly
            />
            <ReviewTrace
              resultId={reviewed.result_id}
              accessToken={accessToken}
              sessionId={sessionKey}
            />
          </>
        )}
      </section>
    );
  }

  if (visibleReviews.length === 0 && !completedAssessment) {
    return (
      <section className="expert-review-workspace" ref={headingRef}>
        <p className="eyebrow">EXPERT REVIEW</p>
        {viewTabs}
        {organizationPicker}
        <h1>Review queue complete</h1>

        {notice && (
          <p role="status" className={`review-notice ${noticeExiting ? "is-exiting" : ""}`}>
            {notice}
          </p>
        )}

        <div className="review-section">
          <h3>No pending results</h3>
          <p>
            {reviews.length === 0
              ? "There are currently no AI-generated results waiting for expert review."
              : "This organization has no AI-generated results waiting for expert review."}
          </p>
        </div>
      </section>
    );
  }

  if (completedAssessment) {
    return (
      <section className="expert-review-workspace" ref={headingRef}>
        <p className="eyebrow">EXPERT REVIEW</p>
        {viewTabs}
        {organizationPicker}
        <p className="review-context-label">Assessment</p>
        <h1>{completedAssessment.assessment_title || completedAssessment.assessment_id}</h1>
        {notice && (
          <p role="status" className={`review-notice ${noticeExiting ? "is-exiting" : ""}`}>
            {notice}
          </p>
        )}
        <div className="review-section">
          <h3>Assessment review complete</h3>
          <p>There are no more pending results in this assessment.</p>
          {visibleReviews.length === 0 && (
            <p>No other assessments in this organization have pending results.</p>
          )}
        </div>
        {visibleReviews.length > 0 && (
          <button
            type="button"
            className="review-continue-button"
            disabled={isCoolingDown}
            onClick={() => {
              setCompletedAssessment(null);
              setSelectedResultId(visibleReviews[0].result_id);
              clearNotice();
            }}
          >
            Review next assessment
          </button>
        )}
      </section>
    );
  }

  const reviewsByAssessment = new Map();
  for (const item of visibleReviews) {
    if (!reviewsByAssessment.has(item.assessment_id)) {
      reviewsByAssessment.set(item.assessment_id, []);
    }
    reviewsByAssessment.get(item.assessment_id).push(item);
  }

  return (
    <section className="expert-review-workspace" ref={headingRef}>
      <p className="eyebrow">EXPERT REVIEW</p>
      {viewTabs}
      {organizationPicker}
      {notice && (
        <p role="status" className={`review-notice ${noticeExiting ? "is-exiting" : ""}`}>
          {notice}
        </p>
      )}
      <div className="review-context">
        <span className="review-context-label">Assessment</span>
        <strong>{review.assessment_title || review.assessment_id}</strong>
        <span className="review-context-label">Current control</span>
        <strong>
          {review.control_code} · {review.control_title}
        </strong>
      </div>
      <label className="review-comment">
        Pending result
        <select
          value={review.result_id}
          onChange={selectResult}
          disabled={isSubmitting || isCoolingDown}
        >
          {Array.from(reviewsByAssessment, ([assessmentId, items]) => (
            <optgroup key={assessmentId} label={items[0].assessment_title || assessmentId}>
              {items.map((item) => (
                <option key={item.result_id} value={item.result_id}>
                  {item.rejected ? `${item.control_code} (rejected)` : item.control_code}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </label>
      {review.assessment_title && (
        <p className="muted-copy">Assessment: {review.assessment_title}</p>
      )}
      <h1>{review.control_code}</h1>
      <h2>{review.control_title}</h2>

      {review.rejected && (
        <div className="review-section" role="note">
          <h3>Rejected AI result</h3>
          <p>
            You rejected this result. Provide the consultant version so the control has a final
            result and the assessment can be completed.
          </p>
          {review.rejection_comment && (
            <p>
              <strong>Rejection comment:</strong> {review.rejection_comment}
            </p>
          )}
        </div>
      )}

      {review.partial_assessment && (
        <div className="review-section" role="note">
          <h3>{review.partial_assessment.label}</h3>
          <p>
            {`This subcategory rests on ${review.partial_assessment.questions.join(", ")}, which covers: ${review.partial_assessment.covered}`}
          </p>
          <p>Left out (the report says so next to the status):</p>
          <ul>
            {review.partial_assessment.left_out.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="review-summary">
        <p>
          <strong>Proposed status:</strong> {formatValue(review.control_status)}
        </p>

        <p>
          <strong>Current maturity:</strong> {review.maturity_current ?? "Not available"}
        </p>

        {review.maturity_target != null && (
          <p>
            <strong>Target maturity:</strong> {review.maturity_target}
          </p>
        )}

        <p>
          <strong>AI confidence:</strong>{" "}
          {review.confidence == null ? "Not available" : `${Math.round(review.confidence * 100)}%`}
        </p>
      </div>

      <div className="review-section">
        <h3>AI explanation</h3>
        <p>{review.explanation}</p>
      </div>

      <div className="review-section">
        <h3>Evidence summary</h3>
        <p>{review.evidence_summary?.trim() || "No evidence summary available."}</p>
      </div>

      <ReviewEvidence
        resultId={review.result_id}
        organizationId={review.organization_id}
        assessmentId={review.assessment_id}
        controlCode={review.control_code}
        accessToken={accessToken}
        sessionId={sessionKey}
      />

      <ReviewTrace resultId={review.result_id} accessToken={accessToken} sessionId={sessionKey} />

      {isEditing && (
        <div className="review-section">
          <h3>Edit result</h3>

          <label className="review-comment">
            Modified status
            <select
              value={editedStatus}
              onChange={(event) => setEditedStatus(event.target.value)}
              disabled={isSubmitting}
            >
              <option value="implemented">Implemented</option>
              <option value="partially_implemented">Partially implemented</option>
              <option value="not_implemented">Not implemented</option>
              <option value="not_applicable">Not applicable</option>
              <option value="not_assessed">Not assessed</option>
            </select>
          </label>

          <label className="review-comment">
            Modified explanation
            <textarea
              value={editedExplanation}
              onChange={(event) => setEditedExplanation(event.target.value)}
              disabled={isSubmitting}
              rows="5"
            />
          </label>

          {editedStatus === "not_applicable" && (
            <label className="review-comment">
              Justification for not applicable
              <textarea
                value={justification}
                onChange={(event) => setJustification(event.target.value)}
                disabled={isSubmitting}
                rows="3"
              />
            </label>
          )}

          {editedStatus === "not_assessed" && (
            <label className="review-comment">
              Reason for not assessed
              <textarea
                value={notAssessedReason}
                onChange={(event) => setNotAssessedReason(event.target.value)}
                disabled={isSubmitting}
                rows="3"
              />
            </label>
          )}

          {editedStatus !== "not_applicable" && (
            <>
              <p className="muted-copy">
                Maturity uses Aligo&apos;s five-level scale, an industry convention rather than a
                NIST rating. Leave a level on &quot;Derive by rule&quot; to use the provisional rule
                and the default target.
              </p>

              <label className="review-comment">
                Current maturity
                <select
                  value={maturityCurrent}
                  onChange={(event) => setMaturityCurrent(event.target.value)}
                  disabled={isSubmitting}
                >
                  <option value="">Derive by rule (provisional)</option>
                  {MATURITY_OPTIONS.map(([value, label]) => (
                    <option key={value} value={value}>
                      {`${value} ${label}`}
                    </option>
                  ))}
                </select>
              </label>

              {editedStatus === "not_implemented" && Number(maturityCurrent) >= 2 && (
                <p className="muted-copy" role="note">
                  A Not implemented result is usually level 0 or 1. Explain a higher level in the
                  review comment.
                </p>
              )}

              <label className="review-comment">
                Target maturity
                <select
                  value={maturityTarget}
                  onChange={(event) => setMaturityTarget(event.target.value)}
                  disabled={isSubmitting}
                >
                  <option value="">Default target (provisional)</option>
                  {MATURITY_OPTIONS.map(([value, label]) => (
                    <option key={value} value={value}>
                      {`${value} ${label}`}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
        </div>
      )}

      {!isEditing && !review.rejected && review.control_status !== "not_applicable" && (
        <fieldset className="review-accept-maturity">
          <legend>Maturity when accepting (optional)</legend>
          <p className="muted-copy">
            Set Aligo&apos;s maturity levels if you know them. Leave them on the default to keep the
            provisional rule.
          </p>

          <label className="review-comment">
            Accepted current maturity
            <select
              value={acceptCurrent}
              onChange={(event) => setAcceptCurrent(event.target.value)}
              disabled={isSubmitting}
            >
              <option value="">Derive by rule (provisional)</option>
              {MATURITY_OPTIONS.map(([value, label]) => (
                <option key={value} value={value}>
                  {`${value} ${label}`}
                </option>
              ))}
            </select>
          </label>

          <label className="review-comment">
            Accepted target maturity
            <select
              value={acceptTarget}
              onChange={(event) => setAcceptTarget(event.target.value)}
              disabled={isSubmitting}
            >
              <option value="">Default target (provisional)</option>
              {MATURITY_OPTIONS.map(([value, label]) => (
                <option key={value} value={value}>
                  {`${value} ${label}`}
                </option>
              ))}
            </select>
          </label>
        </fieldset>
      )}

      <label className="review-comment">
        Review comment
        <textarea
          value={comment}
          onChange={(event) => setComment(event.target.value)}
          disabled={isSubmitting}
          rows="5"
          placeholder="Explain your review decision..."
        />
      </label>

      {error && <p role="alert">{error}</p>}

      <div className="review-actions">
        {!isEditing && review.rejected && (
          <button type="button" disabled={isSubmitting || isCoolingDown} onClick={startEditing}>
            Provide consultant version
          </button>
        )}

        {!isEditing && !review.rejected && (
          <>
            <button
              type="button"
              disabled={isSubmitting || isCoolingDown}
              onClick={() => handleDecision("accepted")}
            >
              Accept
            </button>

            <button type="button" disabled={isSubmitting || isCoolingDown} onClick={startEditing}>
              Edit result
            </button>

            <button
              type="button"
              disabled={isSubmitting || isCoolingDown}
              onClick={() => handleDecision("rejected")}
            >
              Reject
            </button>
          </>
        )}

        {isEditing && (
          <>
            <button
              type="button"
              disabled={isSubmitting || isCoolingDown}
              onClick={() => handleDecision("modified")}
            >
              {review.rejected ? "Submit consultant version" : "Submit modified result"}
            </button>

            <button type="button" disabled={isSubmitting} onClick={cancelEditing}>
              Cancel editing
            </button>
          </>
        )}
      </div>
    </section>
  );
}
