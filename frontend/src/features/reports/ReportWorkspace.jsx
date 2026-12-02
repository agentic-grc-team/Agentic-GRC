import { useEffect, useRef, useState } from "react";

import { listAssessments } from "../assessments/api.js";
import { listOrganizations } from "../organizations/api.js";
import {
  DEMO_ASSESSMENT_ID,
  downloadReportJson,
  downloadReportPdf,
  getReportPreview,
} from "./api.js";
import GapList from "./GapList.jsx";
import ComplianceSummary from "./ComplianceSummary.jsx";
import AssessmentComparison from "./AssessmentComparison.jsx";
import MaturitySection from "./MaturitySection.jsx";
import TenantEvidenceSection from "./TenantEvidenceSection.jsx";
import "./ReportWorkspace.css";

const ASSESSMENT_STATUS_LABELS = {
  draft: "Draft",
  in_progress: "In progress",
  awaiting_review: "Awaiting review",
  completed: "Completed",
};

function describeReportError(error) {
  if (error?.status === 401) {
    return "Your session has expired. Sign in again to continue.";
  }
  if (error?.status === 404) {
    return "No report is available for this organization yet.";
  }
  return error?.message || "Something went wrong. Please try again.";
}

function formatAssessmentOptionText(assessment) {
  const statusLabel = ASSESSMENT_STATUS_LABELS[assessment.status] || assessment.status;
  let text = `${assessment.title} · ${statusLabel}`;
  if (assessment.started_at) {
    try {
      const dateStr = new Date(assessment.started_at).toISOString().slice(0, 10);
      text += ` · ${dateStr}`;
    } catch {
      // ignore invalid date
    }
  }
  return text;
}

export default function ReportWorkspace({
  accessToken,
  sessionId = "",
  initialOrganizationId = "",
  onOrganizationChange,
}) {
  const [organizations, setOrganizations] = useState([]);
  const [isLoadingOrgs, setIsLoadingOrgs] = useState(true);
  const [selectedOrgId, setSelectedOrgId] = useState(null);
  const [orgsError, setOrgsError] = useState(null);
  const [orgsRetryCounter, setOrgsRetryCounter] = useState(0);

  const [assessments, setAssessments] = useState([]);
  const [isLoadingAssessments, setIsLoadingAssessments] = useState(false);
  const [selectedAssessmentId, setSelectedAssessmentId] = useState(null);
  const [assessmentsError, setAssessmentsError] = useState(null);
  const [assessmentsRetryCounter, setAssessmentsRetryCounter] = useState(0);

  const [preview, setPreview] = useState(null);
  const [isLoadingPreview, setIsLoadingPreview] = useState(false);
  const [previewError, setPreviewError] = useState(null);
  const [retryCounter, setRetryCounter] = useState(0);

  const [isDownloading, setIsDownloading] = useState(false);
  const [downloadingFormat, setDownloadingFormat] = useState(null);
  const [downloadStatus, setDownloadStatus] = useState(null);
  const [downloadError, setDownloadError] = useState(null);

  const isMountedRef = useRef(true);
  const previewRequestRef = useRef(0);
  const orgsRequestRef = useRef(0);
  const assessmentsRequestRef = useRef(0);
  const downloadRequestRef = useRef(0);
  const tokenRef = useRef(accessToken);
  const prevTokenRef = useRef(accessToken);
  const prevSessionIdRef = useRef(sessionId);
  const prevSelectedOrgIdRef = useRef(selectedOrgId);
  const prevSelectedAssessmentIdRef = useRef(selectedAssessmentId);
  const lastLoadedSessionRef = useRef(sessionId);
  // Organization whose assessment list produced the current selection. On an organization change the
  // preview effect runs in the same render as the previous organization's assessment id, so it must
  // wait until the new organization's list has loaded.
  const assessmentsOrgIdRef = useRef(null);
  const initialOrganizationIdRef = useRef(initialOrganizationId);
  const onOrganizationChangeRef = useRef(onOrganizationChange);

  useEffect(() => {
    const downloadRequest = downloadRequestRef;
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      ++downloadRequest.current;
    };
  }, []);

  useEffect(() => {
    initialOrganizationIdRef.current = initialOrganizationId;
  }, [initialOrganizationId]);

  useEffect(() => {
    onOrganizationChangeRef.current = onOrganizationChange;
  }, [onOrganizationChange]);

  useEffect(() => {
    if (selectedOrgId) {
      onOrganizationChangeRef.current?.(selectedOrgId);
    }
  }, [selectedOrgId]);

  useEffect(() => {
    tokenRef.current = accessToken;
  }, [accessToken]);

  useEffect(() => {
    if (prevTokenRef.current !== accessToken) {
      prevTokenRef.current = accessToken;
      if (prevSessionIdRef.current === sessionId) {
        if (orgsError) {
          setOrgsRetryCounter((c) => c + 1);
        } else if (assessmentsError) {
          setAssessmentsRetryCounter((c) => c + 1);
        } else if (previewError) {
          setRetryCounter((c) => c + 1);
        }
      }
    }
  }, [accessToken, sessionId, orgsError, assessmentsError, previewError]);

  useEffect(() => {
    if (prevSelectedOrgIdRef.current !== selectedOrgId) {
      prevSelectedOrgIdRef.current = selectedOrgId;
      assessmentsOrgIdRef.current = null;
      setAssessments([]);
      setSelectedAssessmentId(null);
      setAssessmentsError(null);
      setPreview(null);
      setPreviewError(null);
      ++assessmentsRequestRef.current;
      ++previewRequestRef.current;
      ++downloadRequestRef.current;
      setIsDownloading(false);
      setDownloadingFormat(null);
      setDownloadStatus(null);
      setDownloadError(null);
    }
  }, [selectedOrgId]);

  useEffect(() => {
    if (prevSelectedAssessmentIdRef.current !== selectedAssessmentId) {
      prevSelectedAssessmentIdRef.current = selectedAssessmentId;
      setPreview(null);
      setPreviewError(null);
      ++previewRequestRef.current;
      ++downloadRequestRef.current;
      setIsDownloading(false);
      setDownloadingFormat(null);
      setDownloadStatus(null);
      setDownloadError(null);
    }
  }, [selectedAssessmentId]);

  useEffect(() => {
    if (prevSessionIdRef.current !== sessionId) {
      prevSessionIdRef.current = sessionId;
      assessmentsOrgIdRef.current = null;
      setOrganizations([]);
      setSelectedOrgId(null);
      setAssessments([]);
      setSelectedAssessmentId(null);
      setAssessmentsError(null);
      setPreview(null);
      setPreviewError(null);
      setDownloadStatus(null);
      setDownloadError(null);
      setIsDownloading(false);
      setDownloadingFormat(null);
      ++assessmentsRequestRef.current;
      ++previewRequestRef.current;
      ++downloadRequestRef.current;
    }

    const requestId = ++orgsRequestRef.current;
    setIsLoadingOrgs(true);
    setOrgsError(null);

    listOrganizations(tokenRef.current)
      .then((orgs) => {
        if (!isMountedRef.current || requestId !== orgsRequestRef.current) return;
        lastLoadedSessionRef.current = sessionId;
        const orgList = Array.isArray(orgs) ? orgs : [];
        setOrganizations(orgList);
        setIsLoadingOrgs(false);
        if (orgList.length > 0) {
          const matchedOrg = initialOrganizationIdRef.current
            ? orgList.find((org) => org.id === initialOrganizationIdRef.current)
            : null;
          setSelectedOrgId(matchedOrg ? matchedOrg.id : orgList[0].id);
        } else {
          setSelectedOrgId(null);
        }
      })
      .catch((err) => {
        if (!isMountedRef.current || requestId !== orgsRequestRef.current) return;
        lastLoadedSessionRef.current = sessionId;
        setOrganizations([]);
        setOrgsError(err);
        setIsLoadingOrgs(false);
        setSelectedOrgId(null);
      });
  }, [sessionId, orgsRetryCounter]);

  useEffect(() => {
    if (!selectedOrgId || lastLoadedSessionRef.current !== sessionId) {
      ++assessmentsRequestRef.current;
      assessmentsOrgIdRef.current = null;
      setAssessments([]);
      setSelectedAssessmentId(null);
      setIsLoadingAssessments(false);
      setAssessmentsError(null);
      return;
    }

    const requestId = ++assessmentsRequestRef.current;
    setIsLoadingAssessments(true);
    setAssessmentsError(null);

    listAssessments(selectedOrgId, tokenRef.current)
      .then((data) => {
        if (!isMountedRef.current || requestId !== assessmentsRequestRef.current) return;
        const list = Array.isArray(data) ? [...data] : [];
        if (import.meta.env.VITE_SHOW_DEMO_REPORT === "true") {
          list.push({
            id: DEMO_ASSESSMENT_ID,
            title: "Demo assessment (sample data)",
            status: "awaiting_review",
          });
        }
        assessmentsOrgIdRef.current = selectedOrgId;
        setAssessments(list);
        setIsLoadingAssessments(false);
        if (list.length > 0) {
          setSelectedAssessmentId(list[0].id);
        } else {
          setSelectedAssessmentId(null);
        }
      })
      .catch((err) => {
        if (!isMountedRef.current || requestId !== assessmentsRequestRef.current) return;
        assessmentsOrgIdRef.current = null;
        setAssessments([]);
        setSelectedAssessmentId(null);
        setAssessmentsError(err);
        setIsLoadingAssessments(false);
      });
  }, [selectedOrgId, sessionId, assessmentsRetryCounter]);

  useEffect(() => {
    if (
      !selectedOrgId ||
      !selectedAssessmentId ||
      lastLoadedSessionRef.current !== sessionId ||
      assessmentsOrgIdRef.current !== selectedOrgId
    ) {
      ++previewRequestRef.current;
      setPreview(null);
      setIsLoadingPreview(false);
      setPreviewError(null);
      return;
    }

    const requestId = ++previewRequestRef.current;
    setIsLoadingPreview(true);
    setPreviewError(null);
    setDownloadStatus(null);
    setDownloadError(null);

    getReportPreview(selectedOrgId, selectedAssessmentId, tokenRef.current)
      .then((data) => {
        if (!isMountedRef.current || requestId !== previewRequestRef.current) return;
        setPreview(data);
        setIsLoadingPreview(false);
      })
      .catch((err) => {
        if (!isMountedRef.current || requestId !== previewRequestRef.current) return;
        setPreview(null);
        setPreviewError(err);
        setIsLoadingPreview(false);
      });
  }, [selectedOrgId, selectedAssessmentId, sessionId, retryCounter]);

  async function handleDownload(format) {
    if (!selectedOrgId || !selectedAssessmentId || isDownloading) return;

    const orgId = selectedOrgId;
    const assessmentId = selectedAssessmentId;
    const token = tokenRef.current;
    const downloadId = ++downloadRequestRef.current;
    const download = format === "json" ? downloadReportJson : downloadReportPdf;

    setIsDownloading(true);
    setDownloadingFormat(format);
    setDownloadStatus(null);
    setDownloadError(null);

    try {
      const { blob, filename } = await download(orgId, assessmentId, token);

      if (!isMountedRef.current || downloadId !== downloadRequestRef.current) return;

      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 0);

      setDownloadStatus(format === "json" ? "JSON export downloaded." : "Report downloaded.");
    } catch (err) {
      if (!isMountedRef.current || downloadId !== downloadRequestRef.current) return;
      setDownloadError(describeReportError(err));
    } finally {
      // No return here: a return inside finally would swallow any error thrown above.
      if (isMountedRef.current && downloadId === downloadRequestRef.current) {
        setIsDownloading(false);
        setDownloadingFormat(null);
      }
    }
  }

  function handleRetry() {
    setRetryCounter((c) => c + 1);
  }

  const showEmptyState = !isLoadingOrgs && !orgsError && organizations.length === 0;

  return (
    <section className="report-workspace" aria-labelledby="report-heading">
      <p className="eyebrow">ASSESSMENT REPORT</p>
      <h1 id="report-heading">Assessment report</h1>
      <p className="report-intro">
        Preview the reviewed results of an assessment and download the PDF for the client. AI drafts
        that are not reviewed yet are listed separately and are never shown as final results.
      </p>

      {organizations.length >= 2 && (
        <label className="report-org-select">
          Organization
          <select value={selectedOrgId || ""} onChange={(e) => setSelectedOrgId(e.target.value)}>
            {organizations.map((org) => (
              <option key={org.id} value={org.id}>
                {org.name}
              </option>
            ))}
          </select>
        </label>
      )}

      {organizations.length === 1 && (
        <p className="report-org-text">Organization: {organizations[0].name}</p>
      )}

      {selectedOrgId &&
        !isLoadingOrgs &&
        !orgsError &&
        !isLoadingAssessments &&
        !assessmentsError && (
          <>
            {assessments.length >= 2 && (
              <label className="report-org-select">
                Assessment
                <select
                  value={selectedAssessmentId || ""}
                  onChange={(e) => setSelectedAssessmentId(e.target.value)}
                >
                  {assessments.map((a) => (
                    <option key={a.id} value={a.id}>
                      {formatAssessmentOptionText(a)}
                    </option>
                  ))}
                </select>
              </label>
            )}

            {assessments.length === 1 && (
              <p className="report-org-text">Assessment: {assessments[0].title}</p>
            )}

            {assessments.length === 0 && (
              <p className="report-empty">No assessments yet for this organization.</p>
            )}
          </>
        )}

      {showEmptyState && (
        <p className="report-empty">
          You are not a member of any organization yet. Ask your administrator for an invitation.
        </p>
      )}

      {!isLoadingOrgs && orgsError && (
        <div role="alert" className="report-error-message">
          <span>{describeReportError(orgsError)}</span>
          <button
            className="text-button"
            type="button"
            onClick={() => setOrgsRetryCounter((c) => c + 1)}
          >
            Try again
          </button>
        </div>
      )}

      {!isLoadingAssessments && assessmentsError && (
        <div role="alert" className="report-error-message">
          <span>{describeReportError(assessmentsError)}</span>
          <button
            className="text-button"
            type="button"
            onClick={() => setAssessmentsRetryCounter((c) => c + 1)}
          >
            Try again
          </button>
        </div>
      )}

      {(isLoadingOrgs || isLoadingAssessments || isLoadingPreview) && (
        <p role="status">Loading report preview…</p>
      )}

      {!isLoadingPreview && previewError && (
        <div role="alert" className="report-error-message">
          <span>{describeReportError(previewError)}</span>
          <button className="text-button" type="button" onClick={handleRetry}>
            Try again
          </button>
        </div>
      )}

      {!isLoadingPreview && !previewError && preview && (
        <>
          <div className="report-header">
            <div>
              <div className="report-title-wrap">
                <h2>{preview.assessment.title}</h2>
                {preview.is_demo_data && <span className="report-badge">Demo data</span>}
              </div>
              <p className="report-meta">
                {`${preview.assessment.framework} · Knowledge base ${preview.assessment.kb_version} · Status: ${
                  ASSESSMENT_STATUS_LABELS[preview.assessment.status] || preview.assessment.status
                }`}
              </p>
            </div>
            <div className="report-download-actions">
              <button
                className="primary-button"
                type="button"
                disabled={isDownloading}
                onClick={() => handleDownload("pdf")}
              >
                {downloadingFormat === "pdf" ? "Preparing PDF…" : "Download PDF"}
              </button>
              <button
                className="secondary-button"
                type="button"
                disabled={isDownloading}
                onClick={() => handleDownload("json")}
              >
                {downloadingFormat === "json" ? "Preparing JSON…" : "Download JSON"}
              </button>
            </div>
          </div>

          {downloadStatus && (
            <p role="status" className="report-status-message">
              {downloadStatus}
            </p>
          )}

          {downloadError && (
            <p role="alert" className="report-download-error">
              {downloadError}
            </p>
          )}

          {preview.summary?.pending > 0 && (
            <p className="report-notice">
              {preview.summary.pending} control(s) pending expert review. They are listed separately
              and are not presented as final results.
            </p>
          )}

          <dl className="report-summary">
            <div>
              <dt>Controls in scope</dt>
              <dd>{preview.summary?.controls_in_scope ?? 0}</dd>
            </div>
            <div>
              <dt>Final results</dt>
              <dd>{preview.results?.length ?? 0}</dd>
            </div>
            <div>
              <dt>Final results with evidence pending</dt>
              <dd>{preview.summary?.final_with_evidence_pending ?? 0}</dd>
            </div>
            <div>
              <dt>Pending review</dt>
              <dd>{preview.summary?.pending ?? 0}</dd>
            </div>
            <div>
              <dt>Exclusions</dt>
              <dd>{preview.exclusions?.length ?? 0}</dd>
            </div>
            <div>
              <dt>Coverage</dt>
              <dd>
                {typeof preview.summary?.coverage_pct === "number"
                  ? `${preview.summary.coverage_pct.toFixed(1)}%`
                  : "0.0%"}
              </dd>
            </div>
          </dl>

          <ComplianceSummary
            summary={preview.summary}
            assessmentTitle={preview.assessment?.title}
            exclusionCount={preview.exclusions?.length ?? 0}
          />

          <AssessmentComparison
            key={`${sessionId}:${selectedOrgId}:${selectedAssessmentId}`}
            organizationId={selectedOrgId}
            currentAssessmentId={selectedAssessmentId}
            current={preview}
            accessToken={accessToken}
          />

          <GapList gapList={preview.gap_list} />

          <div className="report-section">
            <h3>Reviewed results</h3>
            {preview.summary?.final_with_evidence_pending > 0 && (
              <p className="report-evidence-note">
                Results marked “Evidence pending” were accepted by an Aligo consultant on the basis
                of the participant's statement; the supporting evidence has not been validated yet.
              </p>
            )}
            {!preview.results || preview.results.length === 0 ? (
              <p>No reviewed results yet.</p>
            ) : (
              <div className="report-table-wrap">
                <table className="report-table" aria-label="Reviewed results">
                  <thead>
                    <tr>
                      <th scope="col">Control</th>
                      <th scope="col">Name</th>
                      <th scope="col">Status</th>
                      <th scope="col">Reviewed by</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.results.map((result) => {
                      const dateStr = result.reviewed_at
                        ? new Date(result.reviewed_at).toISOString().slice(0, 10)
                        : "";
                      const reviewerText = dateStr
                        ? `${result.reviewed_by} · ${dateStr}`
                        : result.reviewed_by;
                      return (
                        <tr key={result.code}>
                          <td>{result.code}</td>
                          <td>
                            {result.title}
                            {result.linked_evidence?.length > 0 && (
                              <ul
                                className="report-linked-evidence"
                                aria-label={`Evidence files for ${result.code}`}
                              >
                                {result.linked_evidence.map((file) => (
                                  <li key={file.id}>
                                    <span className="report-linked-evidence-name">
                                      {file.file_name}
                                    </span>
                                    <span className="report-linked-evidence-meta">
                                      {file.file_type} · {file.verification_label}
                                      {file.added_after_review && " · Added after the review"}
                                    </span>
                                  </li>
                                ))}
                              </ul>
                            )}
                          </td>
                          <td>
                            <span
                              className={`report-status report-status--${result.control_status}`}
                            >
                              {result.status_label}
                            </span>
                            {result.evidence_pending && (
                              <span className="report-evidence-badge">Evidence pending</span>
                            )}
                          </td>
                          <td>{reviewerText}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="report-section">
            <h3>Pending review</h3>
            {!preview.pending || preview.pending.length === 0 ? (
              <p>No items pending review.</p>
            ) : (
              <div className="report-table-wrap">
                <table className="report-table" aria-label="Pending review">
                  <thead>
                    <tr>
                      <th scope="col">Control</th>
                      <th scope="col">Name</th>
                      <th scope="col">Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.pending.map((item) => (
                      <tr key={item.code}>
                        <td>{item.code}</td>
                        <td>{item.title}</td>
                        <td>{item.reason_label}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="report-section">
            <h3>Exclusions (not applicable)</h3>
            {!preview.exclusions || preview.exclusions.length === 0 ? (
              <p>No exclusions.</p>
            ) : (
              <div className="report-table-wrap">
                <table className="report-table" aria-label="Exclusions">
                  <thead>
                    <tr>
                      <th scope="col">Control</th>
                      <th scope="col">Name</th>
                      <th scope="col">Justification</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.exclusions.map((item) => (
                      <tr key={item.code}>
                        <td>{item.code}</td>
                        <td>{item.title}</td>
                        <td>{item.justification}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <TenantEvidenceSection tenantEvidence={preview.tenant_evidence} />

          <MaturitySection maturity={preview.maturity} />
        </>
      )}
    </section>
  );
}
