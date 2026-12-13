import { useEffect, useRef, useState } from "react";

import { getGapAnalysisRuns, regenerateGapAnalysis } from "./api.js";
import GapList from "./GapList.jsx";

const TRIGGER_LABELS = {
  completion: "Saved when the assessment was completed",
  regeneration: "Regenerated",
};

function formatSavedAt(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function author(run) {
  if (run.requested_by_you) return "You";
  if (run.trigger === "completion") return "—";
  return "An Aligo consultant";
}

// HU-16 / AGRC-272: every saved gap analysis of the assessment. A saved run is a snapshot: it is shown
// read-only and never changes when results change later. Consultants and administrators can save a
// new run once the assessment is completed; the backend enforces both rules.
export default function GapRunHistory({
  organizationId,
  assessmentId,
  accessToken,
  canRegenerate = false,
  isCompleted = false,
}) {
  const [runs, setRuns] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [openRunId, setOpenRunId] = useState(null);
  const [isRegenerating, setIsRegenerating] = useState(false);
  const [actionError, setActionError] = useState("");
  const [status, setStatus] = useState("");
  const accessTokenRef = useRef(accessToken);

  useEffect(() => {
    accessTokenRef.current = accessToken;
  }, [accessToken]);

  useEffect(() => {
    let active = true;
    setRuns(null);
    setLoadError("");

    getGapAnalysisRuns(organizationId, assessmentId, accessTokenRef.current)
      .then((loaded) => {
        if (active) setRuns(loaded);
      })
      .catch((error) => {
        if (active) setLoadError(error?.message || "Unable to load the saved gap analyses.");
      });

    return () => {
      active = false;
    };
  }, [organizationId, assessmentId, attempt]);

  async function regenerate() {
    setIsRegenerating(true);
    setActionError("");
    setStatus("");
    try {
      const run = await regenerateGapAnalysis(organizationId, assessmentId, accessTokenRef.current);
      setRuns((current) => [run, ...(current || [])]);
      setStatus(`A new gap analysis was saved with ${run.gap_count} gap(s).`);
    } catch (error) {
      setActionError(error?.message || "Unable to regenerate the gap analysis.");
    } finally {
      setIsRegenerating(false);
    }
  }

  const openRun = runs?.find((run) => run.id === openRunId) || null;

  return (
    <div className="report-section gap-run-history">
      <h3>Saved gap analyses</h3>
      <p className="gap-list-intro">
        Each saved run keeps the gap list as it was at that moment. Open one to compare it with the
        current list above; saved runs are read-only.
      </p>

      {canRegenerate && isCompleted && (
        <p>
          <button
            className="secondary-button"
            type="button"
            onClick={regenerate}
            disabled={isRegenerating || runs === null}
          >
            {isRegenerating ? "Saving a new run…" : "Regenerate gap analysis"}
          </button>
        </p>
      )}
      {status && <p role="status">{status}</p>}
      {actionError && <p role="alert">{actionError}</p>}

      {loadError ? (
        <>
          <p role="alert">{loadError}</p>
          <button
            className="secondary-button"
            type="button"
            onClick={() => setAttempt(attempt + 1)}
          >
            Retry saved gap analyses
          </button>
        </>
      ) : runs === null ? (
        <p>Loading saved gap analyses…</p>
      ) : runs.length === 0 ? (
        <p>No gap analysis has been saved yet. One is saved when the assessment is completed.</p>
      ) : (
        <div className="report-table-wrap">
          <table className="report-table" aria-label="Saved gap analyses">
            <thead>
              <tr>
                <th scope="col">Saved</th>
                <th scope="col">How</th>
                <th scope="col">By</th>
                <th scope="col">Gaps</th>
                <th scope="col">
                  <span className="visually-hidden">Open</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => {
                const savedAt = formatSavedAt(run.created_at);
                const isOpen = run.id === openRunId;
                return (
                  <tr key={run.id}>
                    <td>{savedAt}</td>
                    <td>{TRIGGER_LABELS[run.trigger] || run.trigger}</td>
                    <td>{author(run)}</td>
                    <td>{run.gap_count}</td>
                    <td>
                      <button
                        className="secondary-button"
                        type="button"
                        aria-pressed={isOpen}
                        aria-label={`${isOpen ? "Close" : "Open"} the run saved ${savedAt}`}
                        onClick={() => setOpenRunId(isOpen ? null : run.id)}
                      >
                        {isOpen ? "Close" : "Open"}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {openRun && (
        <GapList
          gapList={openRun.gap_list}
          heading={`Saved run from ${formatSavedAt(openRun.created_at)}`}
        >
          <p className="gap-list-provisional">
            Read-only snapshot. It shows the gaps as they were saved and does not change with later
            reviews.
          </p>
        </GapList>
      )}
    </div>
  );
}
