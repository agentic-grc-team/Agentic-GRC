import { useEffect, useRef, useState } from "react";

import ReadRecovery from "../../components/ReadRecovery.jsx";

import { listAssessments } from "../assessments/api.js";
import { listOrganizations } from "../organizations/api.js";
import { readAssessment, saveAssessment } from "../workspaceSelection.js";
import {
  DEMO_ASSESSMENT_ID,
  downloadReportJson,
  downloadSignedJsonBundle,
  downloadCynomiJson,
  downloadReportPdf,
  downloadRoadmapCsv,
  finalizeReport,
  getControlTrace,
  getReportPreview,
  getReportSignatureState,
  reviewGapPriority,
  revokeReportSignature,
} from "./api.js";
import GapList from "./GapList.jsx";
import RemediationRoadmap from "./RemediationRoadmap.jsx";
import GapRunHistory from "./GapRunHistory.jsx";
import ComplianceSummary from "./ComplianceSummary.jsx";
import AssessmentComparison from "./AssessmentComparison.jsx";
import MaturitySection from "./MaturitySection.jsx";
import PostureDashboard from "./PostureDashboard.jsx";
import TenantEvidenceSection from "./TenantEvidenceSection.jsx";
import ReviewTrace from "../expertReviews/ReviewTrace.jsx";
import "./ReportWorkspace.css";

// The backend decides who may regenerate gaps; the button is only shown to these roles.
const EXPERT_ROLES = ["administrator", "consultant"];

const REPORT_LANGUAGES = { en: "English", es: "Español" };
// Names used in the signature messages, which are in English.
const REPORT_LANGUAGE_NAMES = { en: "English", es: "Spanish" };

function ReportMetricIcon({ kind }) {
  const paths = {
    scope: "M12 3 4 6v6c0 5 8 9 8 9s8-4 8-9V6l-8-3Z",
    final: "m7 12 3 3 7-7 M21 12a9 9 0 1 1-9-9",
    evidence: "M14 2H5v20h14V7l-5-5ZM14 2v6h5M8 12h5M8 16h3M17 14v4l2 1",
    pending: "M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0",
    excluded: "M8 12h8M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0",
    coverage: "M4 14h3v7H4zM10 9h3v12h-3zM16 3h3v18h-3z",
  };
  return (
    <span className={`report-metric-icon report-metric-icon--${kind}`} aria-hidden="true">
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d={paths[kind]} />
      </svg>
    </span>
  );
}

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
  // AGRC-268: the control whose "Why?" view is open, with the assessment it was opened in.
  const tracePanel = useRef(null);
  const [openTrace, setOpenTrace] = useState(null);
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
  const [signatureState, setSignatureState] = useState(null);
  const [signatureError, setSignatureError] = useState("");
  const [isFinalizing, setIsFinalizing] = useState(false);
  // AGRC-275: language of the downloaded and signed PDF. The preview stays in English.
  const [reportLanguage, setReportLanguage] = useState("en");

  const [isDownloading, setIsDownloading] = useState(false);
  const [downloadingFormat, setDownloadingFormat] = useState(null);
  const [downloadStatus, setDownloadStatus] = useState(null);
  const [downloadError, setDownloadError] = useState(null);

  const isMountedRef = useRef(true);
  const previewRequestRef = useRef(0);
  const orgsRequestRef = useRef(0);
  const assessmentsRequestRef = useRef(0);
  const downloadRequestRef = useRef(0);
  const signatureRequestRef = useRef(0);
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
          const saved = readAssessment(sessionId, "reports", selectedOrgId);
          setSelectedAssessmentId(list.find((item) => item.id === saved)?.id || list[0].id);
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
      assessmentsOrgIdRef.current === selectedOrgId &&
      assessments.some((item) => item.id === selectedAssessmentId)
    ) {
      saveAssessment(sessionId, "reports", selectedOrgId, selectedAssessmentId);
    }
  }, [sessionId, selectedOrgId, selectedAssessmentId, assessments]);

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

  useEffect(() => {
    if (!selectedOrgId || !selectedAssessmentId || assessmentsOrgIdRef.current !== selectedOrgId) {
      setSignatureState(null);
      setSignatureError("");
      return;
    }
    const requestId = ++signatureRequestRef.current;
    // AGRC-275: the card describes the PDF in the selected language, so it reloads when that changes.
    setSignatureState(null);
    getReportSignatureState(
      selectedOrgId,
      selectedAssessmentId,
      tokenRef.current,
      ...(reportLanguage !== "en" ? [reportLanguage] : []),
    )
      .then((data) => {
        if (!isMountedRef.current || requestId !== signatureRequestRef.current) return;
        setSignatureState(data);
        setSignatureError("");
      })
      .catch((error) => {
        if (!isMountedRef.current || requestId !== signatureRequestRef.current) return;
        setSignatureState(null);
        setSignatureError(describeReportError(error));
      });
  }, [selectedOrgId, selectedAssessmentId, sessionId, retryCounter, reportLanguage]);

  async function handleFinalize() {
    if (!selectedOrgId || !selectedAssessmentId || isFinalizing || isDownloading) return;
    const certificateMode = signatureState?.certificate_signing === true;
    let approvalName;
    if (certificateMode) {
      const entered = window.prompt("Enter your full name as the approving consultant:");
      if (entered === null) return;
      approvalName = entered.trim();
      if (!approvalName || [...approvalName].length > 200) {
        setSignatureError("Enter your full name (1–200 characters) to approve the report.");
        return;
      }
    }
    if (
      !window.confirm(
        certificateMode
          ? "Approve and sign this report on behalf of Aligo? The signed PDF and JSON will be immutable."
          : "Finalize and digitally sign this report? The signed version will be immutable.",
      )
    )
      return;
    setIsFinalizing(true);
    setSignatureError("");
    setDownloadStatus(null);
    setDownloadError(null);
    try {
      // AGRC-279: the approving name in certificate mode; AGRC-275: the PDF language, only when
      // it is not English.
      const languageArgs = reportLanguage !== "en" ? [reportLanguage] : [];
      const latest = certificateMode
        ? await finalizeReport(
            selectedOrgId,
            selectedAssessmentId,
            tokenRef.current,
            approvalName,
            ...languageArgs,
          )
        : languageArgs.length > 0
          ? await finalizeReport(
              selectedOrgId,
              selectedAssessmentId,
              tokenRef.current,
              undefined,
              ...languageArgs,
            )
          : await finalizeReport(selectedOrgId, selectedAssessmentId, tokenRef.current);
      if (!isMountedRef.current) return;
      setSignatureState((current) => ({
        ...current,
        signing_available: true,
        can_finalize: current?.can_finalize ?? true,
        language: latest.language ?? reportLanguage,
        latest,
        active: latest,
        is_outdated: false,
        signed_languages: Array.from(
          new Set([...(current?.signed_languages ?? []), latest.language ?? reportLanguage]),
        ),
      }));
      setDownloadStatus(
        `Report version ${latest.version_no} was finalized and signed${
          latest.language === "es" ? " in Spanish" : ""
        }.`,
      );
    } catch (error) {
      if (isMountedRef.current) setSignatureError(describeReportError(error));
    } finally {
      if (isMountedRef.current) setIsFinalizing(false);
    }
  }

  // AGRC-276: save the consultant's priority, then reload the report so the gap list, the roadmap
  // and the signature state (a signed report may now be out of date) all show it.
  async function handleReviewPriority(gap, review) {
    const saved = await reviewGapPriority(
      selectedOrgId,
      selectedAssessmentId,
      gap.control_code,
      review,
      tokenRef.current,
    );
    if (!isMountedRef.current) return;
    setDownloadStatus(
      saved.priority_review?.action === "changed"
        ? `Priority of ${saved.control_code} changed to ${saved.priority}.`
        : `Priority of ${saved.control_code} confirmed.`,
    );
    // Reloaded in place, so the report does not flash a loading state.
    const previewRequest = ++previewRequestRef.current;
    const signatureRequest = ++signatureRequestRef.current;
    const [refreshed, signature] = await Promise.all([
      // The priority is saved; if the reload fails, the next reload shows it.
      getReportPreview(selectedOrgId, selectedAssessmentId, tokenRef.current).catch(() => null),
      // The signature of the PDF in the selected language, as in the load, finalize and revoke
      // paths (review of #160).
      getReportSignatureState(
        selectedOrgId,
        selectedAssessmentId,
        tokenRef.current,
        ...(reportLanguage !== "en" ? [reportLanguage] : []),
      ).catch(() => null),
    ]);
    if (!isMountedRef.current) return;
    if (refreshed && previewRequest === previewRequestRef.current) setPreview(refreshed);
    if (signature && signatureRequest === signatureRequestRef.current) setSignatureState(signature);
  }

  async function handleRevoke() {
    const active = signatureState?.active;
    if (!selectedOrgId || !selectedAssessmentId || !active || isFinalizing || isDownloading) return;
    const reason = window.prompt(
      `Why should the signature of report version ${active.version_no} be revoked? The signed PDF will remain preserved.`,
    );
    if (!reason?.trim()) return;
    setIsFinalizing(true);
    setSignatureError("");
    setDownloadStatus(null);
    setDownloadError(null);
    try {
      const revoked = await revokeReportSignature(
        selectedOrgId,
        selectedAssessmentId,
        active.report_id,
        reason.trim(),
        tokenRef.current,
      );
      if (!isMountedRef.current) return;
      const refreshed = await getReportSignatureState(
        selectedOrgId,
        selectedAssessmentId,
        tokenRef.current,
        ...(reportLanguage !== "en" ? [reportLanguage] : []),
      );
      if (!isMountedRef.current) return;
      setSignatureState(refreshed);
      setDownloadStatus(`Report version ${revoked.version_no} signature was revoked.`);
    } catch (error) {
      if (isMountedRef.current) setSignatureError(describeReportError(error));
    } finally {
      if (isMountedRef.current) setIsFinalizing(false);
    }
  }

  async function handleDownload(format) {
    if (!selectedOrgId || !selectedAssessmentId || isDownloading || isFinalizing) return;

    const orgId = selectedOrgId;
    const assessmentId = selectedAssessmentId;
    const token = tokenRef.current;
    const active = signatureState?.active;
    if (format === "signed-json" && !active?.certificate_sha256) return;
    const downloadId = ++downloadRequestRef.current;
    const download =
      format === "signed-json"
        ? (org, assessment, access) =>
            downloadSignedJsonBundle(org, assessment, active.report_id, access)
        : format === "cynomi"
          ? downloadCynomiJson
          : format === "json"
            ? downloadReportJson
            : format === "csv"
              ? downloadRoadmapCsv
              : downloadReportPdf;

    setSignatureError("");
    setIsDownloading(true);
    setDownloadingFormat(format);
    setDownloadStatus(null);
    setDownloadError(null);

    try {
      // AGRC-275: the PDF in the chosen language; English is the default and needs no argument.
      const languageArgs = format === "pdf" && reportLanguage !== "en" ? [reportLanguage] : [];
      const { blob, filename } = await download(orgId, assessmentId, token, ...languageArgs);

      if (!isMountedRef.current || downloadId !== downloadRequestRef.current) return;

      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 0);

      setDownloadStatus(
        format === "signed-json"
          ? "Signed JSON and detached signature downloaded."
          : format === "cynomi"
            ? "Cynomi JSON export downloaded."
            : format === "json"
              ? "JSON export downloaded."
              : format === "csv"
                ? "Roadmap CSV downloaded."
                : "Report downloaded.",
      );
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

  // Reasoning traces are for administrators and consultants only (HU-03); the API enforces it too.
  const selectedRole = organizations.find((org) => org.id === selectedOrgId)?.role;
  const canViewTraces =
    (selectedRole === "administrator" || selectedRole === "consultant") &&
    selectedAssessmentId !== DEMO_ASSESSMENT_ID;
  // A trace opened in another organization, assessment or session is never shown here.
  const traceCode =
    openTrace?.orgId === selectedOrgId &&
    openTrace?.assessmentId === selectedAssessmentId &&
    openTrace?.sessionId === sessionId
      ? openTrace.code
      : null;
  const traceKey = `${sessionId}:${selectedOrgId}:${selectedAssessmentId}:${traceCode}`;
  useEffect(() => {
    if (!canViewTraces || !traceCode || !tracePanel.current) return;
    tracePanel.current.focus({ preventScroll: true });
    tracePanel.current.scrollIntoView?.({
      behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
      block: "start",
    });
  }, [canViewTraces, traceCode]);

  const toggleTrace = (code) =>
    setOpenTrace(
      traceCode === code
        ? null
        : { code, orgId: selectedOrgId, assessmentId: selectedAssessmentId, sessionId },
    );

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
        <ReadRecovery
          className="report-error-message"
          message={describeReportError(orgsError)}
          onRetry={() => setOrgsRetryCounter((c) => c + 1)}
        />
      )}

      {!isLoadingAssessments && assessmentsError && (
        <ReadRecovery
          className="report-error-message"
          message={describeReportError(assessmentsError)}
          onRetry={() => setAssessmentsRetryCounter((c) => c + 1)}
        />
      )}

      {(isLoadingOrgs || isLoadingAssessments || isLoadingPreview) && (
        <p role="status">Loading report preview…</p>
      )}

      {!isLoadingPreview && previewError && (
        <ReadRecovery
          className="report-error-message"
          message={describeReportError(previewError)}
          onRetry={handleRetry}
        />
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
            <div className="report-download-actions" role="group" aria-label="Export report">
              <h3 className="report-export-title">Export report</h3>
              <label className="report-language">
                PDF language
                <select
                  value={reportLanguage}
                  onChange={(event) => setReportLanguage(event.target.value)}
                  disabled={isDownloading || isFinalizing}
                >
                  {Object.entries(REPORT_LANGUAGES).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <button
                className="primary-button"
                type="button"
                disabled={isDownloading || isFinalizing}
                onClick={() => handleDownload("pdf")}
              >
                {downloadingFormat === "pdf" ? "Preparing PDF…" : "Download PDF"}
              </button>
              <button
                className="secondary-button"
                type="button"
                disabled={isDownloading || isFinalizing}
                onClick={() => handleDownload("json")}
              >
                {downloadingFormat === "json" ? "Preparing JSON…" : "Download JSON"}
              </button>
              {signatureState?.active?.certificate_sha256 && (
                <button
                  className="secondary-button"
                  type="button"
                  disabled={isDownloading || isFinalizing}
                  onClick={() => handleDownload("signed-json")}
                >
                  {downloadingFormat === "signed-json"
                    ? "Preparing signed JSON…"
                    : "Download signed JSON + signature"}
                </button>
              )}
              {EXPERT_ROLES.includes(selectedRole) &&
                selectedAssessmentId !== DEMO_ASSESSMENT_ID && (
                  <button
                    className="secondary-button"
                    type="button"
                    disabled={
                      isDownloading || isFinalizing || preview.assessment.status !== "completed"
                    }
                    onClick={() => handleDownload("cynomi")}
                  >
                    {downloadingFormat === "cynomi"
                      ? "Preparing Cynomi JSON…"
                      : "Download Cynomi JSON"}
                  </button>
                )}
              <p className="report-export-help">
                Language applies to the PDF only. JSON exports keep their original content.
              </p>
            </div>
          </div>

          {signatureState?.is_outdated && (
            <p role="alert" className="report-notice">
              The signed report is out of date. The preview contains changes that are not included
              {signatureState.active?.certificate_sha256
                ? "in the signed PDF or JSON."
                : "in the signed PDF."}
              {signatureState.can_finalize
                ? " Finalize a new version to include the latest assessment results."
                : signatureState.certificate_signing
                  ? " A consultant must finalize a new version."
                  : " An administrator or consultant must finalize a new version."}
            </p>
          )}

          {signatureState &&
            !signatureState.active &&
            (signatureState.signed_languages ?? []).some(
              (language) => language !== reportLanguage,
            ) && (
              <p className="report-notice report-unsigned-language">
                {`There is no signed ${REPORT_LANGUAGE_NAMES[reportLanguage]} PDF. Download PDF gives an unsigned ${REPORT_LANGUAGE_NAMES[reportLanguage]} draft. Signed PDF available in: ${(
                  signatureState.signed_languages ?? []
                )
                  .map((language) => REPORT_LANGUAGE_NAMES[language] ?? language)
                  .join(", ")}.`}
              </p>
            )}

          {signatureState?.latest?.status === "revoked" && (
            <p className="report-notice">
              {signatureState.active
                ? `PDF download uses active signed version ${signatureState.active.version_no}.`
                : "No active signature remains. PDF download uses the current unsigned report."}
            </p>
          )}

          {signatureState?.latest ? (
            <section
              className={`report-signature-card${signatureState.latest.status === "revoked" ? " is-revoked" : ""}`}
              aria-label="Digital signature"
            >
              <div>
                <p className="eyebrow">
                  {signatureState.latest.status === "revoked"
                    ? "SIGNATURE REVOKED"
                    : "DIGITALLY SIGNED"}
                  {` · ${(REPORT_LANGUAGE_NAMES[signatureState.latest.language] ?? "English").toUpperCase()} PDF`}
                </p>
                <h3>Report version {signatureState.latest.version_no}</h3>
                <p>
                  Finalized by {signatureState.latest.finalized_by} on{" "}
                  {new Date(signatureState.latest.signed_at).toLocaleString()}.
                </p>
                <p className="report-signature-fingerprint">
                  SHA-256: {signatureState.latest.fingerprint}
                </p>
                {signatureState.latest.certificate_sha256 && (
                  <p>Aligo certificate signature (PAdES PDF and detached CMS JSON).</p>
                )}
                {signatureState.active?.certificate_sha256 && (
                  <p>
                    The signed JSON and its detached signature are available together for active
                    version {signatureState.active.version_no}.
                  </p>
                )}
                <p>
                  <a
                    href={signatureState.latest.verification_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="report-verification-link"
                  >
                    Verify signature (v{signatureState.latest.version_no}) &#8599;
                  </a>
                </p>
                {signatureState.active &&
                  signatureState.active.report_id !== signatureState.latest.report_id && (
                    <p>
                      <a
                        href={signatureState.active.verification_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="report-verification-link"
                      >
                        Verify active signature (v{signatureState.active.version_no}) &#8599;
                      </a>
                    </p>
                  )}
                {signatureState.latest.status === "revoked" && (
                  <p className="report-signature-revoked">
                    Revoked: {signatureState.latest.revocation_reason}
                  </p>
                )}
              </div>
              {signatureState.can_finalize && (
                <div className="report-signature-actions">
                  {signatureState.active && (
                    <button
                      className="report-revoke-button"
                      type="button"
                      onClick={handleRevoke}
                      disabled={isFinalizing || isDownloading}
                    >
                      Revoke signature (v{signatureState.active.version_no})
                    </button>
                  )}
                  <button
                    className="secondary-button"
                    type="button"
                    onClick={handleFinalize}
                    disabled={isFinalizing || isDownloading}
                  >
                    {isFinalizing ? "Signing…" : "Sign new version"}
                  </button>
                </div>
              )}
            </section>
          ) : signatureState?.can_finalize ? (
            <section className="report-signature-card is-ready" aria-label="Digital signature">
              <div>
                <p className="eyebrow">READY TO FINALIZE</p>
                <h3>
                  {(signatureState.signed_languages ?? []).length > 0
                    ? `Sign the ${REPORT_LANGUAGE_NAMES[reportLanguage]} PDF`
                    : "Create the first signed report version"}
                </h3>
                <p>
                  {signatureState.certificate_signing
                    ? "Your approval name and time will be included in the signed PDF and JSON. Both artifacts will be stored unchanged."
                    : "The exact PDF will be stored and any later modification will invalidate its signature."}
                </p>
              </div>
              <button
                className="primary-button"
                type="button"
                onClick={handleFinalize}
                disabled={isFinalizing || isDownloading}
              >
                {isFinalizing ? "Finalizing…" : "Finalize and sign report"}
              </button>
            </section>
          ) : null}

          {signatureState &&
            !signatureState.signing_available &&
            preview.assessment.status === "completed" && (
              <p className="report-notice">Report signing is not configured on this server.</p>
            )}

          {signatureError && (
            <p role="alert" className="report-download-error">
              {signatureError}
            </p>
          )}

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
              <dt>
                <ReportMetricIcon kind="scope" />
                Controls in scope
              </dt>
              <dd>{preview.summary?.controls_in_scope ?? 0}</dd>
            </div>
            <div>
              <dt>
                <ReportMetricIcon kind="final" />
                Final results
              </dt>
              <dd>{preview.results?.length ?? 0}</dd>
            </div>
            <div>
              <dt>
                <ReportMetricIcon kind="evidence" />
                Final results with evidence pending
              </dt>
              <dd>{preview.summary?.final_with_evidence_pending ?? 0}</dd>
            </div>
            <div>
              <dt>
                <ReportMetricIcon kind="pending" />
                Pending review
              </dt>
              <dd>{preview.summary?.pending ?? 0}</dd>
            </div>
            <div>
              <dt>
                <ReportMetricIcon kind="excluded" />
                Exclusions
              </dt>
              <dd>{preview.exclusions?.length ?? 0}</dd>
            </div>
            <div>
              <dt>
                <ReportMetricIcon kind="coverage" />
                Review coverage
              </dt>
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

          <GapList
            gapList={preview.gap_list}
            remediationByRisk={preview.remediation_by_risk ?? null}
            onReviewPriority={
              EXPERT_ROLES.includes(selectedRole) && selectedAssessmentId !== DEMO_ASSESSMENT_ID
                ? handleReviewPriority
                : null
            }
          />

          <RemediationRoadmap
            roadmap={preview.roadmap}
            onDownloadCsv={() => handleDownload("csv")}
            isDownloading={isDownloading}
          />
          {selectedAssessmentId !== DEMO_ASSESSMENT_ID && (
            <GapRunHistory
              key={`gap-runs:${sessionId}:${selectedOrgId}:${selectedAssessmentId}`}
              organizationId={selectedOrgId}
              assessmentId={selectedAssessmentId}
              accessToken={accessToken}
              canRegenerate={EXPERT_ROLES.includes(
                organizations.find((organization) => organization.id === selectedOrgId)?.role,
              )}
              isCompleted={preview.assessment?.status === "completed"}
            />
          )}

          <div className="report-section">
            <h3>Reviewed results</h3>
            {preview.summary?.final_with_evidence_pending > 0 && (
              <p className="report-evidence-note">
                Results marked “Evidence pending” were accepted by an Aligo consultant on the basis
                of the participant's statement; the supporting evidence has not been validated yet.
              </p>
            )}
            {preview.summary?.partially_assessed > 0 && (
              <p className="report-evidence-note">
                Results marked “Partially assessed” rest on a question that covers only part of the
                subcategory. Open the mark to see what was left out.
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
                            {result.partial_assessment && (
                              <details className="report-partial">
                                <summary className="report-evidence-badge">
                                  {result.partial_assessment.label}
                                </summary>
                                <p>
                                  {`Based on ${result.partial_assessment.questions.join(", ")}: ${result.partial_assessment.covered}`}
                                </p>
                                <p>Left out:</p>
                                <ul>
                                  {result.partial_assessment.left_out.map((item) => (
                                    <li key={item}>{item}</li>
                                  ))}
                                </ul>
                              </details>
                            )}
                          </td>
                          <td>
                            <span>{reviewerText}</span>
                            {canViewTraces && (
                              <button
                                type="button"
                                className="secondary-button report-why-button"
                                aria-label={`Why ${result.code} has this result`}
                                aria-pressed={traceCode === result.code}
                                onClick={() => toggleTrace(result.code)}
                              >
                                Why?
                              </button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            {canViewTraces && traceCode && (
              <div
                className="report-trace-panel"
                ref={tracePanel}
                tabIndex={-1}
                role="region"
                aria-label={`Explanation for ${traceCode}`}
              >
                <ReviewTrace
                  key={traceKey}
                  traceKey={traceKey}
                  loadTrace={(token) =>
                    getControlTrace(selectedOrgId, selectedAssessmentId, traceCode, token)
                  }
                  accessToken={accessToken}
                  sessionId={sessionId}
                  heading={`Why ${traceCode} has this result`}
                  defaultOpen
                />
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

          <PostureDashboard
            summary={preview.summary}
            key={`posture:${sessionId}:${selectedOrgId}:${selectedAssessmentId}`}
            maturity={preview.maturity}
            organizationId={selectedOrgId}
            assessmentId={selectedAssessmentId}
            accessToken={accessToken}
          />

          <MaturitySection maturity={preview.maturity} />
        </>
      )}
    </section>
  );
}
