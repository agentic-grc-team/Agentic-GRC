import { apiRequest } from "../../api/client.js";

export function listOrganizations(accessToken, { activeMembershipsOnly = false } = {}) {
  const path = activeMembershipsOnly ? "/organizations?active_memberships_only=true" : "/organizations";
  return apiRequest(path, { accessToken });
}

export function getOrganization(organizationId, accessToken) {
  return apiRequest(`/organizations/${encodeURIComponent(organizationId)}`, { accessToken });
}

export function uploadEvidence(organizationId, file, accessToken, signal, assessmentId = "", interviewContext,) {
  const body = new FormData();
  body.append("organization_id", organizationId);
  if (assessmentId) {
    body.append("assessment_id", assessmentId);
  }
  if (interviewContext) {
    body.append("interview_session_id", interviewContext.sessionId);
    body.append("evidence_request_turn_id", interviewContext.requestTurnId);
  }
  body.append("file", file);
  return apiRequest("/evidence/", { method: "POST", accessToken, body, signal });
}

export function listIndustrySectors(accessToken) {
  return apiRequest("/reference-data/industry-sectors", { accessToken });
}

export function listOrganizationSizes(accessToken) {
  return apiRequest("/reference-data/organization-sizes", { accessToken });
}

export function createOrganization(payload, accessToken) {
  return apiRequest("/organizations", {
    method: "POST",
    accessToken,
    body: JSON.stringify(payload),
  });
}

export function createInvitation(organizationId, email, role, accessToken) {
  return apiRequest(`/organizations/${encodeURIComponent(organizationId)}/invitations`, {
    method: "POST",
    accessToken,
    body: JSON.stringify({ email, role }),
  });
}

export function listMyInvitations(accessToken) {
  return apiRequest("/organizations/me/invitations", { accessToken });
}

export function acceptInvitation(invitationId, accessToken) {
  return apiRequest(`/organizations/invitations/${encodeURIComponent(invitationId)}/accept`, {
    method: "POST",
    accessToken,
  });
}

export function listMembers(organizationId, accessToken) {
  return apiRequest(`/organizations/${encodeURIComponent(organizationId)}/members`, { accessToken });
}

export function addMember(organizationId, email, role, accessToken) {
  return apiRequest(`/organizations/${encodeURIComponent(organizationId)}/members`, {
    method: "POST",
    accessToken,
    body: JSON.stringify({ email, role }),
  });
}

export function updateMember(organizationId, membershipId, changes, accessToken) {
  return apiRequest(
    `/organizations/${encodeURIComponent(organizationId)}/members/${encodeURIComponent(membershipId)}`,
    { method: "PATCH", accessToken, body: JSON.stringify(changes) },
  );
}

export function removeMember(organizationId, membershipId, accessToken) {
  return apiRequest(
    `/organizations/${encodeURIComponent(organizationId)}/members/${encodeURIComponent(membershipId)}`,
    { method: "DELETE", accessToken },
  );
}
