import { useEffect, useRef, useState } from "react";

import { getReviewEvidence } from "./api.js";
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

export default function ReviewEvidence({
  resultId,
  organizationId,
  assessmentId,
  controlCode,
  accessToken,
  sessionId,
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

        <button type="button" onClick={() => setAttempt(attempt + 1)}>
          Retry evidence
        </button>
      </div>
    );
  }

  const evidence = current.evidence;

  const documentSources = evidence.sources.filter((item) => item.source_type === "document_span");

  const interviews = evidence.sources.filter((item) => item.source_type === "interview_turn");

  const otherSources = evidence.sources.filter((item) => item.source_type === "other");

  return (
    <div className="review-section review-evidence">
      <h3>Evidence and sources</h3>

      {evidence.evidence_pending && (
        <p>
          <strong>Additional evidence requested.</strong>
        </p>
      )}

      <EvidenceConsistency consistency={evidence.consistency} />

      <h4>Documents linked to this control</h4>

      <p>
        Attached documents still need consultant verification. Current attachments can differ from
        the sources cited when the AI result was saved.
      </p>

      {evidence.linked_documents.length === 0 ? (
        <p>No documents are currently linked to this control.</p>
      ) : (
        <ul>
          {evidence.linked_documents.map((document) => (
            <li key={document.id}>
              <strong>{document.original_filename}</strong>{" "}
              <span>
                ({formatFileSize(document.size_bytes)}
                {document.content_type && `, ${document.content_type}`})
              </span>
            </li>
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
