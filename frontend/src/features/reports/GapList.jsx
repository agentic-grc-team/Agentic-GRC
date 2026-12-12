import { useState } from "react";

import "./GapList.css";

const BASIS_LABELS = {
  accepted_agent_result: "accepted agent result",
  consultant_version: "consultant version",
};

// HU-16: each finding shows the evidence behind its result, or says plainly that there is none.
// Like the report, a linked file shows its verification label and whether it was added after the review:
// such a file did not support the reviewed result, so the backend does not count it as evidence.
function GapEvidence({ gap }) {
  const linked = gap.linked_evidence || [];
  const cited = gap.evidence || [];
  if (linked.length === 0 && cited.length === 0) {
    return <span className="gap-evidence-none">No evidence</span>;
  }
  return (
    <>
      {gap.evidence_absent && (
        <span className="gap-evidence-none">No evidence at the time of the review</span>
      )}
      <ul className="gap-evidence">
        {linked.map((file) => (
          <li key={file.id}>
            <span className="gap-evidence-name">{file.file_name}</span>
            <span className="gap-evidence-meta">
              {`${file.file_type} · ${file.verification_label}`}
              {file.added_after_review && " · Added after the review"}
            </span>
          </li>
        ))}
        {cited.map((reference) => (
          <li key={`${reference.source_type}:${reference.reference}`}>{reference.reference}</li>
        ))}
      </ul>
    </>
  );
}

// HU-18: what to do about the gap and why. A gap without a classification or without a template for its
// control gets no recommendation, rather than an invented one, and is flagged for human review.
function GapRemediation({ gap, suffix = "" }) {
  const remediation = gap.remediation;
  if (!remediation) {
    return (
      <p className="gap-remediation-none">
        {gap.remediation_needs_review && (
          <strong className="gap-remediation-review">Needs human review</strong>
        )}
        {gap.classified
          ? "No remediation recommendation for this control yet."
          : "No remediation recommendation without a classification."}
      </p>
    );
  }
  return (
    <details className="gap-remediation">
      <summary>
        {`Recommendation: ${remediation.task}`}
        <span className="gap-remediation-meta">{`${remediation.time_horizon} · ${remediation.dependency}`}</span>
      </summary>
      <dl>
        <dt>Issue</dt>
        <dd>{remediation.issue}</dd>
        <dt>Target state</dt>
        <dd>{remediation.requirement}</dd>
        <dt>What to do</dt>
        <dd>{remediation.task_description}</dd>
      </dl>
      <ol aria-label={`Steps for ${gap.control_code}${suffix}`}>
        {remediation.how_to.map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
      <p className="gap-remediation-evidence">{`Evidence that closes the gap: ${remediation.evidence_to_close.join("; ")}`}</p>
      <p className="gap-remediation-why">{`Why: ${remediation.justification}`}</p>
    </details>
  );
}

// HU-17: the gaps of an assessment, ordered by criticality, so the security officer knows where to start.
// The list comes with the report preview and is built from the same report view, so the two always agree.
// AGRC-272: a saved run reuses this list with its own heading, so its labels stay unique on the page.
function riskCategories(risks) {
  if (risks.length === 0) return "No risk from Aligo's list fits this gap";
  return risks
    .map((risk) => `${risk.name} (${risk.severity ?? "severity pending Aligo"})`)
    .join("; ");
}

// AGRC-281 (Aligo's UAT change): each recommendation linked to the risks it mitigates, the
// cross-cutting ones marked, grouped by risk level. Built by the backend from the gap list.
function RecommendationsByRisk({ plan, gapsByCode, suffix }) {
  return (
    <>
      <p className="gap-list-intro">
        Grouped by the most severe risk of each gap. Each recommendation names the specific risk it
        mitigates, then the risk categories from Aligo&apos;s list that set its level. A
        cross-cutting recommendation is also relevant to other gaps of this assessment: its
        knowledge-base question maps to them too (provisional mappings).
      </p>
      {plan.levels.map((group) => (
        <section
          key={group.level}
          className={`gap-risk-level gap-risk-level--${group.level.toLowerCase()}`}
          aria-label={`${group.label}${suffix}`}
        >
          <h5>{`${group.label} (${group.recommendations.length})`}</h5>
          <ol aria-label={`${group.label} recommendations${suffix}`}>
            {group.recommendations.map((item) => (
              <li key={item.control_code}>
                <strong>{item.control_code}</strong>
                <p className="gap-mitigates">{`Mitigates: ${item.specific_risk}`}</p>
                <p className="gap-risk-categories">{`Risk category: ${riskCategories(item.mitigates)}`}</p>
                {item.also_relevant_to.length > 0 && (
                  <p className="gap-cross-cutting">
                    {`Cross-cutting: also relevant to ${item.also_relevant_to.join(", ")}`}
                  </p>
                )}
                <GapRemediation gap={gapsByCode[item.control_code]} suffix={suffix} />
              </li>
            ))}
          </ol>
        </section>
      ))}
      {plan.without_recommendation.length > 0 && (
        <p className="gap-list-pending">
          {`Without a recommendation (a consultant decides what to do): ${plan.without_recommendation.join(", ")}.`}
        </p>
      )}
    </>
  );
}

const PRIORITIES = ["Critical", "High", "Medium", "Low"];

function PriorityReviewNote({ review }) {
  if (!review) return null;
  if (review.action === "changed") {
    return (
      <span className="gap-priority-review">
        {/* The consultant's reason is in the "Why" column, which leads with it (AGRC-276). */}
        {`Changed by a consultant from ${review.rule_priority}`}
      </span>
    );
  }
  return <span className="gap-priority-review">Confirmed by a consultant</span>;
}

// AGRC-276: change the priority with a written reason, or keep the rule's priority to confirm it.
// Only the priority: the risks and their severities always come from the rule.
function PriorityReviewForm({ gap, onSubmit, onCancel }) {
  const rulePriority = gap.priority_review?.rule_priority ?? gap.priority;
  const [priority, setPriority] = useState(gap.priority);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const isChange = priority !== rulePriority;

  async function handleSubmit(event) {
    event.preventDefault();
    if (isChange && !reason.trim()) {
      setError("Write why the priority changes.");
      return;
    }
    setIsSaving(true);
    setError("");
    try {
      await onSubmit(gap, { priority, reason: reason.trim() || undefined });
    } catch (caught) {
      setError(caught?.message || "The priority could not be saved.");
      setIsSaving(false);
    }
  }

  return (
    <form
      className="gap-priority-form"
      aria-label={`Review the priority of ${gap.control_code}`}
      onSubmit={handleSubmit}
    >
      <label>
        Priority
        <select
          value={priority}
          onChange={(event) => setPriority(event.target.value)}
          disabled={isSaving}
        >
          {PRIORITIES.map((value) => (
            <option key={value} value={value}>
              {value === rulePriority ? `${value} (rule)` : value}
            </option>
          ))}
        </select>
      </label>
      <label>
        {isChange ? "Reason (required)" : "Reason (optional)"}
        <textarea
          value={reason}
          maxLength={1000}
          rows={2}
          onChange={(event) => setReason(event.target.value)}
          disabled={isSaving}
        />
      </label>
      <p className="gap-priority-form-hint">
        {isChange
          ? `Changes the rule's priority (${rulePriority}) for this assessment. Severity stays as the rule sets it.`
          : `Confirms the rule's priority (${rulePriority}) for this assessment.`}
      </p>
      {error && (
        <p role="alert" className="report-download-error">
          {error}
        </p>
      )}
      <div className="gap-priority-form-actions">
        <button className="primary-button" type="submit" disabled={isSaving}>
          {isSaving ? "Saving…" : isChange ? "Change priority" : "Confirm priority"}
        </button>
        <button className="secondary-button" type="button" onClick={onCancel} disabled={isSaving}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export default function GapList({
  gapList,
  heading = "Gaps by criticality",
  children = null,
  remediationByRisk = null,
  onReviewPriority = null,
}) {
  const [reviewing, setReviewing] = useState(null);
  if (!gapList) return null;
  const suffix = heading === "Gaps by criticality" ? "" : ` (${heading})`;

  return (
    <div className="report-section gap-list">
      <h3>{heading}</h3>
      {children}

      <p className="gap-list-intro">
        Controls whose reviewed result is partially or not implemented, most critical first: by
        priority, then by the most severe risk, then not implemented before partially implemented.
      </p>
      {gapList.rules_provisional && (
        <p className="gap-list-provisional">
          {`Priorities and risks follow Aligo's classification guide and are provisional until Aligo confirms them (rules ${gapList.rules_version}).`}
        </p>
      )}
      {gapList.gaps.some((gap) => gap.priority_review) && (
        <p className="gap-list-provisional">
          A consultant reviewed the priorities marked &quot;Changed&quot; or &quot;Confirmed&quot;
          for this assessment; the others are still provisional.
        </p>
      )}
      {gapList.remediation_rules_provisional && gapList.gaps.length > 0 && (
        <p className="gap-list-provisional">
          {`Remediation recommendations are provisional templates until Aligo confirms them (${gapList.remediation_rules_version}), and every recommendation is preliminary until a consultant reviews it.`}
        </p>
      )}
      {gapList.pending_controls > 0 && (
        <p className="gap-list-pending">
          {`${gapList.pending_controls} control(s) without a final reviewed result yet are not included.`}
        </p>
      )}

      {gapList.gaps.length === 0 ? (
        <p>No gaps among the reviewed results.</p>
      ) : (
        <div className="report-table-wrap">
          <table className="report-table" aria-label={heading}>
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Control</th>
                <th scope="col">Status</th>
                <th scope="col">Priority</th>
                <th scope="col">Risks</th>
                <th scope="col">Evidence</th>
                <th scope="col">Why</th>
              </tr>
            </thead>
            <tbody>
              {gapList.gaps.map((gap, index) => (
                <tr key={gap.control_code}>
                  <td>{index + 1}</td>
                  <td>
                    <strong>{gap.control_code}</strong>
                    <span className="gap-list-title">{gap.control_title}</span>
                  </td>
                  <td>
                    <span className={`report-status report-status--${gap.control_status}`}>
                      {gap.status_label}
                    </span>
                    <span className="gap-list-basis">
                      {`Based on version ${gap.result_version} · ${BASIS_LABELS[gap.basis] || gap.basis}`}
                    </span>
                  </td>
                  <td>
                    {gap.classified ? (
                      <span className={`gap-priority gap-priority--${gap.priority.toLowerCase()}`}>
                        {gap.priority}
                      </span>
                    ) : (
                      <span className="gap-priority gap-priority--none">Not classified</span>
                    )}
                    <PriorityReviewNote review={gap.priority_review} />
                    {onReviewPriority &&
                      gap.classified &&
                      (reviewing === gap.control_code ? (
                        <PriorityReviewForm
                          gap={gap}
                          onSubmit={async (...args) => {
                            await onReviewPriority(...args);
                            setReviewing(null);
                          }}
                          onCancel={() => setReviewing(null)}
                        />
                      ) : (
                        <button
                          className="link-button gap-priority-review-button"
                          type="button"
                          onClick={() => setReviewing(gap.control_code)}
                          aria-label={`Review the priority of ${gap.control_code}`}
                        >
                          Review priority
                        </button>
                      ))}
                  </td>
                  <td>
                    {gap.risks.length === 0 ? (
                      gap.classified ? (
                        "No risk from Aligo's list fits yet"
                      ) : (
                        "—"
                      )
                    ) : (
                      <ul className="gap-risks">
                        {gap.risks.map((risk) => (
                          <li key={risk.name}>
                            <span
                              className={`gap-risk gap-risk--${["Extreme", "High", "Medium", "Low"].includes(risk.severity) ? risk.severity.toLowerCase() : "pending"}`}
                            >
                              {`${risk.name} (${risk.severity ?? "severity pending Aligo"})`}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </td>
                  <td>
                    <GapEvidence gap={gap} />
                  </td>
                  <td>
                    {gap.classified ? gap.reason : "No classification rule for this control yet."}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {gapList.gaps.length > 0 && (
        <div className="gap-remediation-plan">
          <h4>Remediation recommendations</h4>
          {remediationByRisk ? (
            <RecommendationsByRisk
              plan={remediationByRisk}
              gapsByCode={Object.fromEntries(gapList.gaps.map((gap) => [gap.control_code, gap]))}
              suffix={suffix}
            />
          ) : (
            <ol aria-label={`Remediation recommendations${suffix}`}>
              {gapList.gaps.map((gap) => (
                <li key={gap.control_code}>
                  <strong>{gap.control_code}</strong>
                  <GapRemediation gap={gap} suffix={suffix} />
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}
