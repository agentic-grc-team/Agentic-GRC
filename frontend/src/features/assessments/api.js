import { apiRequest } from "../../api/client.js";

function assessmentsPath(organizationId) {
  return `/organizations/${encodeURIComponent(organizationId)}/assessments`;
}

export function listAssessments(organizationId, accessToken) {
  return apiRequest(assessmentsPath(organizationId), { accessToken });
}

// Without a knowledge-base version the server uses its default one.
export function createAssessment(organizationId, title, kbVersion, accessToken) {
  return apiRequest(assessmentsPath(organizationId), {
    method: "POST",
    accessToken,
    body: JSON.stringify(kbVersion ? { title, kb_version: kbVersion } : { title }),
  });
}

// The knowledge-base versions (question sets) a new assessment can be started with (AGRC-172).
export function listKnowledgeBases(accessToken) {
  return apiRequest("/reference-data/knowledge-bases", { accessToken });
}

export function getAssessmentScope(organizationId, assessmentId, accessToken) {
  return apiRequest(
    `${assessmentsPath(organizationId)}/${encodeURIComponent(assessmentId)}/scope`,
    { accessToken },
  );
}

export function getPassageMatches(organizationId, assessmentId, accessToken) {
  return apiRequest(
    `${assessmentsPath(organizationId)}/${encodeURIComponent(assessmentId)}/passage-matches`,
    { accessToken },
  );
}
export function listAssessmentControls(organizationId, assessmentId, accessToken) {
  return apiRequest(
    `${assessmentsPath(organizationId)}/${encodeURIComponent(assessmentId)}/controls`,
    { accessToken },
  );
}

function evidenceQuery(organizationId, assessmentId) {
  return `organization_id=${encodeURIComponent(organizationId)}&assessment_id=${encodeURIComponent(assessmentId)}`;
}

export function listAssessmentEvidence(organizationId, assessmentId, accessToken) {
  return apiRequest(`/evidence/?${evidenceQuery(organizationId, assessmentId)}`, { accessToken });
}

export function listEvidenceLinks(organizationId, assessmentId, accessToken) {
  return apiRequest(`/evidence/links?${evidenceQuery(organizationId, assessmentId)}`, {
    accessToken,
  });
}

export function linkEvidence(organizationId, evidenceId, assessmentControlId, accessToken) {
  return apiRequest(`/evidence/${encodeURIComponent(evidenceId)}/controls`, {
    method: "POST",
    accessToken,
    body: JSON.stringify({
      organization_id: organizationId,
      assessment_control_id: assessmentControlId,
    }),
  });
}

export function unlinkEvidence(organizationId, evidenceId, assessmentControlId, accessToken) {
  return apiRequest(
    `/evidence/${encodeURIComponent(evidenceId)}/controls/${encodeURIComponent(assessmentControlId)}` +
      `?organization_id=${encodeURIComponent(organizationId)}`,
    { method: "DELETE", accessToken },
  );
}

function tenantPath(organizationId, assessmentId, resource) {
  return `${assessmentsPath(organizationId)}/${encodeURIComponent(assessmentId)}/${resource}`;
}

export function listTenantSnapshots(organizationId, assessmentId, accessToken) {
  return apiRequest(tenantPath(organizationId, assessmentId, "tenant-snapshots"), { accessToken });
}

export function collectTenantSnapshot(organizationId, assessmentId, accessToken) {
  return apiRequest(tenantPath(organizationId, assessmentId, "tenant-snapshots"), {
    method: "POST",
    accessToken,
  });
}

export function getLatestTenantChecks(organizationId, assessmentId, accessToken) {
  return apiRequest(tenantPath(organizationId, assessmentId, "tenant-checks"), { accessToken });
}
