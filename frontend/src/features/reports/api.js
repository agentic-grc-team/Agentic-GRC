import { ApiError, apiRequest, apiUrl, withAccessTokenRetry } from "../../api/client.js";

export const DEMO_ASSESSMENT_ID = "00000000-0000-4000-8000-000000000014";

function reportPath(organizationId, assessmentId) {
  return `/organizations/${encodeURIComponent(organizationId)}/assessments/${encodeURIComponent(assessmentId)}/report`;
}

export function getReportPreview(organizationId, assessmentId, accessToken) {
  return apiRequest(reportPath(organizationId, assessmentId), { accessToken });
}

// AGRC-275: the signature of the PDF in `language`; English is the default and adds no query.
export function getReportSignatureState(
  organizationId,
  assessmentId,
  accessToken,
  language = "en",
) {
  return apiRequest(
    `${reportPath(organizationId, assessmentId)}/signature${languageQuery(language)}`,
    { accessToken },
  );
}

// AGRC-279: the approving consultant's name in certificate mode; AGRC-275: the PDF language,
// English by default (no query).
export function finalizeReport(
  organizationId,
  assessmentId,
  accessToken,
  approvalName,
  language = "en",
) {
  return apiRequest(
    `${reportPath(organizationId, assessmentId)}/finalize${languageQuery(language)}`,
    {
      method: "POST",
      ...(approvalName === undefined
        ? {}
        : { body: JSON.stringify({ approval_name: approvalName }) }),
      accessToken,
    },
  );
}

export function revokeReportSignature(organizationId, assessmentId, reportId, reason, accessToken) {
  return apiRequest(
    `${reportPath(organizationId, assessmentId)}/signature/${encodeURIComponent(reportId)}/revoke`,
    {
      method: "POST",
      body: JSON.stringify({ reason }),
      accessToken,
    },
  );
}

// AGRC-271: compliance and average maturity of this assessment and the earlier completed ones.
export function getPostureTrend(organizationId, assessmentId, accessToken) {
  return apiRequest(
    `${reportPath(organizationId, assessmentId).replace(/report$/, "posture-trend")}`,
    {
      accessToken,
    },
  );
}

// HU-16 / AGRC-272: saved gap-analysis runs, newest first, and a new run for a completed assessment.
function gapsPath(organizationId, assessmentId) {
  return `/organizations/${encodeURIComponent(organizationId)}/assessments/${encodeURIComponent(assessmentId)}/gaps`;
}

export function getGapAnalysisRuns(organizationId, assessmentId, accessToken) {
  return apiRequest(`${gapsPath(organizationId, assessmentId)}/runs`, { accessToken });
}

export function regenerateGapAnalysis(organizationId, assessmentId, accessToken) {
  return apiRequest(`${gapsPath(organizationId, assessmentId)}/regenerate`, {
    method: "POST",
    accessToken,
  });
}

// AGRC-276: a consultant changes a gap's priority (a reason is required) or confirms the rule's.
export function reviewGapPriority(
  organizationId,
  assessmentId,
  controlCode,
  { priority, reason },
  accessToken,
) {
  return apiRequest(
    `${gapsPath(organizationId, assessmentId)}/${encodeURIComponent(controlCode)}/priority`,
    {
      method: "PUT",
      body: JSON.stringify(reason ? { priority, reason } : { priority }),
      accessToken,
    },
  );
}

export function getReportVerification(reportId) {
  return apiRequest(`/reports/verify/${encodeURIComponent(reportId)}`);
}

export async function verifyReportFile(reportId, file) {
  const body = new FormData();
  body.append("file", file);
  return apiRequest(`/reports/verify/${encodeURIComponent(reportId)}`, {
    method: "POST",
    body,
  });
}

// The decisions behind the latest result of one control: the report's "Why?" view (AGRC-268).
// Administrators and consultants only, like every reasoning trace (HU-03).
export function getControlTrace(organizationId, assessmentId, controlCode, accessToken) {
  return apiRequest(
    `/organizations/${encodeURIComponent(organizationId)}/assessments/${encodeURIComponent(assessmentId)}/controls/${encodeURIComponent(controlCode)}/trace`,
    { accessToken },
  );
}

export function getComparisonCandidates(organizationId, assessmentId, accessToken) {
  return apiRequest(
    `/organizations/${encodeURIComponent(organizationId)}/assessments/${encodeURIComponent(assessmentId)}/comparison/candidates`,
    { accessToken },
  );
}

export function getAssessmentComparison(organizationId, assessmentId, previousId, accessToken) {
  return apiRequest(
    `/organizations/${encodeURIComponent(organizationId)}/assessments/${encodeURIComponent(assessmentId)}/comparison?previous=${encodeURIComponent(previousId)}`,
    { accessToken },
  );
}

function downloadReportFile(
  organizationId,
  assessmentId,
  accessToken,
  { extension, accept, name = "report", fallbackName = name, query = "" },
) {
  // Goes through the same 401 retry as apiRequest, so a download after the tab was in the
  // background does not fail on a token that expired meanwhile.
  return withAccessTokenRetry(accessToken, (token) =>
    fetchReportFile(organizationId, assessmentId, token, {
      extension,
      accept,
      name,
      fallbackName,
      query,
    }),
  );
}

async function fetchReportFile(
  organizationId,
  assessmentId,
  accessToken,
  { extension, accept, name, fallbackName, query = "" },
) {
  const headers = new Headers();
  headers.set("Accept", accept);
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  // report.pdf, report.json, or roadmap.csv (AGRC-274) next to it.
  const url = apiUrl(
    `${reportPath(organizationId, assessmentId).replace(/report$/, name)}.${extension}${query}`,
  );

  let response;
  try {
    response = await fetch(url, { method: "GET", headers, credentials: "omit" });
  } catch {
    throw new Error("Could not reach the API. Check that the backend is running.");
  }

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, body);
  }

  const blob = await response.blob();
  const disposition = response.headers?.get?.("Content-Disposition");
  const match =
    typeof disposition === "string" ? disposition.match(/filename="?([^";]+)"?/i) : null;
  const filename = match ? match[1] : `agentic-grc-${fallbackName}-${assessmentId}.${extension}`;

  return { blob, filename };
}

// AGRC-275: the PDF in English (default) or Spanish. Only the fixed text changes.
function languageQuery(language) {
  return language && language !== "en" ? `?language=${encodeURIComponent(language)}` : "";
}

export function downloadReportPdf(organizationId, assessmentId, accessToken, language = "en") {
  return downloadReportFile(organizationId, assessmentId, accessToken, {
    extension: "pdf",
    accept: "application/pdf",
    query: languageQuery(language),
  });
}

export function downloadRoadmapCsv(organizationId, assessmentId, accessToken) {
  return downloadReportFile(organizationId, assessmentId, accessToken, {
    extension: "csv",
    accept: "text/csv",
    name: "roadmap",
  });
}

export function downloadReportJson(organizationId, assessmentId, accessToken) {
  return downloadReportFile(organizationId, assessmentId, accessToken, {
    extension: "json",
    accept: "application/json",
  });
}

export function downloadSignedJsonBundle(organizationId, assessmentId, reportId, accessToken) {
  return downloadReportFile(organizationId, assessmentId, accessToken, {
    extension: "zip",
    accept: "application/zip",
    name: `report/signature/${encodeURIComponent(reportId)}/json`,
    fallbackName: `signed-json-${reportId}`,
  });
}

export function downloadCynomiJson(organizationId, assessmentId, accessToken) {
  return downloadReportFile(organizationId, assessmentId, accessToken, {
    extension: "json",
    accept: "application/json",
    name: "export/cynomi",
  });
}
