import { apiRequest } from "../../api/client.js";

function interviewPath(organizationId, assessmentId) {
  return `/organizations/${encodeURIComponent(organizationId)}/assessments/${encodeURIComponent(assessmentId)}/interview`;
}

function answerProposalsPath(organizationId, assessmentId) {
  return `/organizations/${encodeURIComponent(organizationId)}/assessments/${encodeURIComponent(assessmentId)}/answer-proposals`;
}

export function openInterview(organizationId, assessmentId, accessToken) {
  return apiRequest(interviewPath(organizationId, assessmentId), {
    method: "POST",
    accessToken,
    body: JSON.stringify({ session_type: "kickoff" }),
  });
}

export function getKickoffStatus(organizationId, assessmentId, accessToken) {
  return apiRequest(`${interviewPath(organizationId, assessmentId)}/status`, { accessToken });
}

export function getInterview(organizationId, assessmentId, sessionId, accessToken) {
  const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  return apiRequest(`${interviewPath(organizationId, assessmentId)}${query}`, { accessToken });
}

export function submitInterviewTurn(organizationId, assessmentId, payload, accessToken) {
  return apiRequest(`${interviewPath(organizationId, assessmentId)}/turns`, {
    method: "POST",
    accessToken,
    body: JSON.stringify(payload),
  });
}

export function generateAnswerProposals(organizationId, assessmentId, accessToken) {
  return apiRequest(`${answerProposalsPath(organizationId, assessmentId)}:generate`, {
    method: "POST",
    accessToken,
  });
}

export function listAnswerProposals(organizationId, assessmentId, accessToken) {
  return apiRequest(answerProposalsPath(organizationId, assessmentId), { accessToken });
}

export function decideAnswerProposal(
  organizationId,
  assessmentId,
  proposalId,
  decision,
  accessToken,
) {
  return apiRequest(
    `${answerProposalsPath(organizationId, assessmentId)}/${encodeURIComponent(proposalId)}/decision`,
    {
      method: "POST",
      accessToken,
      body: JSON.stringify(decision),
    },
  );
}
