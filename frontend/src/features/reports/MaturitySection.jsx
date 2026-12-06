// Current and target maturity per subcategory (AGRC-193): same content as the PDF and JSON.
const STATE_LABELS = {
  not_applicable: "Not applicable",
  insufficient_information: "Not enough information",
  pending_review: "Pending review",
};

function level(value, label) {
  return value === null || value === undefined ? "—" : `${value} ${label}`;
}

function basis(control) {
  const parts = [control.current_basis === "consultant" ? "Consultant" : "Rule (provisional)"];
  if (control.target_basis === "provisional_default") {
    parts.push("default target");
  }
  if (control.requires_review) {
    parts.push("needs review");
  }
  return parts.join("; ");
}

export default function MaturitySection({ maturity }) {
  if (!maturity || maturity.controls.length === 0) {
    return (
      <div className="report-section">
        <h3>Maturity (provisional)</h3>
        <p>No subcategories in scope.</p>
      </div>
    );
  }

  return (
    <div className="report-section">
      <h3>Maturity (provisional)</h3>
      <p>{maturity.disclaimer}</p>
      <p>
        {`Assessed ${maturity.assessed}; not applicable ${maturity.not_applicable}; ` +
          `not enough information ${maturity.insufficient_information}; ` +
          `pending review ${maturity.pending_review}.`}
        {maturity.average_current !== null &&
          maturity.average_current !== undefined &&
          ` Average current ${maturity.average_current.toFixed(2)}, average target ` +
            `${maturity.average_target.toFixed(2)}, ${maturity.below_target} below target.`}
      </p>
      <div className="report-table-wrap">
        <table className="report-table" aria-label="Maturity by subcategory">
          <thead>
            <tr>
              <th scope="col">Control</th>
              <th scope="col">Current</th>
              <th scope="col">Target</th>
              <th scope="col">Gap</th>
              <th scope="col">Basis</th>
            </tr>
          </thead>
          <tbody>
            {maturity.controls.map((control) =>
              control.state === "assessed" ? (
                <tr key={control.code}>
                  <td>{control.code}</td>
                  <td>{level(control.current, control.current_label)}</td>
                  <td>{level(control.target, control.target_label)}</td>
                  <td>{control.gap}</td>
                  <td title={control.reasons.join(" ")}>{basis(control)}</td>
                </tr>
              ) : (
                <tr key={control.code}>
                  <td>{control.code}</td>
                  <td>—</td>
                  <td>—</td>
                  <td>—</td>
                  <td>{STATE_LABELS[control.state]}</td>
                </tr>
              ),
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
