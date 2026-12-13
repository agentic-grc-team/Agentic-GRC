import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { listAssessments } from "../assessments/api.js";
import { listOrganizations } from "../organizations/api.js";
import {
  DEMO_ASSESSMENT_ID,
  downloadReportJson,
  downloadSignedJsonBundle,
  downloadCynomiJson,
  downloadReportPdf,
  downloadRoadmapCsv,
  getAssessmentComparison,
  getComparisonCandidates,
  getControlTrace,
  finalizeReport,
  getPostureTrend,
  getGapAnalysisRuns,
  getReportPreview,
  getReportSignatureState,
  reviewGapPriority,
  revokeReportSignature,
} from "./api.js";
import ReportWorkspace from "./ReportWorkspace.jsx";

vi.mock("./api.js", async (importOriginal) => ({
  ...(await importOriginal()),
  getReportPreview: vi.fn(),
  getComparisonCandidates: vi.fn(),
  getAssessmentComparison: vi.fn(),
  getReportSignatureState: vi.fn(),
  finalizeReport: vi.fn(),
  revokeReportSignature: vi.fn(),
  downloadReportPdf: vi.fn(),
  downloadReportJson: vi.fn(),
  downloadSignedJsonBundle: vi.fn(),
  downloadCynomiJson: vi.fn(),
  getPostureTrend: vi.fn(),
  downloadRoadmapCsv: vi.fn(),
  getGapAnalysisRuns: vi.fn(),
  regenerateGapAnalysis: vi.fn(),
  getControlTrace: vi.fn(),
  reviewGapPriority: vi.fn(),
}));

vi.mock("../organizations/api.js", () => ({
  listOrganizations: vi.fn(),
}));

vi.mock("../assessments/api.js", () => ({
  listAssessments: vi.fn(),
}));

function deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  promise.catch(() => {});
  return { promise, resolve, reject };
}

const mockOrganizations = [
  {
    id: "org-1",
    name: "Acme Corp",
    sector: "Financial services",
    size: "51-250 employees",
    role: "member",
  },
  {
    id: "org-2",
    name: "Beta Industries",
    sector: "Healthcare",
    size: "250-500 employees",
    role: "administrator",
  },
];

const mockReportView = {
  organization: {
    id: "org-1",
    name: "Acme Corp",
    sector: "Financial services",
    size: "51-250 employees",
  },
  assessment: {
    id: DEMO_ASSESSMENT_ID,
    title: "Identity and access — demo assessment",
    framework: "NIST CSF 2.0",
    kb_version: "kb-demo-0.1",
    status: "awaiting_review",
    started_at: "2026-01-15T09:00:00Z",
    completed_at: null,
  },
  generated_at: "2026-10-12T19:00:00Z",
  is_demo_data: true,
  scope: [
    { code: "PR.AA-01", title: "Identity management" },
    { code: "PR.AA-03", title: "Authentication" },
    { code: "PR.AA-05", title: "Access permissions" },
    { code: "ID.AM-01", title: "Hardware inventory" },
    { code: "PR.PS-06", title: "Secure development" },
    { code: "DE.CM-01", title: "Network monitoring" },
  ],
  results: [
    {
      code: "PR.AA-01",
      title: "Identity management",
      control_status: "implemented",
      status_label: "Implemented",
      basis: "accepted_agent_result",
      reviewed_by: "Consultant Alice",
      reviewed_at: "2026-01-17T10:00:00Z",
      explanation: "Full identity governance.",
      not_assessed_reason: null,
      evidence: [
        {
          source_type: "tenant_configuration",
          reference: "Okta Config",
          excerpt: "Automated provisioning",
          nature: "implementation",
        },
      ],
      evidence_pending: false,
    },
    {
      code: "PR.AA-03",
      title: "Authentication",
      control_status: "partially_implemented",
      status_label: "Partially implemented",
      basis: "consultant_version",
      reviewed_by: "Aligo Consultant (demo)",
      reviewed_at: "2026-01-17T12:00:00Z",
      explanation: "MFA partial across legacy systems.",
      not_assessed_reason: null,
      evidence: [],
      evidence_pending: false,
    },
  ],
  pending: [
    {
      code: "PR.AA-05",
      title: "Access permissions",
      reason: "awaiting_review",
      reason_label: "Awaiting expert review",
    },
    {
      code: "ID.AM-01",
      title: "Hardware inventory",
      reason: "rejected_awaiting_new_version",
      reason_label: "Rejected by reviewer — consultant version pending",
    },
    {
      code: "DE.CM-01",
      title: "Network monitoring",
      reason: "no_result",
      reason_label: "Not yet assessed",
    },
  ],
  exclusions: [
    {
      code: "PR.PS-06",
      title: "Secure software development",
      justification: "Organization does not develop software in-house.",
      reviewed_by: "Aligo Consultant (demo)",
      reviewed_at: "2026-01-17T14:00:00Z",
    },
  ],
  summary: {
    controls_in_scope: 6,
    finalized: 3,
    pending: 3,
    coverage_pct: 50.0,
    final_with_evidence_pending: 0,
    compliance: {
      available: true,
      value_pct: 75.0,
      numerator: 1.5,
      denominator: 2,
      implemented: 1,
      partially_implemented: 1,
      not_implemented: 0,
      excluded_not_applicable: 1,
      not_assessed: 0,
      pending: 3,
      definition: "Server-defined compliance calculation over final reviewed results only.",
    },
    status_counts: {
      implemented: 1,
      partially_implemented: 1,
      not_implemented: 0,
      not_assessed: 0,
    },
  },
};

const mockReportPreview = {
  ...mockReportView,
  gap_list: {
    rules_id: "rule:risk-classification",
    rules_version: "0.1",
    rules_provisional: true,
    pending_controls: 3,
    gaps: [
      {
        control_code: "PR.AA-03",
        control_title: "Authentication",
        control_status: "partially_implemented",
        status_label: "Partially implemented",
        classified: true,
        priority: "High",
        risks: [{ name: "Unauthorized access", severity: "Extreme" }],
        reason: "Authentication of administrator accounts governs privileged access.",
        result_version: 2,
        basis: "consultant_version",
        explanation: "MFA partial across legacy systems.",
        evidence_pending: false,
      },
    ],
  },
  roadmap: {
    rules_id: "rule:roadmap-0.1",
    provisional: true,
    quick_wins: 1,
    strategic: 0,
    needs_decision: 0,
    actions: [
      {
        order: 1,
        phase: "quick_win",
        phase_label: "Quick win",
        control_code: "PR.AA-03",
        control_title: "Authentication",
        status_label: "Partially implemented",
        priority: "High",
        effort: "Low",
        time_horizon: "Short term",
        dependency: "Technology",
        action: "Enforce MFA for every administrator account",
        owner: null,
        due_date: null,
      },
    ],
  },
};

const mockReportViewWithEvidencePending = {
  ...mockReportView,
  results: [
    {
      ...mockReportView.results[0],
      evidence_pending: true,
    },
    {
      ...mockReportView.results[1],
      evidence_pending: false,
    },
  ],
  summary: {
    ...mockReportView.summary,
    final_with_evidence_pending: 1,
  },
};

const mockAssessments = [
  {
    id: "assess-1",
    title: "Identity and access",
    status: "in_progress",
    started_at: "2026-10-13T09:00:00Z",
  },
];

describe("ReportWorkspace", () => {
  const originalCreateObjectURL = URL.createObjectURL;
  const originalRevokeObjectURL = URL.revokeObjectURL;

  beforeEach(() => {
    window.sessionStorage.clear();
    vi.clearAllMocks();
    listOrganizations.mockReset();
    listAssessments.mockReset();
    getReportPreview.mockReset();
    getComparisonCandidates.mockReset();
    getAssessmentComparison.mockReset();
    getReportSignatureState.mockReset();
    finalizeReport.mockReset();
    revokeReportSignature.mockReset();
    downloadReportPdf.mockReset();
    downloadReportJson.mockReset();
    downloadSignedJsonBundle.mockReset();
    downloadCynomiJson.mockReset();
    getPostureTrend.mockReset();
    getPostureTrend.mockResolvedValue({ points: [] });
    downloadRoadmapCsv.mockReset();
    getGapAnalysisRuns.mockReset();
    getGapAnalysisRuns.mockResolvedValue([]);
    listOrganizations.mockResolvedValue(mockOrganizations);
    listAssessments.mockResolvedValue(mockAssessments);
    getReportPreview.mockResolvedValue(mockReportView);
    getComparisonCandidates.mockResolvedValue([]);
    getReportSignatureState.mockResolvedValue({
      signing_available: false,
      can_finalize: false,
      latest: null,
    });
  });

  afterEach(() => {
    URL.createObjectURL = originalCreateObjectURL;
    URL.revokeObjectURL = originalRevokeObjectURL;
    vi.restoreAllMocks();
  });

  it("loads organizations, then requests the preview for the first organization with assess-1 and the token", async () => {
    render(<ReportWorkspace accessToken="test-bearer-token" />);

    expect(screen.getByRole("status")).toHaveTextContent("Loading report preview…");

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    expect(listOrganizations).toHaveBeenCalledWith("test-bearer-token");
    expect(listAssessments).toHaveBeenCalledWith("org-1", "test-bearer-token");
    expect(getReportPreview).toHaveBeenCalledWith("org-1", "assess-1", "test-bearer-token");
  });

  it("restores a permitted assessment after refresh", async () => {
    window.sessionStorage.setItem("agrc.workspace-selection:user-1:reports:org-1", "assess-2");
    listAssessments.mockResolvedValue([
      { id: "assess-1", title: "First", status: "in_progress" },
      { id: "assess-2", title: "Second", status: "in_progress" },
    ]);
    render(<ReportWorkspace accessToken="token" sessionId="user-1" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(getReportPreview).toHaveBeenCalledWith("org-1", "assess-2", "token");
  });

  it("renders the summary tiles with the right numbers, including '50.0%'", async () => {
    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const summary = screen.getByText("Controls in scope").closest("dl");
    expect(within(summary).getByText("Controls in scope").parentElement).toHaveTextContent("6");
    expect(within(summary).getByText("Final results").parentElement).toHaveTextContent("2");
    expect(within(summary).getByText("Pending review").parentElement).toHaveTextContent("3");
    expect(within(summary).getByText("Exclusions").parentElement).toHaveTextContent("1");
    expect(within(summary).getByText("Review coverage").parentElement).toHaveTextContent("50.0%");
    const compliance = screen
      .getByRole("heading", { name: "Compliance summary" })
      .closest("section");
    expect(compliance).toHaveTextContent("Implemented1");
    expect(compliance).toHaveTextContent("Partially implemented1");
    expect(compliance).toHaveTextContent("75.0%compliance figure");
    expect(compliance).toHaveTextContent("Review coverage: 50.0%");
    expect(compliance).toHaveTextContent("Assessment: Identity and access — demo assessment");
    expect(compliance).toHaveTextContent("Based on 2 of 6 controls · 1 not applicable");
    expect(compliance).toHaveTextContent("3 awaiting a final result · 1 approved exclusions");
  });

  it("shows the server's unavailable compliance state instead of treating zero coverage as the figure", async () => {
    getReportPreview.mockResolvedValueOnce({
      ...mockReportView,
      summary: {
        ...mockReportView.summary,
        coverage_pct: 0,
        compliance: {
          ...mockReportView.summary.compliance,
          available: false,
          value_pct: null,
          denominator: 0,
        },
      },
    });
    render(<ReportWorkspace accessToken="test-token" />);

    const summary = (await screen.findByRole("heading", { name: "Compliance summary" })).closest(
      "section",
    );
    expect(summary).toHaveTextContent("Unavailable");
    expect(summary).toHaveTextContent("Review coverage: 0.0%");
    expect(summary).not.toHaveTextContent("0.0%compliance figure");
  });

  it("finalizes an eligible completed report and shows the immutable signed version", async () => {
    getReportPreview.mockResolvedValue({
      ...mockReportView,
      is_demo_data: false,
      assessment: { ...mockReportView.assessment, status: "completed" },
    });
    getReportSignatureState.mockResolvedValue({
      signing_available: true,
      can_finalize: true,
      latest: null,
    });
    finalizeReport.mockResolvedValue({
      report_id: "5b58cfaf-c49e-42ea-99cb-d7cc0f235735",
      version_no: 1,
      status: "active",
      finalized_by: "consultant@example.com",
      signed_at: "2026-11-27T20:00:00Z",
      fingerprint: "AA:BB:CC",
      key_id: "key-1",
      verification_url: "http://localhost:5173/verify-report/id",
      revoked_at: null,
      revoked_reason: null,
    });
    vi.spyOn(window, "confirm").mockReturnValue(true);

    render(<ReportWorkspace accessToken="test-token" />);
    fireEvent.click(await screen.findByRole("button", { name: "Finalize and sign report" }));

    expect(window.confirm).toHaveBeenCalledWith(
      "Finalize and digitally sign this report? The signed version will be immutable.",
    );
    expect(finalizeReport).toHaveBeenCalledWith("org-1", "assess-1", "test-token");
    expect(await screen.findByRole("heading", { name: "Report version 1" })).toBeInTheDocument();
    expect(screen.getByText("SHA-256: AA:BB:CC")).toBeInTheDocument();
    const verificationLink = screen.getByRole("link", { name: /Verify signature/ });
    expect(verificationLink).toHaveAttribute("href", "http://localhost:5173/verify-report/id");
    expect(verificationLink).toHaveAttribute("target", "_blank");
    expect(verificationLink).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByRole("status")).toHaveTextContent(
      "Report version 1 was finalized and signed.",
    );
    finalizeReport.mockRejectedValueOnce({
      status: 409,
      message: "The report content already matches the latest signed version.",
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign new version" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(
      screen.queryByText("Report version 1 was finalized and signed."),
    ).not.toBeInTheDocument();
  });

  function signedVersion(version, status = "active") {
    return {
      report_id: `report-${version}`,
      version_no: version,
      status,
      finalized_by: "consultant@example.com",
      signed_at: "2026-11-27T20:00:00Z",
      fingerprint: "AA:BB:CC",
      key_id: "key-1",
      verification_url: `http://localhost:5173/verify-report/report-${version}`,
      revocation_reason: status === "revoked" ? "Test revocation" : null,
    };
  }

  function mockCompletedReport() {
    getReportPreview.mockResolvedValue({
      ...mockReportView,
      is_demo_data: false,
      assessment: { ...mockReportView.assessment, status: "completed" },
    });
  }

  it("requires the consultant name for certificate approval and downloads the matching ZIP", async () => {
    mockCompletedReport();
    getReportSignatureState.mockResolvedValue({
      signing_available: true,
      can_finalize: true,
      certificate_signing: true,
      latest: null,
    });
    const signed = { ...signedVersion(1), certificate_sha256: "a".repeat(64) };
    finalizeReport.mockResolvedValue(signed);
    const prompt = vi
      .spyOn(window, "prompt")
      .mockReturnValueOnce(null)
      .mockReturnValueOnce("  ")
      .mockReturnValue("  Consultant Alice  ");
    vi.spyOn(window, "confirm").mockReturnValue(true);
    URL.createObjectURL = vi.fn(() => "blob:signed-json");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    downloadSignedJsonBundle.mockResolvedValue({ blob: new Blob(["zip"]), filename: "signed.zip" });
    render(<ReportWorkspace accessToken="test-token" />);
    const finalize = await screen.findByRole("button", { name: "Finalize and sign report" });
    fireEvent.click(finalize);
    expect(finalizeReport).not.toHaveBeenCalled();
    fireEvent.click(finalize);
    expect(finalizeReport).not.toHaveBeenCalled();
    expect(screen.getByText(/Enter your full name/)).toBeInTheDocument();
    fireEvent.click(finalize);
    expect(prompt).toHaveBeenCalledTimes(3);
    expect(finalizeReport).toHaveBeenCalledWith(
      "org-1",
      "assess-1",
      "test-token",
      "Consultant Alice",
    );
    const download = await screen.findByRole("button", {
      name: "Download signed JSON + signature",
    });
    fireEvent.click(download);
    expect(downloadSignedJsonBundle).toHaveBeenCalledWith(
      "org-1",
      "assess-1",
      signed.report_id,
      "test-token",
    );
    expect(
      await screen.findByText("Signed JSON and detached signature downloaded."),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Sign new version" }));
    expect(finalizeReport).toHaveBeenCalledTimes(2);
    expect(finalizeReport).toHaveBeenLastCalledWith(
      "org-1",
      "assess-1",
      "test-token",
      "Consultant Alice",
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Sign new version" })).toBeEnabled(),
    );
  });

  it("uses the active certificate version for ZIP downloads, even when the latest is revoked", async () => {
    mockCompletedReport();
    const active = { ...signedVersion(1), certificate_sha256: "a".repeat(64) };
    const latest = { ...signedVersion(2, "revoked"), certificate_sha256: "b".repeat(64) };
    getReportSignatureState.mockResolvedValue({
      signing_available: true,
      can_finalize: false,
      latest,
      active,
    });
    URL.createObjectURL = vi.fn(() => "blob:active-json");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    downloadSignedJsonBundle.mockResolvedValue({ blob: new Blob(["zip"]), filename: "active.zip" });
    render(<ReportWorkspace accessToken="test-token" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Download signed JSON + signature" }),
    );
    expect(downloadSignedJsonBundle).toHaveBeenCalledWith(
      "org-1",
      "assess-1",
      active.report_id,
      "test-token",
    );
    expect(
      await screen.findByText("Signed JSON and detached signature downloaded."),
    ).toBeInTheDocument();
  });

  it("does not offer a signed JSON bundle for a legacy signature", async () => {
    mockCompletedReport();
    const active = signedVersion(1);
    getReportSignatureState.mockResolvedValue({
      signing_available: true,
      can_finalize: true,
      latest: active,
      active,
    });
    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Report version 1" });
    expect(
      screen.queryByRole("button", { name: "Download signed JSON + signature" }),
    ).not.toBeInTheDocument();
  });

  it("warns when the active signed report is out of date", async () => {
    mockCompletedReport();
    const active = signedVersion(1);
    getReportSignatureState.mockResolvedValue({
      signing_available: true,
      can_finalize: true,
      latest: active,
      active,
      is_outdated: true,
    });

    render(<ReportWorkspace accessToken="test-token" />);

    expect(await screen.findByText(/The signed report is out of date/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign new version" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Revoke signature (v1)" })).toBeInTheDocument();
  });

  it("revokes the older active signature when the latest version is revoked", async () => {
    mockCompletedReport();
    const latest = signedVersion(2, "revoked");
    const active = signedVersion(1);

    getReportSignatureState.mockResolvedValue({
      signing_available: true,
      can_finalize: true,
      latest,
      active,
      is_outdated: true,
    });

    revokeReportSignature.mockResolvedValue(signedVersion(1, "revoked"));
    vi.spyOn(window, "prompt").mockReturnValue("Revoke older version");

    render(<ReportWorkspace accessToken="test-token" />);

    expect(
      await screen.findByText("PDF download uses active signed version 1."),
    ).toBeInTheDocument();

    expect(screen.getByRole("link", { name: /Verify signature.*v2/ })).toHaveAttribute(
      "href",
      latest.verification_url,
    );
    expect(screen.getByRole("link", { name: /Verify active signature.*v1/ })).toHaveAttribute(
      "href",
      active.verification_url,
    );

    getReportSignatureState.mockResolvedValue({
      signing_available: true,
      can_finalize: true,
      latest,
      active: null,
      is_outdated: false,
    });

    fireEvent.click(screen.getByRole("button", { name: "Revoke signature (v1)" }));

    expect(revokeReportSignature).toHaveBeenCalledWith(
      "org-1",
      "assess-1",
      "report-1",
      "Revoke older version",
      "test-token",
    );

    expect(await screen.findByText(/No active signature remains/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Report version 2" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Verify active signature/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Verify signature.*v2/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Revoke signature/ })).not.toBeInTheDocument();
  });

  it("shows unsigned PDF fallback when no active signature remains", async () => {
    mockCompletedReport();
    getReportSignatureState.mockResolvedValue({
      signing_available: true,
      can_finalize: true,
      latest: signedVersion(1, "revoked"),
      active: null,
      is_outdated: false,
    });

    render(<ReportWorkspace accessToken="test-token" />);

    expect(await screen.findByText(/No active signature remains/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download PDF" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Revoke signature/ })).not.toBeInTheDocument();
  });

  it("shows signature freshness without signing or revocation actions for read-only users", async () => {
    mockCompletedReport();
    const active = signedVersion(1);
    getReportSignatureState.mockResolvedValue({
      signing_available: true,
      can_finalize: false,
      latest: active,
      active,
      is_outdated: true,
    });

    render(<ReportWorkspace accessToken="test-token" />);

    expect(await screen.findByText(/The signed report is out of date/)).toBeInTheDocument();
    expect(screen.getByText(/An administrator or consultant must finalize/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Verify signature.*v1/ })).toHaveAttribute(
      "href",
      active.verification_url,
    );
    expect(screen.queryByRole("button", { name: "Sign new version" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Revoke signature/ })).not.toBeInTheDocument();
  });

  it("shows the gap list that comes with the preview, without a separate request", async () => {
    getReportPreview.mockReset();
    getReportPreview.mockResolvedValue(mockReportPreview);

    render(<ReportWorkspace accessToken="test-token" />);

    const table = await screen.findByRole("table", { name: "Gaps by criticality" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(1);
    expect(within(rows[0]).getByText("PR.AA-03")).toBeInTheDocument();
    expect(
      within(rows[0]).getByText("Based on version 2 · consultant version"),
    ).toBeInTheDocument();
    expect(getReportPreview).toHaveBeenCalledTimes(1);
  });

  it("shows no gap section when the preview has no gap list", async () => {
    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByRole("table", { name: "Reviewed results" });
    expect(screen.queryByRole("heading", { name: "Gaps by criticality" })).not.toBeInTheDocument();
  });

  it("reviewed results table contains 'Partially implemented' and the reviewer with the date", async () => {
    render(<ReportWorkspace accessToken="test-token" />);

    const table = await screen.findByRole("table", { name: "Reviewed results" });
    expect(within(table).getByText("Partially implemented")).toBeInTheDocument();
    expect(within(table).getByText("Aligo Consultant (demo) · 2026-01-17")).toBeInTheDocument();
  });

  it("shows no 'Why?' to a member who cannot read reasoning traces", async () => {
    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByRole("table", { name: "Reviewed results" });
    expect(screen.queryByRole("button", { name: /^Why / })).not.toBeInTheDocument();
    expect(getControlTrace).not.toHaveBeenCalled();
  });

  it.each([
    ["smooth", false],
    ["auto", true],
  ])("opens, focuses and scrolls to the reasoning trace (%s)", async (behavior, reducedMotion) => {
    const previousScrollIntoView = Element.prototype.scrollIntoView;
    const scrollIntoView = vi.fn();
    const matchMedia = vi.fn(() => ({ matches: reducedMotion }));

    Element.prototype.scrollIntoView = scrollIntoView;
    vi.stubGlobal("matchMedia", matchMedia);

    try {
      listOrganizations.mockResolvedValue([{ ...mockOrganizations[0], role: "consultant" }]);
      getControlTrace.mockResolvedValue({
        result_id: "result-1",
        organization_id: "org-1",
        organization_name: "Acme Corp",
        assessment_id: "assess-1",
        assessment_title: "Identity and access",
        control_code: "PR.AA-01",
        control_title: "Identity management",
        result_version: 1,
        result_author: "agent",
        result_trace_id: null,
        steps: [],
      });
      render(<ReportWorkspace accessToken="test-token" sessionId="user-1" />);

      const why = await screen.findByRole("button", { name: "Why PR.AA-01 has this result" });
      fireEvent.click(why);

      expect(
        await screen.findByRole("heading", { name: "Why PR.AA-01 has this result" }),
      ).toBeInTheDocument();
      await waitFor(() =>
        expect(getControlTrace).toHaveBeenCalledWith("org-1", "assess-1", "PR.AA-01", "test-token"),
      );
      expect(
        await screen.findByText("No recorded decision is linked to this result version."),
      ).toBeInTheDocument();
      const panel = screen.getByRole("region", { name: "Explanation for PR.AA-01" });
      expect(panel).toHaveFocus();
      expect(matchMedia).toHaveBeenCalledWith("(prefers-reduced-motion: reduce)");
      expect(scrollIntoView).toHaveBeenCalledWith({
        behavior,
        block: "start",
      });
      expect(scrollIntoView.mock.contexts).toContain(panel);
      expect(why).toHaveAttribute("aria-pressed", "true");

      fireEvent.click(why);
      expect(
        screen.queryByRole("heading", { name: "Why PR.AA-01 has this result" }),
      ).not.toBeInTheDocument();
    } finally {
      if (previousScrollIntoView === undefined) {
        delete Element.prototype.scrollIntoView;
      } else {
        Element.prototype.scrollIntoView = previousScrollIntoView;
      }
      vi.unstubAllGlobals();
    }
  });

  it("a pending control appears in the 'Pending review' table and not in the 'Reviewed results' table", async () => {
    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const reviewedTable = screen.getByRole("table", { name: "Reviewed results" });
    const pendingTable = screen.getByRole("table", { name: "Pending review" });

    expect(within(pendingTable).getByText("PR.AA-05")).toBeInTheDocument();
    expect(within(reviewedTable).queryByText("PR.AA-05")).not.toBeInTheDocument();
  });

  it("exclusion row shows its justification", async () => {
    render(<ReportWorkspace accessToken="test-token" />);

    const exclusionsTable = await screen.findByRole("table", { name: "Exclusions" });
    expect(within(exclusionsTable).getByText("PR.PS-06")).toBeInTheDocument();
    expect(
      within(exclusionsTable).getByText("Organization does not develop software in-house."),
    ).toBeInTheDocument();
  });

  it("shows the 'Demo data' badge and the pending notice", async () => {
    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    expect(screen.getByText("Demo data")).toHaveClass("report-badge");
    expect(screen.getByText(/3 control\(s\) pending expert review/)).toHaveClass("report-notice");
  });

  it("assessment status shows 'Awaiting review' (label), not awaiting_review", async () => {
    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    expect(screen.getByText(/Status: Awaiting review/)).toBeInTheDocument();
    expect(screen.queryByText(/Status: awaiting_review/)).not.toBeInTheDocument();
  });

  it("with 2 organizations, changing the select requests the preview for the second org", async () => {
    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const select = screen.getByLabelText("Organization");
    expect(select).toBeInTheDocument();

    fireEvent.change(select, { target: { value: "org-2" } });

    await waitFor(() => {
      expect(getReportPreview).toHaveBeenCalledWith("org-2", "assess-1", "test-token");
    });
  });

  it("stale response: preview for org A resolves after the user switched to org B -> only org B's data is displayed", async () => {
    const previewA = deferred();
    const previewB = deferred();

    getReportPreview.mockImplementation((orgId) => {
      if (orgId === "org-1") return previewA.promise;
      if (orgId === "org-2") return previewB.promise;
      return Promise.reject(new Error("Unknown org"));
    });

    render(<ReportWorkspace accessToken="test-token" />);

    // Switch to org-2 while org-1 is still loading
    const select = await screen.findByLabelText("Organization");
    fireEvent.change(select, { target: { value: "org-2" } });

    // Org B resolves
    previewB.resolve({
      ...mockReportView,
      assessment: {
        ...mockReportView.assessment,
        title: "Org B Assessment Title",
      },
    });

    await screen.findByRole("heading", { name: "Org B Assessment Title" });

    // Org A resolves late; flush its handlers so a missing guard would re-render
    await act(async () => {
      previewA.resolve({
        ...mockReportView,
        assessment: {
          ...mockReportView.assessment,
          title: "Org A Assessment Title",
        },
      });
    });

    // Make sure Org B is displayed and Org A is never displayed
    expect(screen.getByRole("heading", { name: "Org B Assessment Title" })).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Org A Assessment Title" }),
    ).not.toBeInTheDocument();
  });

  it("empty organizations -> empty-state text and getReportPreview not called", async () => {
    listOrganizations.mockResolvedValueOnce([]);

    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByText(
      "You are not a member of any organization yet. Ask your administrator for an invitation.",
    );

    expect(getReportPreview).not.toHaveBeenCalled();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("organizations request fails -> shows the error, not the empty state, and retries", async () => {
    listOrganizations.mockRejectedValueOnce({
      status: 401,
      message: "Could not validate credentials.",
    });

    render(<ReportWorkspace accessToken="test-token" />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Your session has expired. Sign in again to continue.");
    expect(
      screen.queryByText(/You are not a member of any organization yet/),
    ).not.toBeInTheDocument();
    expect(getReportPreview).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(listOrganizations).toHaveBeenCalledTimes(2);
  });

  it("preview 404 -> shows 'No report is available for this organization yet.'; clicking 'Try again' calls getReportPreview again", async () => {
    getReportPreview.mockRejectedValueOnce({
      status: 404,
      message: "Assessment not found.",
    });

    render(<ReportWorkspace accessToken="test-token" />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("No report is available for this organization yet.");

    getReportPreview.mockResolvedValueOnce(mockReportView);
    const tryAgainBtn = screen.getByRole("button", { name: "Try again" });
    fireEvent.click(tryAgainBtn);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(getReportPreview).toHaveBeenCalledTimes(2);
  });

  it("preview 401 -> session-expired message", async () => {
    getReportPreview.mockRejectedValueOnce({
      status: 401,
      message: "Could not validate credentials.",
    });

    render(<ReportWorkspace accessToken="test-token" />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Your session has expired. Sign in again to continue.");
  });

  it("download success handles blob, anchor click, revokeObjectURL, and success status", async () => {
    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const downloadDeferred = deferred();
    downloadReportPdf.mockReturnValueOnce(downloadDeferred.promise);

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const downloadBtn = screen.getByRole("button", { name: "Download PDF" });
    fireEvent.click(downloadBtn);

    expect(downloadBtn).toBeDisabled();
    expect(downloadBtn).toHaveTextContent("Preparing PDF…");

    downloadDeferred.resolve({
      blob: new Blob(["%PDF-1.4 demo"]),
      filename: "agentic-grc-report-x.pdf",
    });

    await screen.findByText("Report downloaded.");
    expect(clickSpy).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:test");
    });
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(1);
    expect(downloadBtn).not.toBeDisabled();
    expect(downloadBtn).toHaveTextContent("Download PDF");
  });

  it("download failure shows alert with the 404 message and preview remains visible", async () => {
    downloadReportPdf.mockRejectedValueOnce({
      status: 404,
      message: "Assessment not found.",
    });

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const downloadBtn = screen.getByRole("button", { name: "Download PDF" });
    fireEvent.click(downloadBtn);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("No report is available for this organization yet.");
    expect(
      screen.getByRole("heading", { name: "Identity and access — demo assessment" }),
    ).toBeInTheDocument();
  });

  it("token change clears the old screen while new session organizations are pending", async () => {
    const { rerender } = render(<ReportWorkspace accessToken="token-1" sessionId="user-1" />);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(screen.getByText("Acme Corp")).toBeInTheDocument();
    expect(screen.getByText("Controls in scope")).toBeInTheDocument();
    expect(screen.getAllByRole("table").length).toBeGreaterThan(0);

    const orgsPending = deferred();
    listOrganizations.mockReturnValueOnce(orgsPending.promise);

    rerender(<ReportWorkspace accessToken="token-2" sessionId="user-2" />);

    expect(screen.queryByText("Acme Corp")).not.toBeInTheDocument();
    expect(screen.queryByText("Controls in scope")).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(listOrganizations).toHaveBeenCalledWith("token-2");
  });

  it("old preview after token change is ignored", async () => {
    const preview1 = deferred();
    getReportPreview.mockReturnValueOnce(preview1.promise);

    const { rerender } = render(<ReportWorkspace accessToken="token-1" sessionId="user-1" />);

    await waitFor(() => {
      expect(getReportPreview).toHaveBeenCalledWith("org-1", "assess-1", "token-1");
    });

    const token2Orgs = [
      {
        id: "org-2",
        name: "Beta Industries",
        sector: "Healthcare",
        size: "250-500 employees",
        role: "administrator",
      },
    ];
    const preview2 = {
      ...mockReportView,
      organization: {
        id: "org-2",
        name: "Beta Industries",
        sector: "Healthcare",
        size: "250-500 employees",
      },
      assessment: {
        ...mockReportView.assessment,
        title: "Beta Assessment Title",
      },
    };

    const token2OrgsPending = deferred();
    listOrganizations.mockReturnValueOnce(token2OrgsPending.promise);
    getReportPreview.mockResolvedValueOnce(preview2);

    rerender(<ReportWorkspace accessToken="token-2" sessionId="user-2" />);

    // The old response arrives while the new session's organizations are still loading: no newer
    // preview request exists yet, so only the invalidation on token change can keep it off screen.
    await act(async () => {
      preview1.resolve({
        ...mockReportView,
        assessment: {
          ...mockReportView.assessment,
          title: "Old Token-1 Assessment Title",
        },
      });
    });

    expect(
      screen.queryByRole("heading", { name: "Old Token-1 Assessment Title" }),
    ).not.toBeInTheDocument();

    await act(async () => {
      token2OrgsPending.resolve(token2Orgs);
    });

    await screen.findByRole("heading", { name: "Beta Assessment Title" });
    expect(screen.getByText(/Beta Industries/)).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Old Token-1 Assessment Title" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Acme Corp")).not.toBeInTheDocument();
  });

  it("new session with no organizations ignores old preview response", async () => {
    const preview1 = deferred();
    getReportPreview.mockReturnValueOnce(preview1.promise);

    const { rerender } = render(<ReportWorkspace accessToken="token-1" sessionId="user-1" />);

    await waitFor(() => {
      expect(getReportPreview).toHaveBeenCalledWith("org-1", "assess-1", "token-1");
    });

    listOrganizations.mockResolvedValueOnce([]);
    rerender(<ReportWorkspace accessToken="token-2" sessionId="user-2" />);

    await screen.findByText(
      "You are not a member of any organization yet. Ask your administrator for an invitation.",
    );

    await act(async () => {
      preview1.resolve(mockReportView);
    });

    expect(
      screen.getByText(
        "You are not a member of any organization yet. Ask your administrator for an invitation.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Identity and access — demo assessment" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("new session whose organizations request fails keeps error alert and ignores old preview", async () => {
    const preview1 = deferred();
    getReportPreview.mockReturnValueOnce(preview1.promise);

    const { rerender } = render(<ReportWorkspace accessToken="token-1" sessionId="user-1" />);

    await waitFor(() => {
      expect(getReportPreview).toHaveBeenCalledWith("org-1", "assess-1", "token-1");
    });

    listOrganizations.mockRejectedValueOnce({ status: 401, message: "Unauthorized" });
    rerender(<ReportWorkspace accessToken="token-2" sessionId="user-2" />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Your session has expired. Sign in again to continue.");

    await act(async () => {
      preview1.resolve(mockReportView);
    });

    expect(alert).toHaveTextContent("Your session has expired. Sign in again to continue.");
    expect(
      screen.queryByRole("heading", { name: "Identity and access — demo assessment" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("switching organization during a pending download invalidates the download", async () => {
    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const downloadDeferred = deferred();
    downloadReportPdf.mockReturnValueOnce(downloadDeferred.promise);

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const downloadBtn = screen.getByRole("button", { name: "Download PDF" });
    fireEvent.click(downloadBtn);

    expect(downloadBtn).toBeDisabled();
    expect(downloadBtn).toHaveTextContent("Preparing PDF…");

    const select = screen.getByLabelText("Organization");
    fireEvent.change(select, { target: { value: "org-2" } });

    await act(async () => {
      downloadDeferred.resolve({
        blob: new Blob(["%PDF-1.4 demo"]),
        filename: "agentic-grc-report-org1.pdf",
      });
    });

    expect(clickSpy).not.toHaveBeenCalled();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
    expect(screen.queryByText("Report downloaded.")).not.toBeInTheDocument();

    const currentDownloadBtn = await screen.findByRole("button", { name: "Download PDF" });
    expect(currentDownloadBtn).not.toBeDisabled();
    expect(currentDownloadBtn).toHaveTextContent("Download PDF");
  });

  it("token change during a pending download invalidates the download", async () => {
    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const downloadDeferred = deferred();
    downloadReportPdf.mockReturnValueOnce(downloadDeferred.promise);

    const { rerender } = render(<ReportWorkspace accessToken="token-1" sessionId="user-1" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const downloadBtn = screen.getByRole("button", { name: "Download PDF" });
    fireEvent.click(downloadBtn);

    expect(downloadBtn).toBeDisabled();
    expect(downloadBtn).toHaveTextContent("Preparing PDF…");

    rerender(<ReportWorkspace accessToken="token-2" sessionId="user-2" />);

    await act(async () => {
      downloadDeferred.resolve({
        blob: new Blob(["%PDF-1.4 demo"]),
        filename: "agentic-grc-report-token1.pdf",
      });
    });

    expect(clickSpy).not.toHaveBeenCalled();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
    expect(screen.queryByText("Report downloaded.")).not.toBeInTheDocument();
  });

  it("stale download failure does not show an error alert", async () => {
    const downloadDeferred = deferred();
    downloadReportPdf.mockReturnValueOnce(downloadDeferred.promise);

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const downloadBtn = screen.getByRole("button", { name: "Download PDF" });
    fireEvent.click(downloadBtn);

    const select = screen.getByLabelText("Organization");
    fireEvent.change(select, { target: { value: "org-2" } });

    await act(async () => {
      downloadDeferred.reject({
        status: 404,
        message: "Assessment not found.",
      });
    });

    expect(
      screen.queryByText("No report is available for this organization yet."),
    ).not.toBeInTheDocument();
  });

  it("unmount during a pending download does not save file or trigger unmounted warnings", async () => {
    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => {});

    const downloadDeferred = deferred();
    downloadReportPdf.mockReturnValueOnce(downloadDeferred.promise);

    const { unmount } = render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const downloadBtn = screen.getByRole("button", { name: "Download PDF" });
    fireEvent.click(downloadBtn);

    unmount();

    await act(async () => {
      downloadDeferred.resolve({
        blob: new Blob(["%PDF-1.4 demo"]),
        filename: "agentic-grc-report.pdf",
      });
    });

    expect(clickSpy).not.toHaveBeenCalled();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
    expect(consoleErrorSpy).not.toHaveBeenCalled();
  });

  it("token change never requests the previous organization's preview with the new token", async () => {
    const { rerender } = render(<ReportWorkspace accessToken="token-1" sessionId="user-1" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(getReportPreview).toHaveBeenCalledWith("org-1", "assess-1", "token-1");

    const token2OrgsPending = deferred();
    listOrganizations.mockReturnValueOnce(token2OrgsPending.promise);

    // On the token change, the preview effect runs in the same render as the old selection (org-1).
    rerender(<ReportWorkspace accessToken="token-2" sessionId="user-2" />);
    await act(async () => {});

    expect(getReportPreview).not.toHaveBeenCalledWith("org-1", "assess-1", "token-2");
    expect(getReportPreview).toHaveBeenCalledTimes(1);

    // The new session does not include org-1, so a call with org-1 and token-2 is never legitimate.
    await act(async () => {
      token2OrgsPending.resolve([mockOrganizations[1]]);
    });

    await waitFor(() => {
      expect(getReportPreview).toHaveBeenCalledWith("org-2", "assess-1", "token-2");
    });
    expect(getReportPreview).not.toHaveBeenCalledWith("org-1", "assess-1", "token-2");
    expect(getReportPreview).toHaveBeenCalledTimes(2);
  });

  it("shows 'Evidence pending' badge only on rows where evidence_pending is true", async () => {
    getReportPreview.mockResolvedValueOnce(mockReportViewWithEvidencePending);

    render(<ReportWorkspace accessToken="test-token" />);

    const table = await screen.findByRole("table", { name: "Reviewed results" });
    const row1 = within(table).getByText("PR.AA-01").closest("tr");
    const row2 = within(table).getByText("PR.AA-03").closest("tr");

    expect(within(row1).getByText("Implemented")).toBeInTheDocument();
    const badge = within(row1).getByText("Evidence pending");
    expect(badge).toBeInTheDocument();
    expect(badge).toHaveClass("report-evidence-badge");

    expect(within(row2).getByText("Partially implemented")).toBeInTheDocument();
    expect(within(row2).queryByText("Evidence pending")).not.toBeInTheDocument();
  });

  it("lists the evidence files linked to a final result as not yet verified", async () => {
    getReportPreview.mockResolvedValueOnce({
      ...mockReportView,
      results: [
        {
          ...mockReportView.results[0],
          linked_evidence: [
            {
              id: "file-1",
              file_name: "conditional-access-mfa.pdf",
              file_type: "PDF",
              size_bytes: 120400,
              sha256: "a".repeat(64),
              uploaded_at: "2026-11-16T01:45:00Z",
              verification: "not_verified",
              verification_label: "Not yet verified by Aligo",
              linked_at: "2026-11-16T01:45:00Z",
              added_after_review: false,
            },
            {
              id: "file-2",
              file_name: "conditional-access-mfa.pdf",
              file_type: "PDF",
              size_bytes: 120400,
              sha256: "a".repeat(64),
              uploaded_at: "2026-11-17T09:00:00Z",
              verification: "not_verified",
              verification_label: "Not yet verified by Aligo",
              linked_at: "2026-11-17T09:00:00Z",
              added_after_review: true,
            },
          ],
        },
        mockReportView.results[1],
      ],
    });

    render(<ReportWorkspace accessToken="test-token" />);

    const table = await screen.findByRole("table", { name: "Reviewed results" });
    const files = within(table).getByRole("list", {
      name: `Evidence files for ${mockReportView.results[0].code}`,
    });
    // The same file uploaded twice is listed twice, and the later upload says it came after the review.
    expect(within(files).getAllByText("conditional-access-mfa.pdf")).toHaveLength(2);
    expect(within(files).getByText("PDF · Not yet verified by Aligo")).toBeInTheDocument();
    expect(
      within(files).getByText("PDF · Not yet verified by Aligo · Added after the review"),
    ).toBeInTheDocument();

    const otherRow = within(table).getByText(mockReportView.results[1].code).closest("tr");
    expect(within(otherRow).queryByRole("list")).not.toBeInTheDocument();
  });

  it("renders the 'Final results with evidence pending' summary tile", async () => {
    const { unmount } = render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const defaultSummary = screen.getByText("Controls in scope").closest("dl");
    expect(
      within(defaultSummary).getByText("Final results with evidence pending").parentElement,
    ).toHaveTextContent("0");

    unmount();

    getReportPreview.mockResolvedValueOnce(mockReportViewWithEvidencePending);
    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const variantSummary = screen.getByText("Controls in scope").closest("dl");
    expect(
      within(variantSummary).getByText("Final results with evidence pending").parentElement,
    ).toHaveTextContent("1");
  });

  it("renders the explanatory note only when final_with_evidence_pending > 0", async () => {
    const { unmount } = render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    expect(
      screen.queryByText(/Results marked “Evidence pending” were accepted by an Aligo consultant/),
    ).not.toBeInTheDocument();

    unmount();

    getReportPreview.mockResolvedValueOnce(mockReportViewWithEvidencePending);
    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const note = screen.getByText(
      /Results marked “Evidence pending” were accepted by an Aligo consultant on the basis of the participant's statement; the supporting evidence has not been validated yet\./,
    );
    expect(note).toBeInTheDocument();
    expect(note).toHaveClass("report-evidence-note");
  });

  it("tolerates missing final_with_evidence_pending in summary and renders 0", async () => {
    const { final_with_evidence_pending: _discarded, ...summaryWithoutField } =
      mockReportView.summary;
    const previewWithoutField = {
      ...mockReportView,
      summary: summaryWithoutField,
    };
    getReportPreview.mockResolvedValueOnce(previewWithoutField);

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const summary = screen.getByText("Controls in scope").closest("dl");
    expect(
      within(summary).getByText("Final results with evidence pending").parentElement,
    ).toHaveTextContent("0");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("revokes the download object URL after click via timer, exactly once, and never for stale downloads", async () => {
    URL.createObjectURL = vi.fn(() => "blob:test-timer");
    URL.revokeObjectURL = vi.fn();
    let clicked = false;
    let revokedBeforeTimers = null;
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {
      clicked = true;
      // A microtask runs after the rest of the synchronous code but before any setTimeout callback,
      // so this is true only if the URL was revoked synchronously right after the click.
      queueMicrotask(() => {
        revokedBeforeTimers = URL.revokeObjectURL.mock.calls.length > 0;
      });
    });

    const downloadDeferred = deferred();
    downloadReportPdf.mockReturnValueOnce(downloadDeferred.promise);

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const downloadBtn = screen.getByRole("button", { name: "Download PDF" });
    fireEvent.click(downloadBtn);

    downloadDeferred.resolve({
      blob: new Blob(["%PDF-1.4 demo"]),
      filename: "agentic-grc-report.pdf",
    });

    await waitFor(() => {
      expect(clicked).toBe(true);
      expect(revokedBeforeTimers).not.toBeNull();
    });
    expect(revokedBeforeTimers).toBe(false);

    await waitFor(() => {
      expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:test-timer");
    });
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(1);

    URL.revokeObjectURL.mockClear();
    URL.createObjectURL.mockClear();

    const staleDeferred = deferred();
    downloadReportPdf.mockReturnValueOnce(staleDeferred.promise);

    fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));

    fireEvent.change(screen.getByLabelText("Organization"), {
      target: { value: "org-2" },
    });

    await act(async () => {
      staleDeferred.resolve({
        blob: new Blob(["%PDF-1.4 demo"]),
        filename: "stale.pdf",
      });
    });

    expect(URL.createObjectURL).not.toHaveBeenCalled();
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
  });

  it("requests assessments for the selected organization, then the preview for the first assessment", async () => {
    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    expect(listOrganizations).toHaveBeenCalledWith("test-token");
    expect(listAssessments).toHaveBeenCalledWith("org-1", "test-token");
    expect(getReportPreview).toHaveBeenCalledWith("org-1", "assess-1", "test-token");
  });

  it("loads the server comparison only after an earlier completed assessment is selected", async () => {
    getComparisonCandidates.mockResolvedValueOnce([{ id: "assess-2", title: "Earlier" }]);
    getAssessmentComparison.mockResolvedValueOnce({
      current: { id: "assess-1", compliance: { available: true, value_pct: 75 } },
      previous: { id: "assess-2", compliance: { available: true, value_pct: 50 } },
      compliance_change_pct: 25,
      warnings: [],
      scope: { common: 1, added: [], removed: [] },
      controls: [
        {
          code: "PR.AA-01",
          title: "Identity management",
          previous_status: "partially_implemented",
          current_status: "implemented",
          change: "improved",
        },
      ],
    });
    listAssessments.mockResolvedValueOnce([
      { id: "assess-1", title: "Current", status: "completed", created_at: "2026-11-01T12:00:00Z" },
      { id: "assess-2", title: "Earlier", status: "completed", created_at: "2026-10-01T12:00:00Z" },
    ]);
    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("combobox", { name: "Previous assessment" });
    expect(getReportPreview).toHaveBeenCalledTimes(1);
    expect(getComparisonCandidates).toHaveBeenCalledWith("org-1", "assess-1", "test-token");
    expect(getAssessmentComparison).not.toHaveBeenCalled();

    fireEvent.change(screen.getByRole("combobox", { name: "Previous assessment" }), {
      target: { value: "assess-2" },
    });
    await screen.findByRole("table", { name: "Control status comparison" });
    expect(getAssessmentComparison).toHaveBeenCalledWith(
      "org-1",
      "assess-1",
      "assess-2",
      "test-token",
    );
    expect(getReportPreview).toHaveBeenCalledTimes(1);
  });

  it("with 2 assessments: the picker shows both labels (title · status · date); choosing the second requests its preview", async () => {
    listAssessments.mockResolvedValueOnce([
      {
        id: "assess-1",
        title: "Identity and access",
        status: "in_progress",
        started_at: "2026-10-13T09:00:00Z",
      },
      {
        id: "assess-2",
        title: "Network security",
        status: "awaiting_review",
        started_at: "2026-09-01T12:00:00Z",
      },
    ]);

    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const select = screen.getByLabelText("Assessment");
    expect(select).toBeInTheDocument();

    const options = within(select).getAllByRole("option");
    expect(options).toHaveLength(2);
    expect(options[0]).toHaveTextContent("Identity and access · In progress · 2026-10-13");
    expect(options[1]).toHaveTextContent("Network security · Awaiting review · 2026-09-01");

    fireEvent.change(select, { target: { value: "assess-2" } });

    await waitFor(() => {
      expect(getReportPreview).toHaveBeenCalledWith("org-1", "assess-2", "test-token");
    });
  });

  it("with 0 assessments: shows 'No assessments yet for this organization.' and getReportPreview is not called", async () => {
    listAssessments.mockResolvedValueOnce([]);

    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByText("No assessments yet for this organization.");

    expect(getReportPreview).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("Assessment")).not.toBeInTheDocument();
  });

  it("exactly 1 assessment: shows 'Assessment: Identity and access' and no select", async () => {
    listAssessments.mockResolvedValueOnce([
      {
        id: "assess-1",
        title: "Identity and access",
        status: "in_progress",
        started_at: "2026-10-13T09:00:00Z",
      },
    ]);

    render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    expect(screen.getByText("Assessment: Identity and access")).toBeInTheDocument();
    expect(screen.queryByLabelText("Assessment")).not.toBeInTheDocument();
  });

  it("assessment list error 401 -> session-expired alert; 'Try again' calls listAssessments again", async () => {
    listAssessments.mockRejectedValueOnce({
      status: 401,
      message: "Could not validate credentials.",
    });

    render(<ReportWorkspace accessToken="test-token" />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Your session has expired. Sign in again to continue.");
    expect(getReportPreview).not.toHaveBeenCalled();

    listAssessments.mockResolvedValueOnce(mockAssessments);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(listAssessments).toHaveBeenCalledTimes(2);
  });

  it("stale assessments: the list for org A resolves after switching to org B -> only B's assessments are shown and only B's preview is requested", async () => {
    const assessmentsA = deferred();
    const assessmentsB = deferred();

    listAssessments.mockImplementation((orgId) => {
      if (orgId === "org-1") return assessmentsA.promise;
      if (orgId === "org-2") return assessmentsB.promise;
      return Promise.reject(new Error("Unknown org"));
    });

    render(<ReportWorkspace accessToken="test-token" />);

    const orgSelect = await screen.findByLabelText("Organization");
    fireEvent.change(orgSelect, { target: { value: "org-2" } });

    await act(async () => {
      assessmentsB.resolve([
        {
          id: "assess-b",
          title: "Org B Assessment",
          status: "completed",
        },
      ]);
    });

    await screen.findByText("Assessment: Org B Assessment");

    await act(async () => {
      assessmentsA.resolve([
        {
          id: "assess-a",
          title: "Org A Assessment",
          status: "draft",
        },
      ]);
    });

    expect(screen.getByText("Assessment: Org B Assessment")).toBeInTheDocument();
    expect(screen.queryByText("Assessment: Org A Assessment")).not.toBeInTheDocument();
    expect(getReportPreview).toHaveBeenCalledWith("org-2", "assess-b", "test-token");
    expect(getReportPreview).not.toHaveBeenCalledWith(
      "org-1",
      expect.anything(),
      expect.anything(),
    );
    expect(getReportPreview).not.toHaveBeenCalledWith(
      expect.anything(),
      "assess-a",
      expect.anything(),
    );
  });

  it("organization change never requests the new organization's preview with the previous organization's assessment", async () => {
    listAssessments.mockImplementation((orgId) =>
      Promise.resolve(
        orgId === "org-1"
          ? [{ id: "assess-a", title: "Org A Assessment", status: "in_progress" }]
          : [{ id: "assess-b", title: "Org B Assessment", status: "in_progress" }],
      ),
    );

    render(<ReportWorkspace accessToken="test-token" />);

    // Organization A is fully loaded (assessment selected, preview shown) before the switch.
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(getReportPreview).toHaveBeenCalledWith("org-1", "assess-a", "test-token");

    fireEvent.change(screen.getByLabelText("Organization"), { target: { value: "org-2" } });

    await waitFor(() => {
      expect(getReportPreview).toHaveBeenCalledWith("org-2", "assess-b", "test-token");
    });
    expect(getReportPreview).not.toHaveBeenCalledWith("org-2", "assess-a", "test-token");
    expect(getReportPreview).toHaveBeenCalledTimes(2);
  });

  it("stale preview on assessment change: preview for assessment 1 resolves after selecting assessment 2 -> only assessment 2's data is shown", async () => {
    listAssessments.mockResolvedValueOnce([
      {
        id: "assess-1",
        title: "Assessment 1",
        status: "in_progress",
      },
      {
        id: "assess-2",
        title: "Assessment 2",
        status: "in_progress",
      },
    ]);

    const preview1 = deferred();
    const preview2 = deferred();

    getReportPreview.mockImplementation((_orgId, assessId) => {
      if (assessId === "assess-1") return preview1.promise;
      if (assessId === "assess-2") return preview2.promise;
      return Promise.reject(new Error("Unknown assessment"));
    });

    render(<ReportWorkspace accessToken="test-token" />);

    const assessSelect = await screen.findByLabelText("Assessment");
    fireEvent.change(assessSelect, { target: { value: "assess-2" } });

    await act(async () => {
      preview2.resolve({
        ...mockReportView,
        assessment: {
          ...mockReportView.assessment,
          id: "assess-2",
          title: "Assessment 2 Title",
        },
      });
    });

    await screen.findByRole("heading", { name: "Assessment 2 Title" });

    await act(async () => {
      preview1.resolve({
        ...mockReportView,
        assessment: {
          ...mockReportView.assessment,
          id: "assess-1",
          title: "Assessment 1 Title",
        },
      });
    });

    expect(screen.getByRole("heading", { name: "Assessment 2 Title" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Assessment 1 Title" })).not.toBeInTheDocument();
  });

  it("stale download on assessment change: download pending for assessment 1 -> select assessment 2 -> resolve -> no createObjectURL, no click, no 'Report downloaded.'; button enabled", async () => {
    listAssessments.mockResolvedValue([
      {
        id: "assess-1",
        title: "Assessment 1",
        status: "in_progress",
      },
      {
        id: "assess-2",
        title: "Assessment 2",
        status: "in_progress",
      },
    ]);

    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const downloadDeferred = deferred();
    downloadReportPdf.mockReturnValueOnce(downloadDeferred.promise);

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const downloadBtn = screen.getByRole("button", { name: "Download PDF" });
    fireEvent.click(downloadBtn);

    expect(downloadBtn).toBeDisabled();
    expect(downloadBtn).toHaveTextContent("Preparing PDF…");

    const select = screen.getByLabelText("Assessment");
    fireEvent.change(select, { target: { value: "assess-2" } });

    await act(async () => {
      downloadDeferred.resolve({
        blob: new Blob(["%PDF-1.4 demo"]),
        filename: "agentic-grc-report-assess1.pdf",
      });
    });

    expect(clickSpy).not.toHaveBeenCalled();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
    expect(screen.queryByText("Report downloaded.")).not.toBeInTheDocument();

    const currentDownloadBtn = await screen.findByRole("button", { name: "Download PDF" });
    expect(currentDownloadBtn).not.toBeDisabled();
    expect(currentDownloadBtn).toHaveTextContent("Download PDF");
  });

  it("download uses the selected assessment id", async () => {
    URL.createObjectURL = vi.fn(() => "blob:test-selected-assessment");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    listAssessments.mockResolvedValueOnce([
      {
        id: "assess-1",
        title: "Assessment 1",
        status: "in_progress",
      },
      {
        id: "assess-2",
        title: "Assessment 2",
        status: "in_progress",
      },
    ]);

    downloadReportPdf.mockResolvedValueOnce({
      blob: new Blob(["%PDF-1.4 demo"]),
      filename: "agentic-grc-report.pdf",
    });

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const select = screen.getByLabelText("Assessment");
    fireEvent.change(select, { target: { value: "assess-2" } });

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const downloadBtn = screen.getByRole("button", { name: "Download PDF" });
    fireEvent.click(downloadBtn);

    await screen.findByText("Report downloaded.");
    expect(downloadReportPdf).toHaveBeenCalledWith("org-1", "assess-2", "test-token");
    expect(clickSpy).toHaveBeenCalledOnce();
    await waitFor(() =>
      expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:test-selected-assessment"),
    );
  });

  it("demo option: with VITE_SHOW_DEMO_REPORT='true' and 0 real assessments -> demo assessment shown and preview requested; unset -> empty message and no demo", async () => {
    listAssessments.mockResolvedValue([]);

    // 1. With variable unset
    const { unmount } = render(<ReportWorkspace accessToken="test-token" />);

    await screen.findByText("No assessments yet for this organization.");
    expect(getReportPreview).not.toHaveBeenCalled();
    expect(screen.queryByText(/Demo assessment/)).not.toBeInTheDocument();

    unmount();
    getReportPreview.mockClear();
    listAssessments.mockResolvedValue([]);

    // 2. With VITE_SHOW_DEMO_REPORT = "true"
    vi.stubEnv("VITE_SHOW_DEMO_REPORT", "true");
    try {
      render(<ReportWorkspace accessToken="test-token" />);

      await screen.findByText("Assessment: Demo assessment (sample data)");
      await waitFor(() =>
        expect(getReportPreview).toHaveBeenCalledWith("org-1", DEMO_ASSESSMENT_ID, "test-token"),
      );
    } finally {
      vi.unstubAllEnvs();
    }
  });

  it("Token refresh keeps the selection", async () => {
    listAssessments.mockImplementation((orgId) =>
      Promise.resolve([
        { id: `${orgId}-assess-1`, title: `${orgId} Assess 1`, status: "in_progress" },
        { id: `${orgId}-assess-2`, title: `${orgId} Assess 2`, status: "in_progress" },
      ]),
    );
    getReportPreview.mockImplementation((orgId, assessId) =>
      Promise.resolve({
        ...mockReportView,
        organization: { ...mockReportView.organization, id: orgId },
        assessment: { ...mockReportView.assessment, id: assessId, title: `Preview ${assessId}` },
      }),
    );

    const { rerender } = render(<ReportWorkspace accessToken="token-1" sessionId="user-1" />);

    await screen.findByRole("heading", { name: "Preview org-1-assess-1" });

    // Select org-2 and its second assessment
    fireEvent.change(screen.getByLabelText("Organization"), { target: { value: "org-2" } });
    await screen.findByRole("heading", { name: "Preview org-2-assess-1" });

    fireEvent.change(screen.getByLabelText("Assessment"), { target: { value: "org-2-assess-2" } });
    await screen.findByRole("heading", { name: "Preview org-2-assess-2" });

    const orgsCallsBefore = listOrganizations.mock.calls.length;
    const assessmentsCallsBefore = listAssessments.mock.calls.length;
    const previewCallsBefore = getReportPreview.mock.calls.length;

    // Rerender with new token and same sessionId
    rerender(<ReportWorkspace accessToken="token-2" sessionId="user-1" />);

    expect(listOrganizations).toHaveBeenCalledTimes(1);
    expect(listOrganizations).toHaveBeenCalledTimes(orgsCallsBefore);
    expect(listAssessments).toHaveBeenCalledTimes(assessmentsCallsBefore);
    expect(getReportPreview).toHaveBeenCalledTimes(previewCallsBefore);

    expect(screen.getByLabelText("Organization")).toHaveValue("org-2");
    expect(screen.getByLabelText("Assessment")).toHaveValue("org-2-assess-2");
    expect(screen.getByRole("heading", { name: "Preview org-2-assess-2" })).toBeInTheDocument();
  });

  it("Token refresh uses the new token", async () => {
    listAssessments.mockImplementation((orgId) =>
      Promise.resolve([
        { id: `${orgId}-assess-1`, title: `${orgId} Assess 1`, status: "in_progress" },
        { id: `${orgId}-assess-2`, title: `${orgId} Assess 2`, status: "in_progress" },
      ]),
    );
    getReportPreview.mockImplementation((orgId, assessId) =>
      Promise.resolve({
        ...mockReportView,
        organization: { ...mockReportView.organization, id: orgId },
        assessment: { ...mockReportView.assessment, id: assessId, title: `Preview ${assessId}` },
      }),
    );

    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    downloadReportPdf.mockResolvedValueOnce({
      blob: new Blob(["%PDF-1.4 demo"]),
      filename: "report.pdf",
    });

    const { rerender } = render(<ReportWorkspace accessToken="token-1" sessionId="user-1" />);

    await screen.findByRole("heading", { name: "Preview org-1-assess-1" });

    fireEvent.change(screen.getByLabelText("Organization"), { target: { value: "org-2" } });
    await screen.findByRole("heading", { name: "Preview org-2-assess-1" });

    fireEvent.change(screen.getByLabelText("Assessment"), { target: { value: "org-2-assess-2" } });
    await screen.findByRole("heading", { name: "Preview org-2-assess-2" });

    rerender(<ReportWorkspace accessToken="token-2" sessionId="user-1" />);

    const downloadBtn = screen.getByRole("button", { name: "Download PDF" });
    fireEvent.click(downloadBtn);

    expect(downloadReportPdf).toHaveBeenCalledWith("org-2", "org-2-assess-2", "token-2");
  });

  it("Token refresh during a pending download keeps it", async () => {
    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const downloadDeferred = deferred();
    downloadReportPdf.mockReturnValueOnce(downloadDeferred.promise);

    const { rerender } = render(<ReportWorkspace accessToken="token-1" sessionId="user-1" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const downloadBtn = screen.getByRole("button", { name: "Download PDF" });
    fireEvent.click(downloadBtn);

    expect(downloadBtn).toBeDisabled();
    expect(downloadBtn).toHaveTextContent("Preparing PDF…");

    rerender(<ReportWorkspace accessToken="token-2" sessionId="user-1" />);

    await act(async () => {
      downloadDeferred.resolve({
        blob: new Blob(["%PDF-1.4 demo"]),
        filename: "agentic-grc-report.pdf",
      });
    });

    await screen.findByText("Report downloaded.");
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
  });

  it("Token refresh retries a failed step", async () => {
    getReportPreview.mockRejectedValueOnce({
      status: 401,
      message: "Could not validate credentials.",
    });

    const { rerender } = render(<ReportWorkspace accessToken="token-1" sessionId="user-1" />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Your session has expired. Sign in again to continue.");

    getReportPreview.mockResolvedValueOnce(mockReportView);

    rerender(<ReportWorkspace accessToken="token-2" sessionId="user-1" />);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(getReportPreview).toHaveBeenCalledWith("org-1", "assess-1", "token-2");
    expect(getReportPreview).toHaveBeenCalledTimes(2);
  });

  it("New session still resets", async () => {
    const { rerender } = render(<ReportWorkspace accessToken="token-1" sessionId="user-1" />);

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(screen.getByText("Acme Corp")).toBeInTheDocument();

    const orgsPending = deferred();
    listOrganizations.mockReturnValueOnce(orgsPending.promise);

    rerender(<ReportWorkspace accessToken="token-2" sessionId="user-2" />);

    expect(
      screen.queryByRole("heading", { name: "Identity and access — demo assessment" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Acme Corp")).not.toBeInTheDocument();
    expect(listOrganizations).toHaveBeenCalledWith("token-2");
  });

  it("initialOrganizationId", async () => {
    const { unmount } = render(
      <ReportWorkspace accessToken="test-token" sessionId="user-1" initialOrganizationId="org-2" />,
    );

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    // org-2 is requested first: the first organization (org-1) is never loaded on the way.
    expect(listAssessments.mock.calls[0]).toEqual(["org-2", "test-token"]);
    expect(listAssessments).not.toHaveBeenCalledWith("org-1", "test-token");
    expect(getReportPreview).not.toHaveBeenCalledWith(
      "org-1",
      expect.anything(),
      expect.anything(),
    );
    expect(screen.getByLabelText("Organization")).toHaveValue("org-2");

    unmount();
    listAssessments.mockClear();

    render(
      <ReportWorkspace
        accessToken="test-token"
        sessionId="user-1"
        initialOrganizationId="unknown-org-id"
      />,
    );

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(listAssessments).toHaveBeenCalledWith("org-1", "test-token");
    expect(screen.getByLabelText("Organization")).toHaveValue("org-1");
  });

  it("onOrganizationChange", async () => {
    const onOrganizationChange = vi.fn();

    render(
      <ReportWorkspace
        accessToken="test-token"
        sessionId="user-1"
        onOrganizationChange={onOrganizationChange}
      />,
    );

    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(onOrganizationChange).toHaveBeenCalledWith("org-1");

    fireEvent.change(screen.getByLabelText("Organization"), { target: { value: "org-2" } });

    await waitFor(() => {
      expect(onOrganizationChange).toHaveBeenCalledWith("org-2");
    });
  });

  it("JSON download success calls downloadReportJson, shows 'Preparing JSON…', disables both buttons, shows 'JSON export downloaded.', and re-enables both buttons", async () => {
    URL.createObjectURL = vi.fn(() => "blob:test-json");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const downloadDeferred = deferred();
    downloadReportJson.mockReturnValueOnce(downloadDeferred.promise);

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const pdfBtn = screen.getByRole("button", { name: "Download PDF" });
    const jsonBtn = screen.getByRole("button", { name: "Download JSON" });

    fireEvent.click(jsonBtn);

    expect(downloadReportJson).toHaveBeenCalledWith("org-1", "assess-1", "test-token");
    expect(jsonBtn).toBeDisabled();
    expect(pdfBtn).toBeDisabled();
    expect(jsonBtn).toHaveTextContent("Preparing JSON…");
    expect(pdfBtn).toHaveTextContent("Download PDF");

    downloadDeferred.resolve({
      blob: new Blob(["{}"], { type: "application/json" }),
      filename: "agentic-grc-report-x.json",
    });

    await screen.findByText("JSON export downloaded.");
    expect(clickSpy).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:test-json");
    });
    expect(jsonBtn).not.toBeDisabled();
    expect(pdfBtn).not.toBeDisabled();
    expect(jsonBtn).toHaveTextContent("Download JSON");
    expect(pdfBtn).toHaveTextContent("Download PDF");
  });

  it("downloads the separate Cynomi export for consultants", async () => {
    listOrganizations.mockResolvedValueOnce([{ ...mockOrganizations[0], role: "consultant" }]);
    listAssessments.mockResolvedValueOnce([{ ...mockAssessments[0], status: "completed" }]);
    getReportPreview.mockResolvedValueOnce({
      ...mockReportView,
      assessment: { ...mockReportView.assessment, status: "completed" },
    });
    URL.createObjectURL = vi.fn(() => "blob:cynomi");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    downloadCynomiJson.mockResolvedValueOnce({
      blob: new Blob(["{}"], { type: "application/json" }),
      filename: "agentic-grc-cynomi-assess-1.json",
    });

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    fireEvent.click(screen.getByRole("button", { name: "Download Cynomi JSON" }));
    expect(downloadCynomiJson).toHaveBeenCalledWith("org-1", "assess-1", "test-token");
    await screen.findByText("Cynomi JSON export downloaded.");
    expect(clickSpy).toHaveBeenCalledTimes(1);
  });

  it("groups the recommendations by risk level when the preview has the plan", async () => {
    const [gap] = mockReportPreview.gap_list.gaps;
    getReportPreview.mockResolvedValue({
      ...mockReportPreview,
      remediation_by_risk: {
        rules_id: "rule:remediation-by-risk-0.1",
        provisional: true,
        cross_cutting: 0,
        without_recommendation: [],
        levels: [
          {
            level: "Extreme",
            label: "Extreme risk",
            recommendations: [
              {
                control_code: gap.control_code,
                control_title: gap.control_title,
                priority: gap.priority,
                task: "Enforce MFA",
                time_horizon: "Short term",
                specific_risk: "Administrator accounts can be taken over with a password alone.",
                mitigates: gap.risks,
                also_relevant_to: [],
              },
            ],
          },
        ],
      },
    });

    render(<ReportWorkspace accessToken="test-token" />);

    const extreme = await screen.findByRole("region", { name: "Extreme risk" });
    expect(
      within(extreme).getByText(
        "Mitigates: Administrator accounts can be taken over with a password alone.",
      ),
    ).toBeInTheDocument();
    expect(
      within(extreme).getByText("Risk category: Unauthorized access (Extreme)"),
    ).toBeInTheDocument();
  });

  it("lets a consultant change a gap's priority and reloads the report in place", async () => {
    listOrganizations.mockResolvedValueOnce([{ ...mockOrganizations[0], role: "consultant" }]);
    const [gap] = mockReportPreview.gap_list.gaps;
    const changed = {
      ...gap,
      priority: "Medium",
      priority_review: {
        action: "changed",
        rule_priority: "High",
        priority: "Medium",
        reason: "Legacy systems are being retired.",
        result_version: 2,
        reviewed_by: "Aligo consultant",
        reviewed_at: "2026-12-11T20:00:00Z",
      },
    };
    getReportPreview.mockResolvedValueOnce(mockReportPreview).mockResolvedValueOnce({
      ...mockReportPreview,
      gap_list: { ...mockReportPreview.gap_list, gaps: [changed] },
    });
    reviewGapPriority.mockResolvedValueOnce(changed);

    render(<ReportWorkspace accessToken="test-token" />);
    fireEvent.click(await screen.findByRole("button", { name: "Review the priority of PR.AA-03" }));
    const form = screen.getByRole("form", { name: "Review the priority of PR.AA-03" });
    fireEvent.change(within(form).getByLabelText("Priority"), { target: { value: "Medium" } });
    fireEvent.change(within(form).getByLabelText("Reason (required)"), {
      target: { value: "Legacy systems are being retired." },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Change priority" }));

    expect(await screen.findByText("Changed by a consultant from High")).toBeInTheDocument();
    expect(reviewGapPriority).toHaveBeenCalledWith(
      "org-1",
      "assess-1",
      "PR.AA-03",
      { priority: "Medium", reason: "Legacy systems are being retired." },
      "test-token",
    );
    expect(screen.getByRole("status")).toHaveTextContent("Priority of PR.AA-03 changed to Medium.");
    expect(getReportPreview).toHaveBeenCalledTimes(2);
  });

  it("keeps the selected PDF language when it reloads the signature after a priority review", async () => {
    // Review of #160: with Spanish selected, the reload must ask for the Spanish signature, or the
    // card (and Revoke) would switch to the English PDF.
    listOrganizations.mockResolvedValueOnce([{ ...mockOrganizations[0], role: "consultant" }]);
    const [gap] = mockReportPreview.gap_list.gaps;
    getReportPreview.mockResolvedValue(mockReportPreview);
    getReportSignatureState.mockResolvedValue({
      signing_available: true,
      can_finalize: true,
      latest: null,
      active: null,
      signed_languages: [],
    });
    reviewGapPriority.mockResolvedValueOnce({
      ...gap,
      priority_review: {
        action: "confirmed",
        rule_priority: gap.priority,
        priority: gap.priority,
        reason: null,
        result_version: 1,
        reviewed_by: "Aligo consultant",
        reviewed_at: "2026-12-12T20:00:00Z",
      },
    });

    render(<ReportWorkspace accessToken="test-token" />);
    fireEvent.change(await screen.findByLabelText("PDF language"), { target: { value: "es" } });
    await waitFor(() => {
      expect(getReportSignatureState).toHaveBeenLastCalledWith(
        "org-1",
        "assess-1",
        "test-token",
        "es",
      );
    });
    const before = getReportSignatureState.mock.calls.length;

    fireEvent.click(screen.getByRole("button", { name: "Review the priority of PR.AA-03" }));
    const form = screen.getByRole("form", { name: "Review the priority of PR.AA-03" });
    fireEvent.click(within(form).getByRole("button", { name: "Confirm priority" }));

    await waitFor(() => {
      expect(getReportSignatureState.mock.calls.length).toBeGreaterThan(before);
    });
    expect(getReportSignatureState).toHaveBeenLastCalledWith(
      "org-1",
      "assess-1",
      "test-token",
      "es",
    );
  });

  it("does not let a representative review a priority", async () => {
    listOrganizations.mockResolvedValueOnce([{ ...mockOrganizations[0], role: "representative" }]);
    getReportPreview.mockResolvedValue(mockReportPreview);

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("table", { name: "Gaps by criticality" });
    expect(screen.queryByRole("button", { name: /Review the priority/ })).not.toBeInTheDocument();
  });

  it("does not show Cynomi export to a representative", async () => {
    listOrganizations.mockResolvedValueOnce([{ ...mockOrganizations[0], role: "representative" }]);
    listAssessments.mockResolvedValueOnce([{ ...mockAssessments[0], status: "completed" }]);
    getReportPreview.mockResolvedValueOnce({
      ...mockReportView,
      assessment: { ...mockReportView.assessment, status: "completed" },
    });

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(screen.queryByRole("button", { name: "Download Cynomi JSON" })).not.toBeInTheDocument();
  });

  it("disables Cynomi export until the assessment is completed", async () => {
    listOrganizations.mockResolvedValueOnce([{ ...mockOrganizations[0], role: "consultant" }]);

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(screen.getByRole("button", { name: "Download Cynomi JSON" })).toBeDisabled();
  });

  it("does not show Cynomi export on the demo assessment", async () => {
    listOrganizations.mockResolvedValueOnce([{ ...mockOrganizations[0], role: "consultant" }]);
    listAssessments.mockResolvedValueOnce([
      { ...mockAssessments[0], id: DEMO_ASSESSMENT_ID, status: "completed" },
    ]);

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });
    expect(screen.queryByRole("button", { name: "Download Cynomi JSON" })).not.toBeInTheDocument();
  });

  it("marks a partially assessed result and lists what was left out", async () => {
    getReportPreview.mockResolvedValue({
      ...mockReportPreview,
      summary: { ...mockReportPreview.summary, partially_assessed: 1 },
      results: [
        {
          ...mockReportPreview.results[0],
          partial_assessment: {
            label: "Partially assessed",
            questions: ["INC-02"],
            covered: "Incidents are classified by type and severity.",
            left_out: ["How the response strategy for an active incident is chosen (Ex3)."],
          },
        },
      ],
    });

    render(<ReportWorkspace accessToken="test-token" />);

    const table = await screen.findByRole("table", { name: "Reviewed results" });
    expect(within(table).getByText("Partially assessed")).toBeInTheDocument();
    expect(
      within(table).getByText("How the response strategy for an active incident is chosen (Ex3)."),
    ).toBeInTheDocument();
    expect(screen.getByText(/rest on a question that covers only part/)).toBeInTheDocument();
  });

  it("downloads and signs the PDF in Spanish when chosen", async () => {
    URL.createObjectURL = vi.fn(() => "blob:test-pdf");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    getReportPreview.mockResolvedValue(mockReportPreview);
    downloadReportPdf.mockResolvedValueOnce({
      blob: new Blob(["%PDF"], { type: "application/pdf" }),
      filename: "agentic-grc-report-assess-1-es.pdf",
    });

    render(<ReportWorkspace accessToken="test-token" />);

    const language = await screen.findByLabelText("PDF language");
    expect(
      within(screen.getByRole("group", { name: "Export report" })).getByText(
        "Language applies to the PDF only. JSON exports keep their original content.",
      ),
    ).toBeInTheDocument();
    expect(language).toHaveValue("en");
    fireEvent.change(language, { target: { value: "es" } });
    fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));

    await waitFor(() => {
      expect(downloadReportPdf).toHaveBeenCalledWith("org-1", "assess-1", "test-token", "es");
    });
  });

  it("finalizes in the chosen language and reloads the signature for that language", async () => {
    mockCompletedReport();
    getReportSignatureState.mockResolvedValue({
      signing_available: true,
      can_finalize: true,
      language: "en",
      latest: null,
      active: null,
      signed_languages: [],
    });
    finalizeReport.mockResolvedValue({ ...signedVersion(1), language: "es" });
    vi.spyOn(window, "confirm").mockReturnValue(true);

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("button", { name: "Finalize and sign report" });
    fireEvent.change(screen.getByLabelText("PDF language"), { target: { value: "es" } });

    await waitFor(() => {
      expect(getReportSignatureState).toHaveBeenLastCalledWith(
        "org-1",
        "assess-1",
        "test-token",
        "es",
      );
    });
    fireEvent.click(await screen.findByRole("button", { name: "Finalize and sign report" }));

    await waitFor(() => {
      expect(finalizeReport).toHaveBeenCalledWith(
        "org-1",
        "assess-1",
        "test-token",
        undefined,
        "es",
      );
    });
    expect(await screen.findByText("DIGITALLY SIGNED · SPANISH PDF")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Report version 1 was finalized and signed in Spanish.",
    );
  });

  it("does not show a Spanish signature as signed for the English PDF", async () => {
    // Regression (review of #160): after signing in Spanish, choosing English (or reloading the
    // page, which starts in English) must not show the Spanish signature, because the English
    // download is an unsigned draft.
    mockCompletedReport();
    const spanish = { ...signedVersion(1), language: "es" };
    getReportSignatureState.mockImplementation((orgId, assessmentId, token, language = "en") =>
      Promise.resolve(
        language === "es"
          ? {
              signing_available: true,
              can_finalize: true,
              language: "es",
              latest: spanish,
              active: spanish,
              is_outdated: false,
              signed_languages: ["es"],
            }
          : {
              signing_available: true,
              can_finalize: true,
              language: "en",
              latest: null,
              active: null,
              is_outdated: false,
              signed_languages: ["es"],
            },
      ),
    );

    render(<ReportWorkspace accessToken="test-token" />);

    expect(
      await screen.findByText(
        "There is no signed English PDF. Download PDF gives an unsigned English draft. Signed PDF available in: Spanish.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/DIGITALLY SIGNED/)).not.toBeInTheDocument();
    expect(screen.queryByText("SHA-256: AA:BB:CC")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Verify signature/ })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Sign the English PDF" })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("PDF language"), { target: { value: "es" } });

    expect(await screen.findByText("DIGITALLY SIGNED · SPANISH PDF")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Verify signature/ })).toBeInTheDocument();
    expect(screen.queryByText(/There is no signed/)).not.toBeInTheDocument();
  });

  it("shows the remediation roadmap and downloads it as CSV", async () => {
    URL.createObjectURL = vi.fn(() => "blob:test-csv");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    getReportPreview.mockResolvedValue(mockReportPreview);
    downloadRoadmapCsv.mockResolvedValueOnce({
      blob: new Blob(["order"], { type: "text/csv" }),
      filename: "agentic-grc-roadmap-assess-1.csv",
    });

    render(<ReportWorkspace accessToken="test-token" />);

    const roadmap = await screen.findByRole("table", { name: "Remediation roadmap" });
    expect(within(roadmap).getByText("Quick win")).toBeInTheDocument();
    expect(
      within(roadmap).getByText("Enforce MFA for every administrator account"),
    ).toBeInTheDocument();
    expect(within(roadmap).getByText("Low (short term)")).toBeInTheDocument();
    expect(within(roadmap).getAllByText("Not set")).toHaveLength(2);

    fireEvent.click(screen.getByRole("button", { name: "Download roadmap (CSV)" }));

    expect(downloadRoadmapCsv).toHaveBeenCalledWith("org-1", "assess-1", "test-token");
    expect(await screen.findByText("Roadmap CSV downloaded.")).toBeInTheDocument();
  });

  it("JSON download failure shows alert with the 404 message and preview remains visible", async () => {
    downloadReportJson.mockRejectedValueOnce({
      status: 404,
      message: "Assessment not found.",
    });

    render(<ReportWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "Identity and access — demo assessment" });

    const jsonBtn = screen.getByRole("button", { name: "Download JSON" });
    fireEvent.click(jsonBtn);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("No report is available for this organization yet.");
    expect(
      screen.getByRole("heading", { name: "Identity and access — demo assessment" }),
    ).toBeInTheDocument();
  });
});
