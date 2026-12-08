import { useEffect, useRef, useState } from "react";

import { collectTenantSnapshot, getLatestTenantChecks, listTenantSnapshots } from "./api.js";

export const TENANT_CHECK_TITLES = {
  mfa_required: "MFA is required for all users",
  global_admin_count: "Number of Global Administrators",
  inactive_accounts: "Accounts inactive for 90+ days",
  mfa_registration: "Accounts without an MFA method",
};

export const TENANT_OUTCOME_LABELS = {
  pass: "Pass",
  fail: "Fail",
  not_available: "Not available",
};

const SOURCE_LABELS = {
  microsoft_graph: "Microsoft Graph",
  sample: "Sample data (not a real tenant)",
};

export function formatCollectedAt(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return `${date.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

function describeError(error) {
  if (error?.status === 401) {
    return "Your session has expired. Sign in again to continue.";
  }
  if (error?.status === 404) {
    return "This assessment was not found, or you do not have access to it.";
  }
  if (error?.status === 403) {
    return "Only administrators and consultants can read Microsoft 365 configuration.";
  }
  if (error?.status === 409 || error?.status === 502) {
    // The API explains what to fix: collection turned off, tenant not linked, or a Graph failure.
    return error.message;
  }
  return error?.message || "Something went wrong. Please try again.";
}

// Read the Microsoft 365 tenant for this assessment and show the identity checks (AGRC-163).
export default function AssessmentTenantEvidence({
  organizationId,
  assessmentId,
  accessToken,
  sessionId = "",
}) {
  const [snapshot, setSnapshot] = useState(null);
  const [checks, setChecks] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isCollecting, setIsCollecting] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [collectError, setCollectError] = useState("");
  const [reload, setReload] = useState(0);
  const accessTokenRef = useRef(accessToken);
  const scopeRef = useRef("");
  const scopeKey = `${organizationId}:${assessmentId}:${sessionId}`;

  useEffect(() => {
    accessTokenRef.current = accessToken;
  }, [accessToken]);

  useEffect(() => {
    scopeRef.current = scopeKey;
  }, [scopeKey]);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setLoadError("");

    Promise.all([
      listTenantSnapshots(organizationId, assessmentId, accessTokenRef.current),
      getLatestTenantChecks(organizationId, assessmentId, accessTokenRef.current),
    ])
      .then(([snapshots, latestChecks]) => {
        if (!active) return;
        setSnapshot(Array.isArray(snapshots) && snapshots.length > 0 ? snapshots[0] : null);
        setChecks(Array.isArray(latestChecks) ? latestChecks : []);
      })
      .catch((error) => {
        if (!active) return;
        setSnapshot(null);
        setChecks([]);
        setLoadError(describeError(error));
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [organizationId, assessmentId, sessionId, reload]);

  async function collect() {
    if (isCollecting) return;
    const scope = scopeRef.current;
    setIsCollecting(true);
    setCollectError("");
    try {
      const created = await collectTenantSnapshot(
        organizationId,
        assessmentId,
        accessTokenRef.current,
      );
      if (scopeRef.current !== scope) return;
      setSnapshot(created);
      setChecks(Array.isArray(created?.checks) ? created.checks : []);
    } catch (error) {
      if (scopeRef.current !== scope) return;
      setCollectError(describeError(error));
    } finally {
      setIsCollecting(false);
    }
  }

  const sortedChecks = [...checks].sort((a, b) => a.control_code.localeCompare(b.control_code));

  return (
    <section className="assessment-tenant" aria-labelledby="assessment-tenant-heading">
      <p className="eyebrow">MICROSOFT 365</p>
      <h2 id="assessment-tenant-heading">Microsoft 365 configuration</h2>
      <p className="assessment-note">
        Read the identity settings of the organization's Microsoft 365 tenant (read-only). Each
        collection is saved with its date. The checks are evidence for their subcategories; they do
        not set the control status.
      </p>

      <button
        className="secondary-button"
        type="button"
        onClick={collect}
        disabled={isCollecting || isLoading}
      >
        {isCollecting ? "Collecting…" : "Collect Microsoft 365 configuration"}
      </button>

      {isLoading && <p role="status">Loading Microsoft 365 configuration…</p>}
      {loadError && (
        <div>
          <p role="alert">{loadError}</p>
          <button
            className="secondary-button"
            type="button"
            onClick={() => setReload((count) => count + 1)}
          >
            Retry loading Microsoft 365 configuration
          </button>
        </div>
      )}
      {collectError && <p role="alert">{collectError}</p>}

      {!isLoading && !loadError && !snapshot && (
        <p className="assessment-note">No configuration has been collected for this assessment.</p>
      )}

      {!isLoading && !loadError && snapshot && (
        <>
          <p className="assessment-tenant-meta">
            {`Collected ${formatCollectedAt(snapshot.collected_at)} from ${
              SOURCE_LABELS[snapshot.source] || snapshot.source
            }`}
          </p>
          <ul className="assessment-tenant-checks" aria-label="Microsoft 365 identity checks">
            {sortedChecks.map((check) => (
              <li key={check.id || check.check_id}>
                <div className="assessment-evidence-heading">
                  <span className="assessment-control-code">{check.control_code}</span>
                  <span>{TENANT_CHECK_TITLES[check.check_id] || check.check_id}</span>
                  <span
                    className={`assessment-tenant-outcome assessment-tenant-outcome--${check.outcome}`}
                  >
                    {TENANT_OUTCOME_LABELS[check.outcome] || check.outcome}
                  </span>
                </div>
                <p>{check.summary}</p>
                {check.sources?.length > 0 && (
                  <ul
                    className="assessment-tenant-settings"
                    aria-label={`Settings behind ${check.control_code}`}
                  >
                    {check.sources.map((source) => (
                      <li key={source.ref}>
                        <code>{source.ref}</code>
                        {source.excerpt && <span>{` — ${source.excerpt}`}</span>}
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
