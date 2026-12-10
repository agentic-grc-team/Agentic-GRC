const PHASE_CLASS = {
  quick_win: "roadmap-phase--quick",
  strategic: "roadmap-phase--strategic",
  needs_decision: "roadmap-phase--decision",
};

// AGRC-274: the gap list's actions as a plan for the client: quick wins first, then strategic
// actions, then gaps a consultant still has to decide on. The CSV export has the same rows in the
// same order; both come from the backend roadmap.
export default function RemediationRoadmap({ roadmap, onDownloadCsv, isDownloading = false }) {
  if (!roadmap || roadmap.actions.length === 0) return null;

  return (
    <div className="report-section gap-list remediation-roadmap">
      <h3>Remediation roadmap</h3>
      <p className="gap-list-intro">
        {`${roadmap.quick_wins} quick win(s), ${roadmap.strategic} strategic action(s), ${roadmap.needs_decision} needing a consultant decision.`}
      </p>
      {roadmap.provisional && (
        <p className="gap-list-provisional">
          {`Quick wins are Critical or High priority gaps with a short-term recommendation. Phases and effort are provisional estimates from the remediation templates (${roadmap.rules_id}); owner and due date are not set yet.`}
        </p>
      )}

      {onDownloadCsv && (
        <p>
          <button
            type="button"
            className="secondary-button"
            onClick={onDownloadCsv}
            disabled={isDownloading}
          >
            Download roadmap (CSV)
          </button>
        </p>
      )}

      <div className="report-table-wrap">
        <table className="report-table" aria-label="Remediation roadmap">
          <thead>
            <tr>
              <th scope="col">#</th>
              <th scope="col">Phase</th>
              <th scope="col">Control</th>
              <th scope="col">Priority</th>
              <th scope="col">Effort</th>
              <th scope="col">Action</th>
              <th scope="col">Owner</th>
              <th scope="col">Due</th>
            </tr>
          </thead>
          <tbody>
            {roadmap.actions.map((action) => (
              <tr key={action.control_code}>
                <td>{action.order}</td>
                <td>
                  <span className={`roadmap-phase ${PHASE_CLASS[action.phase] || ""}`}>
                    {action.phase_label}
                  </span>
                </td>
                <td>
                  <strong>{action.control_code}</strong>
                  <span className="gap-list-title">{action.control_title}</span>
                </td>
                <td>{action.priority || "Not classified"}</td>
                <td>
                  {action.effort
                    ? `${action.effort}${action.time_horizon ? ` (${action.time_horizon.toLowerCase()})` : ""}`
                    : "—"}
                </td>
                <td>{action.action}</td>
                <td>{action.owner || "Not set"}</td>
                <td>{action.due_date || "Not set"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
