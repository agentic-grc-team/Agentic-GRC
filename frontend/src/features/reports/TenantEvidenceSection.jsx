// Microsoft 365 configuration evidence of the report (AGRC-163): same content as the PDF and JSON.
export default function TenantEvidenceSection({ tenantEvidence }) {
  if (!tenantEvidence) {
    return (
      <div className="report-section">
        <h3>Microsoft 365 configuration evidence</h3>
        <p>No Microsoft 365 configuration has been collected.</p>
      </div>
    );
  }

  const collectedAt = tenantEvidence.collected_at
    ? `${new Date(tenantEvidence.collected_at).toISOString().slice(0, 16).replace("T", " ")} UTC`
    : "";
  const tenantName = tenantEvidence.tenant_name ? `${tenantEvidence.tenant_name}, ` : "";

  return (
    <div className="report-section">
      <h3>Microsoft 365 configuration evidence</h3>
      <p>
        {`Snapshot of ${tenantName}collected ${collectedAt} from ${tenantEvidence.source_label}. `}
        These results are evidence for the listed subcategories; they do not set the control status.
      </p>
      <div className="report-table-wrap">
        <table className="report-table" aria-label="Microsoft 365 configuration evidence">
          <thead>
            <tr>
              <th scope="col">Control</th>
              <th scope="col">Check</th>
              <th scope="col">Result</th>
              <th scope="col">Finding</th>
            </tr>
          </thead>
          <tbody>
            {tenantEvidence.checks.map((check) => (
              <tr key={check.check_id}>
                <td>{check.control_code}</td>
                <td>{check.title}</td>
                <td>
                  <span className={`report-tenant-outcome report-tenant-outcome--${check.outcome}`}>
                    {check.outcome_label}
                  </span>
                </td>
                <td>
                  {check.summary}
                  {check.settings?.length > 0 && (
                    <ul
                      className="report-tenant-settings"
                      aria-label={`Settings behind ${check.control_code}`}
                    >
                      {check.settings.map((setting) => (
                        <li key={setting.reference}>
                          <code>{setting.reference}</code>
                          {setting.excerpt && ` — ${setting.excerpt}`}
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
