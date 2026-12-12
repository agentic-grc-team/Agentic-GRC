import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, setAccessTokenRefresher } from "../../api/client.js";
import {
  DEMO_ASSESSMENT_ID,
  downloadReportJson,
  downloadCynomiJson,
  downloadReportPdf,
  downloadRoadmapCsv,
  getAssessmentComparison,
  getComparisonCandidates,
  finalizeReport,
  getReportPreview,
  getReportSignatureState,
  reviewGapPriority,
  getReportVerification,
  revokeReportSignature,
  verifyReportFile,
} from "./api.js";

describe("reports api", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("calls getReportPreview with encoded path and bearer token", async () => {
    fetch.mockResolvedValueOnce({
      status: 200,
      ok: true,
      json: async () => ({ is_demo_data: true }),
    });

    const result = await getReportPreview("org-1", DEMO_ASSESSMENT_ID, "test-token");
    expect(result).toEqual({ is_demo_data: true });
    expect(fetch).toHaveBeenCalledWith(
      `/api/v1/organizations/org-1/assessments/${DEMO_ASSESSMENT_ID}/report`,
      expect.objectContaining({
        credentials: "omit",
        headers: expect.any(Headers),
      }),
    );
    const [, options] = fetch.mock.calls[0];
    expect(options.headers.get("Authorization")).toBe("Bearer test-token");
    expect(options.headers.get("Accept")).toBe("application/json");
  });

  it("requests eligible candidates and the selected comparison with the assessment token", async () => {
    fetch.mockResolvedValueOnce({ status: 200, ok: true, json: async () => [] });
    fetch.mockResolvedValueOnce({ status: 200, ok: true, json: async () => ({ controls: [] }) });

    await getComparisonCandidates("org-1", "assessment/1", "test-token");
    await getAssessmentComparison("org-1", "assessment/1", "previous/id", "test-token");

    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/organizations/org-1/assessments/assessment%2F1/comparison/candidates",
    );
    expect(fetch.mock.calls[1][0]).toBe(
      "/api/v1/organizations/org-1/assessments/assessment%2F1/comparison?previous=previous%2Fid",
    );
    for (const [, options] of fetch.mock.calls) {
      expect(options.headers.get("Authorization")).toBe("Bearer test-token");
    }
  });

  it("calls downloadReportPdf with pdf url, headers, and returns blob with parsed filename", async () => {
    const mockBlob = new Blob(["%PDF-1.4 test"], { type: "application/pdf" });
    fetch.mockResolvedValueOnce({
      status: 200,
      ok: true,
      headers: new Headers({
        "Content-Disposition": 'attachment; filename="custom-report-name.pdf"',
      }),
      blob: async () => mockBlob,
    });

    const result = await downloadReportPdf("org-1", "assess-1", "token-xyz");
    expect(result.blob).toBe(mockBlob);
    expect(result.filename).toBe("custom-report-name.pdf");

    expect(fetch).toHaveBeenCalledWith(
      "/api/v1/organizations/org-1/assessments/assess-1/report.pdf",
      expect.objectContaining({
        method: "GET",
        credentials: "omit",
        headers: expect.any(Headers),
      }),
    );
    const [, options] = fetch.mock.calls[0];
    expect(options.headers.get("Authorization")).toBe("Bearer token-xyz");
    expect(options.headers.get("Accept")).toBe("application/pdf");
  });

  it("asks for the Spanish PDF with a language query", async () => {
    fetch.mockResolvedValueOnce({
      status: 200,
      ok: true,
      headers: new Headers({}),
      blob: async () => new Blob(["%PDF"], { type: "application/pdf" }),
    });

    await downloadReportPdf("org-1", "assess-1", "token-xyz", "es");

    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/organizations/org-1/assessments/assess-1/report.pdf?language=es",
    );
  });

  it("downloads the roadmap CSV next to the report with the CSV accept header", async () => {
    const mockBlob = new Blob(["order,phase"], { type: "text/csv" });
    fetch.mockResolvedValueOnce({
      status: 200,
      ok: true,
      headers: new Headers({}),
      blob: async () => mockBlob,
    });

    const result = await downloadRoadmapCsv("org-1", "assess-1", "token-xyz");

    expect(result.filename).toBe("agentic-grc-roadmap-assess-1.csv");
    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/organizations/org-1/assessments/assess-1/roadmap.csv",
    );
    expect(fetch.mock.calls[0][1].headers.get("Accept")).toBe("text/csv");
  });

  it("downloads the Cynomi JSON from its own endpoint with consultant credentials", async () => {
    const blob = new Blob(["{}"], { type: "application/json" });
    fetch.mockResolvedValueOnce({
      status: 200,
      ok: true,
      headers: new Headers({
        "Content-Disposition": 'attachment; filename="agentic-grc-cynomi-assess-1.json"',
      }),
      blob: async () => blob,
    });

    const result = await downloadCynomiJson("org-1", "assess-1", "token-xyz");
    expect(result).toEqual({ blob, filename: "agentic-grc-cynomi-assess-1.json" });
    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/organizations/org-1/assessments/assess-1/export/cynomi.json",
    );
    expect(fetch.mock.calls[0][1].headers.get("Authorization")).toBe("Bearer token-xyz");
  });

  it("falls back to default filename when Content-Disposition is missing", async () => {
    const mockBlob = new Blob(["%PDF-1.4"], { type: "application/pdf" });
    fetch.mockResolvedValueOnce({
      status: 200,
      ok: true,
      headers: new Headers({}),
      blob: async () => mockBlob,
    });

    const result = await downloadReportPdf("org-1", "assess-123", "token-abc");
    expect(result.filename).toBe("agentic-grc-report-assess-123.pdf");
    expect(result.blob).toBe(mockBlob);
  });

  it("rejects with ApiError carrying status and detail message on non-ok response", async () => {
    fetch.mockResolvedValueOnce({
      status: 404,
      ok: false,
      json: async () => ({ detail: "Assessment not found." }),
    });

    const error = await downloadReportPdf("org-1", "assess-1", "token").catch((err) => err);
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(404);
    expect(error.message).toBe("Assessment not found.");
  });

  it("rejects with standard message when fetch throws", async () => {
    fetch.mockRejectedValueOnce(new TypeError("Failed to fetch"));

    await expect(downloadReportPdf("org-1", "assess-1", "token")).rejects.toThrow(
      "Could not reach the API. Check that the backend is running.",
    );
  });

  it("calls downloadReportJson with json url, headers, and returns blob with parsed filename", async () => {
    const mockBlob = new Blob(['{"export_format":"agentic-grc.assessment-report"}'], {
      type: "application/json",
    });
    fetch.mockResolvedValueOnce({
      status: 200,
      ok: true,
      headers: new Headers({
        "Content-Disposition": 'attachment; filename="custom-report-name.json"',
      }),
      blob: async () => mockBlob,
    });

    const result = await downloadReportJson("org-1", "assess-1", "token-xyz");
    expect(result.blob).toBe(mockBlob);
    expect(result.filename).toBe("custom-report-name.json");

    expect(fetch).toHaveBeenCalledWith(
      "/api/v1/organizations/org-1/assessments/assess-1/report.json",
      expect.objectContaining({
        method: "GET",
        credentials: "omit",
        headers: expect.any(Headers),
      }),
    );
    const [, options] = fetch.mock.calls[0];
    expect(options.headers.get("Authorization")).toBe("Bearer token-xyz");
    expect(options.headers.get("Accept")).toBe("application/json");
  });

  it("downloadReportJson falls back to default filename when Content-Disposition is missing", async () => {
    const mockBlob = new Blob(["{}"], { type: "application/json" });
    fetch.mockResolvedValueOnce({
      status: 200,
      ok: true,
      headers: new Headers({}),
      blob: async () => mockBlob,
    });

    const result = await downloadReportJson("org-1", "assess-123", "token-abc");
    expect(result.filename).toBe("agentic-grc-report-assess-123.json");
    expect(result.blob).toBe(mockBlob);
  });

  it("downloadReportJson rejects with ApiError carrying status on non-ok response", async () => {
    fetch.mockResolvedValueOnce({
      status: 404,
      ok: false,
      json: async () => ({ detail: "Assessment not found." }),
    });

    const error = await downloadReportJson("org-1", "assess-1", "token").catch((err) => err);
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(404);
    expect(error.message).toBe("Assessment not found.");
  });

  it("retries a download once with a renewed token after a 401", async () => {
    const refresher = vi.fn().mockResolvedValue("fresh-token");
    const unregister = setAccessTokenRefresher(refresher);
    const mockBlob = new Blob(["%PDF-1.4"], { type: "application/pdf" });
    fetch
      .mockResolvedValueOnce({
        status: 401,
        ok: false,
        json: async () => ({ detail: "A valid Supabase session is required." }),
      })
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        headers: new Headers({}),
        blob: async () => mockBlob,
      });

    try {
      const result = await downloadReportPdf("org-1", "assess-1", "stale-token");
      expect(result.blob).toBe(mockBlob);
    } finally {
      unregister();
    }

    expect(refresher).toHaveBeenCalledWith("stale-token");
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls[1][0]).toBe(
      "/api/v1/organizations/org-1/assessments/assess-1/report.pdf",
    );
    expect(fetch.mock.calls[1][1].headers.get("Authorization")).toBe("Bearer fresh-token");
    expect(fetch.mock.calls[1][1].headers.get("Accept")).toBe("application/pdf");
  });

  it("loads signing state and finalizes through the assessment report endpoints", async () => {
    fetch
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => ({ signing_available: true, can_finalize: true, latest: null }),
      })
      .mockResolvedValueOnce({
        status: 201,
        ok: true,
        json: async () => ({ report_id: "signed-1", version_no: 1 }),
      });

    await getReportSignatureState("org one", "assessment/1", "token");
    await finalizeReport("org one", "assessment/1", "token");

    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/organizations/org%20one/assessments/assessment%2F1/report/signature",
    );
    expect(fetch.mock.calls[1][0]).toBe(
      "/api/v1/organizations/org%20one/assessments/assessment%2F1/report/finalize",
    );
    expect(fetch.mock.calls[1][1]).toEqual(
      expect.objectContaining({ method: "POST", credentials: "omit" }),
    );
  });

  it("finalizes in Spanish with the approving name (AGRC-275, AGRC-279)", async () => {
    fetch.mockResolvedValueOnce({ status: 201, ok: true, json: async () => ({ version_no: 1 }) });

    await finalizeReport("org-1", "assess-1", "token", "Consultant Alice", "es");

    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/organizations/org-1/assessments/assess-1/report/finalize?language=es",
    );
    expect(fetch.mock.calls[0][1].body).toBe(JSON.stringify({ approval_name: "Consultant Alice" }));
  });

  it("asks for the signature state of the selected PDF language", async () => {
    fetch.mockResolvedValueOnce({
      status: 200,
      ok: true,
      json: async () => ({ signing_available: true, can_finalize: false, language: "es" }),
    });

    await getReportSignatureState("org-1", "assess-1", "token", "es");

    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/organizations/org-1/assessments/assess-1/report/signature?language=es",
    );
  });

  it("sends a gap's priority review with only the priority and the reason", async () => {
    fetch
      .mockResolvedValueOnce({ status: 200, ok: true, json: async () => ({ priority: "Low" }) })
      .mockResolvedValueOnce({ status: 200, ok: true, json: async () => ({ priority: "High" }) });

    await reviewGapPriority(
      "org-1",
      "assess-1",
      "PR.AA-03",
      { priority: "Low", reason: "Test only." },
      "token",
    );
    await reviewGapPriority("org-1", "assess-1", "PR.AA-03", { priority: "High" }, "token");

    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/organizations/org-1/assessments/assess-1/gaps/PR.AA-03/priority",
    );
    expect(fetch.mock.calls[0][1]).toEqual(
      expect.objectContaining({
        method: "PUT",
        body: JSON.stringify({ priority: "Low", reason: "Test only." }),
      }),
    );
    expect(fetch.mock.calls[1][1].body).toBe(JSON.stringify({ priority: "High" }));
  });

  it("loads public metadata and sends the selected PDF for verification", async () => {
    fetch
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => ({ report_id: "signed report" }),
      })
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => ({ result: "valid" }),
      });
    const file = new File(["%PDF"], "report.pdf", { type: "application/pdf" });

    await getReportVerification("signed report");
    await verifyReportFile("signed report", file);

    expect(fetch.mock.calls[0][0]).toBe("/api/v1/reports/verify/signed%20report");
    expect(fetch.mock.calls[1][0]).toBe("/api/v1/reports/verify/signed%20report");
    expect(fetch.mock.calls[1][1].method).toBe("POST");
    expect(fetch.mock.calls[1][1].body).toBeInstanceOf(FormData);
    expect(fetch.mock.calls[1][1].body.get("file")).toBe(file);
  });

  it("revokes a signed version with a reason", async () => {
    fetch.mockResolvedValueOnce({
      status: 200,
      ok: true,
      json: async () => ({ status: "revoked" }),
    });

    await revokeReportSignature("org-1", "assessment-1", "report/1", "Superseded", "token");

    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/organizations/org-1/assessments/assessment-1/report/signature/report%2F1/revoke",
    );
    expect(fetch.mock.calls[0][1]).toEqual(
      expect.objectContaining({ method: "POST", body: JSON.stringify({ reason: "Superseded" }) }),
    );
  });
});
