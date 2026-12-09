import { apiRequest } from "../../api/client.js";

export function listPendingReviews(accessToken) {
  return apiRequest("/expert-reviews/pending", {
    accessToken: accessToken,
  });
}

export function submitReviewDecision(
  resultId,
  outcome,
  comment,
  accessToken,
  modifiedResult = null,
  acceptedLevels = null,
) {
  const payload = {
    outcome: outcome,
    comment: comment,
  };

  if (modifiedResult !== null) {
    payload.modified_result = modifiedResult;
  }

  // AGRC-270: maturity levels the consultant sets while accepting the agent's result.
  if (acceptedLevels !== null) {
    Object.assign(payload, acceptedLevels);
  }

  return apiRequest(`/expert-reviews/${resultId}/decision`, {
    method: "POST",
    accessToken: accessToken,
    body: JSON.stringify(payload),
  });
}

export function getReviewEvidence(resultId, accessToken) {
  return apiRequest(`/expert-reviews/${resultId}/evidence`, {
    accessToken: accessToken,
  });
}

// AGRC-269: verify a file linked to the result's control, or withdraw the verification.
export function verifyLinkedEvidence(resultId, evidenceFileId, note, accessToken) {
  return apiRequest(
    `/expert-reviews/${encodeURIComponent(resultId)}/evidence/${encodeURIComponent(evidenceFileId)}/verification`,
    {
      method: "PUT",
      accessToken: accessToken,
      body: JSON.stringify({ note: note.trim() === "" ? null : note.trim() }),
    },
  );
}

export function withdrawEvidenceVerification(resultId, evidenceFileId, accessToken) {
  return apiRequest(
    `/expert-reviews/${encodeURIComponent(resultId)}/evidence/${encodeURIComponent(evidenceFileId)}/verification`,
    {
      method: "DELETE",
      accessToken: accessToken,
    },
  );
}

export function getReviewTrace(resultId, accessToken) {
  return apiRequest(`/expert-reviews/${encodeURIComponent(resultId)}/trace`, {
    accessToken: accessToken,
  });
}
