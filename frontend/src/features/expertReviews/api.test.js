import { expect, it, vi } from "vitest";

import { getReviewEvidence, getReviewTrace, openReviewDocument } from "./api.js";

it("opens a review file once without downloading it and disconnects its opener", async () => {
  const blob = new Blob(["test"]);
  const opened = { opener: window };
  const open = vi.spyOn(window, "open").mockReturnValue(opened);
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:review-file");
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  fetch.mockResolvedValueOnce({ ok: true, blob: async () => blob });

  await openReviewDocument("result/1", "document/2", "policy.pdf", "token-a");

  expect(fetch).toHaveBeenCalledWith(
    "/api/v1/expert-reviews/result%2F1/evidence/document%2F2/file",
    expect.objectContaining({ headers: { Authorization: "Bearer token-a" } }),
  );
  expect(open).toHaveBeenCalledWith("blob:review-file", "_blank");
  expect(opened.opener).toBeNull();
  expect(click).not.toHaveBeenCalled();
});

it("downloads a review file only when the new tab is blocked", async () => {
  vi.spyOn(window, "open").mockReturnValue(null);
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:review-file");
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  fetch.mockResolvedValueOnce({ ok: true, blob: async () => new Blob(["test"]) });

  await openReviewDocument("result-1", "file-2", "policy.pdf", "token-a");

  expect(click).toHaveBeenCalledOnce();
});

it("loads review evidence with the current bearer token", async () => {
  const evidence = {
    result_id: "result-1",
    sources: [],
    linked_documents: [],
    evidence_pending: false,
    skipped_source_count: 0,
  };

  fetch.mockResolvedValueOnce({
    status: 200,
    ok: true,
    json: async () => evidence,
  });

  const result = await getReviewEvidence("result-1", "test-token");

  expect(result).toEqual(evidence);

  const [url, options] = fetch.mock.calls[0];

  expect(url).toBe("/api/v1/expert-reviews/result-1/evidence");

  expect(options.headers.get("Authorization")).toBe("Bearer test-token");

  expect(options.credentials).toBe("omit");
});

it("getReviewTrace requests the trace of one result with the bearer token", async () => {
  const trace = { result_id: "result 1", steps: [] };

  fetch.mockResolvedValueOnce({
    status: 200,
    ok: true,
    json: async () => trace,
  });

  const result = await getReviewTrace("result 1", "test-token");

  expect(result).toEqual(trace);

  const [url, options] = fetch.mock.calls[0];

  expect(url).toBe("/api/v1/expert-reviews/result%201/trace");
  expect(options.headers.get("Authorization")).toBe("Bearer test-token");
  expect(options.credentials).toBe("omit");
});
