import { ApiError, apiRequest, apiUrl, withAccessTokenRetry } from "../../api/client.js";

export function listPendingReviews(accessToken) {
  return apiRequest("/expert-reviews/pending", {
    accessToken: accessToken,
  });
}

export function listReviewedResults(accessToken) {
  return apiRequest("/expert-reviews/reviewed", { accessToken });
}

export async function openReviewDocument(resultId, documentId, filename, accessToken) {
  const path = `/expert-reviews/${encodeURIComponent(resultId)}/evidence/${encodeURIComponent(documentId)}/file`;
  const blob = await withAccessTokenRetry(accessToken, async (token) => {
    const response = await fetch(apiUrl(path), {
      headers: { Authorization: `Bearer ${token}` },
      credentials: "omit",
    });
    if (!response.ok) {
      throw new ApiError(response.status, await response.json().catch(() => ({})));
    }
    return response.blob();
  });
  const url = URL.createObjectURL(blob);
  const opened = window.open(url, "_blank");
  if (opened) {
    opened.opener = null;
  } else {
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
  }
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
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
