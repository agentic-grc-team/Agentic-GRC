import { evidenceLabels } from "../evidenceLabels.js";
import { useEffect, useRef, useState } from "react";

import {
  getReviewEvidence,
  openReviewDocument,
  verifyLinkedEvidence,
  withdrawEvidenceVerification,
} from "./api.js";
import ProposedPassages from "./ProposedPassages.jsx";

function formatFileSize(bytes) {
  if (bytes < 1000) {
    return `${bytes} bytes`;
  }

  if (bytes < 1000000) {
    return `${(bytes / 1000).toFixed(1)} KB`;
  }

  return `${(bytes / 1000000).toFixed(1)} MB`;
}

const SOURCE_LABELS = {
  interview_answer: "Interview answer",
  document_passage: "Document passage",
  document_answer: "Answer from a document",
  tenant_check: "Microsoft 365 check",
};

const STANCE_LABELS = {
  in_place: "says the control is in place",
  not_in_place: "says the control is not in place",
};

function ContradictionSide({ side }) {
  return (
    <div className="review-contradiction-side">
      <p>
        <strong>{SOURCE_LABELS[side.source_type] ?? side.source_type}</strong>{" "}
        {STANCE_LABELS[side.stance]}
        {side.outcome && ` (${side.outcome.replaceAll("_", " ")})`}
      </p>
      <blockquote>{side.content}</blockquote>
      <p className="review-source-reference">{side.reference}</p>
    </div>
  );
}

// HU-14: whether the sources of this control agree. Flags are for review and never change the result.
function EvidenceConsistency({ consistency }) {
  if (!consistency) {
    return null;
  }

  if (consistency.verdict === "contradiction") {
    return (
      <section className="review-contradictions" aria-label="Possible contradictions">
        <h4>Possible contradictions ({consistency.contradictions.length})</h4>
        <p>
          These sources disagree about this control. They are flags for your review: nothing has
          been changed in the answers or in this result.
        </p>
        <ul>
          {consistency.contradictions.map((contradiction) => (
            <li key={contradiction.contradiction_id}>
              <p>
                <strong>{contradiction.summary}</strong>
              </p>
              <ContradictionSide side={contradiction.first} />
              <ContradictionSide side={contradiction.second} />
            </li>
          ))}
        </ul>
      </section>
    );
  }

  return (
    <section className="review-contradictions" aria-label="Source consistency">
      <h4>Source consistency</h4>
      {consistency.verdict === "consistent" ? (
        <p>The sources that can be compared agree about this control.</p>
      ) : (
        <p>Not enough evidence to compare sources. {consistency.note}</p>
      )}
    </section>
  );
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

// AGRC-269: a consultant verifies a linked file after reading it. Only a verified file counts as
// independent verification for maturity level 3; linking alone never does.
function LinkedDocument({
  label,
  document,
  resultId,
  accessToken,
  onVerificationChange,
  readOnly,
}) {
  const [isVerifying, setIsVerifying] = useState(false);
  const [note, setNote] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState("");
  const verification = document.verification;

  async function save(action) {
    setIsSaving(true);
    setError("");
    try {
      const response =
        action === "verify"
          ? await verifyLinkedEvidence(resultId, document.id, note, accessToken)
          : await withdrawEvidenceVerification(resultId, document.id, accessToken);
      onVerificationChange(document.id, response.verification ?? null);
      setIsVerifying(false);
      setNote("");
    } catch (saveError) {
      setError(saveError?.message || "Unable to save the verification.");
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <li>
      <strong>{label}</strong>{" "}
      <span>
        ({formatFileSize(document.size_bytes)}
        {document.content_type && `, ${document.content_type}`})
      </span>{" "}
      <button
        type="button"
        className="review-file-button"
        aria-label={label === document.original_filename ? undefined : `Open file ${label}`}
        onClick={() =>
          openReviewDocument(resultId, document.id, document.original_filename, accessToken).catch(
            (openError) => {
              setError(openError.message || "Unable to open the document.");
            },
          )
        }
      >
        Open file
      </button>
      {verification ? (
        <p className="review-verification is-verified">
          {verification.verified_by_you ? "Verified by you" : "Verified by an Aligo consultant"} on{" "}
          {formatDate(verification.verified_at)}.{verification.note && ` ${verification.note}`}{" "}
          {!readOnly && (
            <button
              className="secondary-button"
              type="button"
              disabled={isSaving}
              onClick={() => save("withdraw")}
            >
              Withdraw verification
            </button>
          )}
        </p>
      ) : readOnly ? (
        <p className="review-verification">Not yet verified.</p>
      ) : isVerifying ? (
        <div className="review-verification">
          <label className="review-comment">
            {`Verification note for ${label} (optional)`}
            <textarea
              value={note}
              onChange={(event) => setNote(event.target.value)}
              maxLength={500}
              rows="2"
              disabled={isSaving}
              placeholder="What you checked, e.g. signed and current version."
            />
          </label>
          <button
            className="secondary-button"
            type="button"
            disabled={isSaving}
            onClick={() => save("verify")}
          >
            Confirm verification
          </button>{" "}
          <button
            className="secondary-button"
            type="button"
            disabled={isSaving}
            onClick={() => setIsVerifying(false)}
          >
            Cancel
          </button>
        </div>
      ) : (
        <p className="review-verification">
          Not yet verified.{" "}
          <button
            className="secondary-button"
            type="button"
            aria-label={`Verify ${label}`}
            onClick={() => setIsVerifying(true)}
          >
            Verify
          </button>
        </p>
      )}
      {error && <p role="alert">{error}</p>}
    </li>
  );
}

export default function ReviewEvidence({
  resultId,
  organizationId,
  assessmentId,
  controlCode,
  accessToken,
  sessionId,
  readOnly = false,
}) {
  const [response, setResponse] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const accessTokenRef = useRef(accessToken);
  const sessionKey = sessionId ?? accessToken;

  useEffect(() => {
    accessTokenRef.current = accessToken;
  }, [accessToken]);

  useEffect(() => {
    let active = true;
    setResponse(null);

    async function loadEvidence() {
      try {
        const evidence = await getReviewEvidence(resultId, accessTokenRef.current);

        if (active) {
          setResponse({ resultId, sessionKey, evidence });
        }
      } catch {
        if (active) {
          setResponse({ resultId, sessionKey, error: true });
        }
      }
    }

    loadEvidence();

    return () => {
      active = false;
    };
  }, [resultId, sessionKey, attempt]);

  // Hide old data immediately when the result or session changes.
  let current = null;

  if (response?.resultId === resultId && response?.sessionKey === sessionKey) {
    current = response;
  }

  if (!current) {
    return (
      <div className="review-section">
        <h3>Evidence and sources</h3>
        <p>Loading evidence and sources...</p>
      </div>
    );
  }

  if (current.error) {
    return (
      <div className="review-section">
        <h3>Evidence and sources</h3>

        <p role="alert">
          Unable to load evidence and sources. This does not mean evidence is absent.
        </p>

        <button className="secondary-button" type="button" onClick={() => setAttempt(attempt + 1)}>
          Retry evidence
        </button>
      </div>
    );
  }

  const evidence = current.evidence;

  function updateVerification(documentId, verification) {
    setResponse((previous) =>
      previous?.evidence
        ? {
            ...previous,
            evidence: {
              ...previous.evidence,
              linked_documents: previous.evidence.linked_documents.map((item) =>
                item.id === documentId ? { ...item, verification } : item,
              ),
            },
          }
        : previous,
    );
  }

  const documentSources = evidence.sources.filter((item) => item.source_type === "document_span");

  const interviews = evidence.sources.filter((item) => item.source_type === "interview_turn");

  const otherSources = evidence.sources.filter((item) => item.source_type === "other");

  const labels = evidenceLabels(evidence.linked_documents);
  return (
    <div className="review-section review-evidence">
      <h3>Evidence and sources</h3>

      {evidence.evidence_pending && (
        <p>
          <strong>Evidence was requested when this result was recorded.</strong> See the current
          verification status of each linked document below.
        </p>
      )}

      <EvidenceConsistency consistency={evidence.consistency} />

      <h4>Documents linked to this control</h4>

      <p>
        Attaching a document does not verify it. Open the file and verify it when it supports the
        practice: a verified file can raise the maturity to 3 Managed. Current attachments can
        differ from the sources cited when the AI result was saved.
      </p>

      {evidence.linked_documents.length === 0 ? (
        <p>No documents are currently linked to this control.</p>
      ) : (
        <ul>
          {evidence.linked_documents.map((document) => (
            <LinkedDocument
              label={labels.get(document.id)}
              key={document.id}
              document={document}
              resultId={resultId}
              readOnly={readOnly}
              accessToken={accessToken}
              onVerificationChange={updateVerification}
            />
          ))}
        </ul>
      )}

      {organizationId && assessmentId && controlCode && (
        <ProposedPassages
          key={`${resultId}:${sessionKey}`}
          organizationId={organizationId}
          assessmentId={assessmentId}
          controlCode={controlCode}
          accessToken={accessToken}
          sessionId={sessionKey}
        />
      )}

      <h4>Document sources cited by the AI</h4>

      {documentSources.length === 0 ? (
        <p>No document sources were recorded for this result.</p>
      ) : (
        <ul>
          {documentSources.map((source) => (
            <li key={source.reference}>
              <strong>
                {source.document?.original_filename ||
                  "Document unavailable in this assessment context"}
              </strong>

              <p className="review-source-reference">{source.reference}</p>

              {source.excerpt && <blockquote>{source.excerpt}</blockquote>}
            </li>
          ))}
        </ul>
      )}

      <h4>Interview statements</h4>

      <p>
        Statements from the interview are attestations, not documentary evidence. Statements marked
        as quoted from the transcript are the participant's saved answers.
      </p>

      {interviews.length === 0 ? (
        <p>No interview sources were recorded for this result.</p>
      ) : (
        <ul>
          {interviews.map((source) => (
            <li key={source.reference}>
              <span className="review-source-reference">{source.reference}</span>

              {source.excerpt ? (
                <>
                  <blockquote>{source.excerpt}</blockquote>
                  <p className="review-source-reference">
                    {source.from_transcript
                      ? "Quoted from the interview transcript."
                      : "Saved citation, not found in this assessment's transcript."}
                  </p>
                </>
              ) : (
                <p>No saved excerpt available.</p>
              )}
            </li>
          ))}
        </ul>
      )}

      {otherSources.length > 0 && (
        <>
          <h4>Other source references</h4>

          <ul>
            {otherSources.map((source) => (
              <li key={source.reference}>{source.reference} — source not resolved</li>
            ))}
          </ul>
        </>
      )}

      {evidence.skipped_source_count > 0 && (
        <p>Some saved source entries could not be displayed.</p>
      )}
    </div>
  );
}
