import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../../api/client.js";
import { getReportPreview } from "../reports/api.js";
import { listOrganizations } from "../organizations/api.js";
import {
  createAssessment,
  getAssessmentScope,
  listAssessments,
  listKnowledgeBases,
} from "./api.js";
import AssessmentWorkspace from "./AssessmentWorkspace.jsx";

vi.mock("../organizations/api.js", () => ({
  listOrganizations: vi.fn(),
}));

vi.mock("../reports/api.js", () => ({ getReportPreview: vi.fn() }));

vi.mock("./AssessmentEvidence.jsx", () => ({
  default: ({ organizationId, assessmentId }) => (
    <div data-testid="assessment-evidence">{`${organizationId}:${assessmentId}`}</div>
  ),
}));

vi.mock("./AssessmentTenantEvidence.jsx", () => ({
  default: ({ organizationId, assessmentId }) => (
    <div data-testid="assessment-tenant">{`${organizationId}:${assessmentId}`}</div>
  ),
}));

vi.mock("./api.js", () => ({
  listAssessments: vi.fn(),
  createAssessment: vi.fn(),
  getAssessmentScope: vi.fn(),
  listKnowledgeBases: vi.fn(),
}));

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  promise.catch(() => {});
  return { promise, resolve, reject };
}

const knowledgeBases = [
  {
    kb_version: "demo-0.2",
    title: "Demo: identity and access",
    is_default: true,
    is_provisional: true,
    question_count: 3,
    control_count: 3,
  },
  {
    kb_version: "csf-0.3",
    title: "NIST CSF 2.0 MVP scope",
    is_default: false,
    is_provisional: true,
    question_count: 35,
    control_count: 22,
  },
];

const organizations = [
  { id: "org-1", name: "Halverston Community Bank", role: "consultant" },
  { id: "org-2", name: "Beta Industries", role: "representative" },
];

function assessment(id, title, organizationId = "org-1") {
  return {
    id,
    organization_id: organizationId,
    title,
    framework_code: "NIST-CSF",
    framework_version: "2.0",
    kb_version: "demo-0.2",
    status: "in_progress",
    accepts_interviews: true,
    started_at: "2026-10-23T09:00:00Z",
  };
}

function scopeFor(item, organizationName = "Halverston Community Bank") {
  return {
    organization_id: item.organization_id,
    organization_name: organizationName,
    assessment: item,
    control_count: 1,
    functions: [
      {
        code: "PR",
        name: "Protect",
        categories: [
          {
            code: "PR.AA",
            name: "Identity Management, Authentication, and Access Control",
            controls: [
              { code: "PR.AA-03", title: "Users, services, and hardware are authenticated" },
            ],
          },
        ],
      },
    ],
  };
}

function renderWorkspace(props = {}) {
  return render(<AssessmentWorkspace accessToken="token-a" sessionId="user-a" {...props} />);
}

describe("AssessmentWorkspace", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    getReportPreview.mockReset();
    getReportPreview.mockResolvedValue({
      summary: {
        controls_in_scope: 2,
        coverage_pct: 50,
        pending: 1,
        compliance: {
          available: true,
          value_pct: 100,
          denominator: 1,
          implemented: 1,
          partially_implemented: 0,
          not_implemented: 0,
          excluded_not_applicable: 0,
          not_assessed: 0,
          pending: 1,
          definition: "Server-defined compliance calculation over final reviewed results only.",
        },
        status_counts: {
          implemented: 1,
          partially_implemented: 0,
          not_implemented: 0,
          not_assessed: 0,
        },
      },
      exclusions: [],
    });
    listOrganizations.mockResolvedValue(organizations);
    listKnowledgeBases.mockReset();
    listKnowledgeBases.mockResolvedValue(knowledgeBases);
    listAssessments.mockImplementation((organizationId) =>
      Promise.resolve(organizationId === "org-1" ? [assessment("assess-1", "Q3 baseline")] : []),
    );
    getAssessmentScope.mockImplementation((organizationId, assessmentId) =>
      Promise.resolve(scopeFor(assessment(assessmentId, "Q3 baseline", organizationId))),
    );
  });

  it("offers evidence for the selected assessment once its scope is shown", async () => {
    renderWorkspace();

    expect(await screen.findByTestId("assessment-evidence")).toHaveTextContent("org-1:assess-1");
  });

  it("retries a failed organization read without creating an assessment", async () => {
    listOrganizations.mockRejectedValueOnce(new ApiError(502, {}));
    renderWorkspace();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The server is temporarily unavailable.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry loading organizations" }));
    expect(await screen.findByTestId("assessment-evidence")).toHaveTextContent("org-1:assess-1");
    expect(createAssessment).not.toHaveBeenCalled();
  });

  it("retries a failed assessment list without creating an assessment", async () => {
    listAssessments.mockRejectedValueOnce(new ApiError(502, {}));
    renderWorkspace();
    fireEvent.click(await screen.findByRole("button", { name: "Retry loading assessments" }));
    expect(await screen.findByTestId("assessment-evidence")).toHaveTextContent("org-1:assess-1");
    expect(createAssessment).not.toHaveBeenCalled();
  });

  it("retries only a failed scope read", async () => {
    getAssessmentScope.mockRejectedValueOnce(new ApiError(504, {}));
    renderWorkspace();
    fireEvent.click(await screen.findByRole("button", { name: "Retry loading scope" }));
    expect(await screen.findByTestId("assessment-evidence")).toHaveTextContent("org-1:assess-1");
    expect(createAssessment).not.toHaveBeenCalled();
  });

  it("retries a failed compliance summary read", async () => {
    getReportPreview.mockRejectedValueOnce(new ApiError(502, {}));
    renderWorkspace();
    fireEvent.click(
      await screen.findByRole("button", { name: "Retry loading compliance summary" }),
    );
    await waitFor(() =>
      expect(screen.queryByText(/Could not load compliance summary/)).not.toBeInTheDocument(),
    );
    expect(getReportPreview).toHaveBeenCalledTimes(2);
    expect(createAssessment).not.toHaveBeenCalled();
  });

  it("offers Microsoft 365 collection to a consultant", async () => {
    renderWorkspace();

    expect(await screen.findByTestId("assessment-tenant")).toHaveTextContent("org-1:assess-1");
  });

  it("does not offer Microsoft 365 collection to a representative", async () => {
    listAssessments.mockResolvedValue([assessment("assess-2", "Q4 review", "org-2")]);
    renderWorkspace({ initialOrganizationId: "org-2" });

    expect(await screen.findByTestId("assessment-evidence")).toHaveTextContent("org-2:assess-2");
    expect(screen.queryByTestId("assessment-tenant")).not.toBeInTheDocument();
  });

  it("shows the scope of the first assessment of the selected organization", async () => {
    renderWorkspace();

    expect(await screen.findByRole("heading", { name: "Q3 baseline" })).toBeInTheDocument();
    expect(listAssessments).toHaveBeenCalledWith("org-1", "token-a");
    expect(getAssessmentScope).toHaveBeenCalledWith("org-1", "assess-1", "token-a");
    expect(screen.getAllByText("Halverston Community Bank").length).toBeGreaterThan(0);
    expect(screen.getByText("PR.AA-03")).toBeInTheDocument();
    expect(screen.getByText("demo-0.2")).toBeInTheDocument();
  });

  it("restores a saved assessment only when it belongs to the selected organization", async () => {
    window.sessionStorage.setItem("agrc.workspace-selection:user-a:assessments:org-1", "assess-2");
    listAssessments.mockResolvedValue([
      assessment("assess-1", "Q3 baseline"),
      assessment("assess-2", "Q4 review"),
    ]);
    renderWorkspace();
    expect(await screen.findByTestId("assessment-evidence")).toHaveTextContent("org-1:assess-2");
    expect(getAssessmentScope).toHaveBeenCalledWith("org-1", "assess-2", "token-a");
  });

  it("shows the selected assessment's compliance summary from the report preview", async () => {
    renderWorkspace();

    const summary = await screen.findByRole("heading", { name: "Compliance summary" });
    expect(summary.closest("section")).toHaveTextContent("Assessment: Q3 baseline");
    expect(summary.closest("section")).toHaveTextContent("100.0%compliance figure");
    expect(summary.closest("section")).toHaveTextContent("Review coverage: 50.0%");
    expect(summary.closest("section")).toHaveTextContent("Based on 1 of 2 controls");
    expect(summary.closest("section")).toHaveTextContent("Server-defined compliance calculation");
    expect(summary.closest("section")).toHaveTextContent("1 awaiting a final result");
    expect(summary.closest("section")).toHaveTextContent("not a compliance score");
    expect(getReportPreview).toHaveBeenCalledWith("org-1", "assess-1", "token-a");
  });

  it("shows an unavailable compliance figure when the server has no eligible final results", async () => {
    getReportPreview.mockResolvedValueOnce({
      summary: {
        controls_in_scope: 1,
        coverage_pct: 0,
        pending: 1,
        status_counts: {},
        compliance: {
          available: false,
          value_pct: null,
          denominator: 0,
          excluded_not_applicable: 0,
          not_assessed: 0,
          pending: 1,
          definition: "Server-defined compliance calculation over final reviewed results only.",
        },
      },
      exclusions: [],
    });
    renderWorkspace();

    const summary = (await screen.findByRole("heading", { name: "Compliance summary" })).closest(
      "section",
    );
    expect(summary).toHaveTextContent("Unavailable");
    expect(summary).toHaveTextContent("Based on 0 of 1 controls");
    expect(summary).not.toHaveTextContent("0.0%compliance figure");
  });

  it("shows a genuine zero compliance figure when reviewed controls are not implemented", async () => {
    getReportPreview.mockResolvedValueOnce({
      summary: {
        controls_in_scope: 1,
        coverage_pct: 100,
        pending: 0,
        status_counts: { not_implemented: 1 },
        compliance: {
          available: true,
          value_pct: 0,
          denominator: 1,
          excluded_not_applicable: 0,
          not_assessed: 0,
          pending: 0,
          definition: "Server-defined compliance calculation over final reviewed results only.",
        },
      },
      exclusions: [],
    });
    renderWorkspace();

    const summary = (await screen.findByRole("heading", { name: "Compliance summary" })).closest(
      "section",
    );
    expect(summary).toHaveTextContent("0.0%compliance figure");
    expect(summary).toHaveTextContent("Review coverage: 100.0%");
  });

  it("loads the updated backend figure when returning after a consultant changes a final result", async () => {
    const firstVisit = renderWorkspace();
    expect(
      await screen.findByText("100.0%", { selector: ".compliance-summary-figure strong" }),
    ).toBeInTheDocument();
    firstVisit.unmount();

    getReportPreview.mockResolvedValueOnce({
      summary: {
        controls_in_scope: 2,
        coverage_pct: 50,
        pending: 1,
        status_counts: { partially_implemented: 1 },
        compliance: {
          available: true,
          value_pct: 50,
          denominator: 1,
          excluded_not_applicable: 0,
          not_assessed: 0,
          pending: 1,
          definition: "Server-defined compliance calculation over final reviewed results only.",
        },
      },
      exclusions: [],
    });
    renderWorkspace();

    expect(
      await screen.findByText("50.0%", { selector: ".compliance-summary-figure strong" }),
    ).toBeInTheDocument();
    expect(getReportPreview).toHaveBeenCalledTimes(2);
  });

  it("shows the report preview error instead of a compliance figure", async () => {
    getReportPreview.mockRejectedValueOnce(new Error("Report preview unavailable"));
    renderWorkspace();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load compliance summary: Report preview unavailable",
    );
    expect(screen.queryByRole("heading", { name: "Compliance summary" })).not.toBeInTheDocument();
  });

  it("does not show a late compliance summary from another assessment", async () => {
    const oldPreview = deferred();
    getReportPreview.mockReturnValueOnce(oldPreview.promise);
    renderWorkspace();
    await screen.findByRole("heading", { name: "Q3 baseline" });

    // Changing organizations loads a fresh list and selects its assessment.
    listAssessments.mockImplementation((orgId) =>
      Promise.resolve(
        orgId === "org-2"
          ? [assessment("assess-2", "Q4 review", "org-2")]
          : [assessment("assess-1", "Q3 baseline")],
      ),
    );
    fireEvent.change(screen.getByRole("combobox", { name: "Organization" }), {
      target: { value: "org-2" },
    });
    await waitFor(() =>
      expect(getReportPreview).toHaveBeenCalledWith("org-2", "assess-2", "token-a"),
    );
    await screen.findByRole("heading", { name: "Compliance summary" });
    await act(async () => {
      oldPreview.resolve({ summary: { coverage_pct: 99, status_counts: {} }, exclusions: [] });
    });
    expect(screen.queryByText("99.0%")).not.toBeInTheDocument();
  });

  it("starts with the organization chosen in another screen", async () => {
    renderWorkspace({ initialOrganizationId: "org-2" });

    expect(
      await screen.findByText("This organization has no assessments yet."),
    ).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Organization" })).toHaveValue("org-2");
    expect(listAssessments).toHaveBeenCalledWith("org-2", "token-a");
  });

  it("shows the empty state when no returned assessment belongs to the selected organization", async () => {
    listAssessments.mockResolvedValue([assessment("assess-1", "Q3 baseline", "org-1")]);

    renderWorkspace({ initialOrganizationId: "org-2" });

    expect(
      await screen.findByText("This organization has no assessments yet."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Assessment" })).not.toBeInTheDocument();
  });

  it("starts loading the remembered organization immediately but waits for membership before showing results", async () => {
    const membership = deferred();
    listOrganizations.mockReturnValue(membership.promise);
    listAssessments.mockResolvedValue([assessment("assess-2", "Private", "org-2")]);
    getAssessmentScope.mockResolvedValue(
      scopeFor(assessment("assess-2", "Private", "org-2"), "Beta Industries"),
    );
    renderWorkspace({ initialOrganizationId: "org-2" });

    expect(listAssessments).toHaveBeenCalledWith("org-2", "token-a");
    await waitFor(() =>
      expect(getAssessmentScope).toHaveBeenCalledWith("org-2", "assess-2", "token-a"),
    );
    expect(screen.queryByRole("heading", { name: "Private" })).not.toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Assessment" })).not.toBeInTheDocument();

    await act(async () => membership.resolve(organizations));
    expect(await screen.findByRole("heading", { name: "Private" })).toBeInTheDocument();
  });

  it("never displays a remembered organization's data if membership is no longer present", async () => {
    const membership = deferred();
    listOrganizations.mockReturnValue(membership.promise);
    listAssessments.mockImplementation((organizationId) =>
      Promise.resolve(
        organizationId === "org-2"
          ? [assessment("assess-2", "Private", "org-2")]
          : [assessment("assess-1", "Q3 baseline")],
      ),
    );
    getAssessmentScope.mockImplementation((organizationId, assessmentId) =>
      Promise.resolve(
        scopeFor(
          assessment(
            assessmentId,
            organizationId === "org-2" ? "Private" : "Q3 baseline",
            organizationId,
          ),
        ),
      ),
    );
    renderWorkspace({ initialOrganizationId: "org-2" });
    await waitFor(() => expect(getAssessmentScope).toHaveBeenCalled());

    await act(async () => membership.resolve([organizations[0]]));
    await screen.findByRole("heading", { name: "Q3 baseline" });
    expect(screen.queryByRole("heading", { name: "Private" })).not.toBeInTheDocument();
  });

  it("does not flash an access error from a remembered organization before membership is confirmed", async () => {
    const membership = deferred();
    listOrganizations.mockReturnValue(membership.promise);
    listAssessments.mockImplementation((organizationId) =>
      organizationId === "org-2"
        ? Promise.reject(new ApiError(404, { detail: "Not found" }))
        : Promise.resolve([assessment("assess-1", "Q3 baseline")]),
    );

    renderWorkspace({ initialOrganizationId: "org-2" });
    await waitFor(() => expect(listAssessments).toHaveBeenCalledWith("org-2", "token-a"));
    await act(async () => {});
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    await act(async () => membership.resolve([organizations[0]]));
    expect(await screen.findByRole("heading", { name: "Q3 baseline" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("reports the selected organization to the app", async () => {
    const onOrganizationChange = vi.fn();
    renderWorkspace({ onOrganizationChange });

    await screen.findByRole("heading", { name: "Q3 baseline" });
    fireEvent.change(screen.getByRole("combobox", { name: "Organization" }), {
      target: { value: "org-2" },
    });

    await waitFor(() => expect(onOrganizationChange).toHaveBeenLastCalledWith("org-2"));
  });

  it("lets a consultant create an assessment and then shows its scope", async () => {
    const created = assessment("assess-2", "Q4 identity review");
    createAssessment.mockResolvedValue(created);
    renderWorkspace();
    await screen.findByRole("heading", { name: "Q3 baseline" });
    listAssessments.mockResolvedValue([created, assessment("assess-1", "Q3 baseline")]);
    getAssessmentScope.mockResolvedValue(scopeFor(created));
    await screen.findByRole("combobox", { name: "Knowledge base" });

    fireEvent.change(screen.getByRole("textbox", { name: "New assessment title" }), {
      target: { value: "  Q4 identity review  " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create assessment" }));

    expect(await screen.findByRole("heading", { name: "Q4 identity review" })).toBeInTheDocument();
    expect(createAssessment).toHaveBeenCalledWith(
      "org-1",
      "Q4 identity review",
      "demo-0.2",
      "token-a",
    );
    expect(getAssessmentScope).toHaveBeenLastCalledWith("org-1", "assess-2", "token-a");
    expect(screen.getByRole("combobox", { name: "Assessment" })).toHaveValue("assess-2");
    expect(screen.getByText(/"Q4 identity review" was created/)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "New assessment title" })).toHaveValue("");

    getAssessmentScope.mockResolvedValue(scopeFor(assessment("assess-1", "Q3 baseline")));
    fireEvent.change(screen.getByRole("combobox", { name: "Assessment" }), {
      target: { value: "assess-1" },
    });

    expect(await screen.findByRole("heading", { name: "Q3 baseline" })).toBeInTheDocument();
    expect(screen.queryByText(/was created/)).not.toBeInTheDocument();
  });

  it("starts a new assessment with the server's default knowledge base selected", async () => {
    renderWorkspace();

    const select = await screen.findByRole("combobox", { name: "Knowledge base" });
    expect(select).toHaveValue("demo-0.2");
    expect(
      within(select)
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toEqual([
      "Demo: identity and access · 3 controls · provisional",
      "NIST CSF 2.0 MVP scope · 22 controls · provisional",
    ]);
    expect(listKnowledgeBases).toHaveBeenCalledWith("token-a");
  });

  it("selects the server's default knowledge base wherever it is in the list", async () => {
    listKnowledgeBases.mockResolvedValue([
      { ...knowledgeBases[0], is_default: false },
      { ...knowledgeBases[1], is_default: true },
    ]);
    renderWorkspace();

    expect(await screen.findByRole("combobox", { name: "Knowledge base" })).toHaveValue("csf-0.3");
  });

  it("shows the whole label of the chosen knowledge base on hover, where the field cuts it", async () => {
    renderWorkspace();

    const select = await screen.findByRole("combobox", { name: "Knowledge base" });
    expect(select).toHaveAttribute("title", "Demo: identity and access · 3 controls · provisional");

    fireEvent.change(select, { target: { value: "csf-0.3" } });

    expect(select).toHaveAttribute("title", "NIST CSF 2.0 MVP scope · 22 controls · provisional");
    expect(select.closest("label")).toHaveClass("assessment-kb-field");
  });

  it("creates the assessment with the knowledge base the consultant chose", async () => {
    createAssessment.mockResolvedValue({
      ...assessment("assess-2", "MVP review"),
      kb_version: "csf-0.3",
    });
    renderWorkspace();
    fireEvent.change(await screen.findByRole("combobox", { name: "Knowledge base" }), {
      target: { value: "csf-0.3" },
    });

    fireEvent.change(screen.getByRole("textbox", { name: "New assessment title" }), {
      target: { value: "MVP review" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create assessment" }));

    expect(await screen.findByText(/"MVP review" was created/)).toBeInTheDocument();
    expect(createAssessment).toHaveBeenCalledWith("org-1", "MVP review", "csf-0.3", "token-a");
    // The choice stays for the next assessment.
    expect(screen.getByRole("combobox", { name: "Knowledge base" })).toHaveValue("csf-0.3");
  });

  it("offers no choice when only one knowledge base is available", async () => {
    listKnowledgeBases.mockResolvedValue([knowledgeBases[0]]);
    createAssessment.mockResolvedValue(assessment("assess-2", "Q4"));
    renderWorkspace();
    await screen.findByRole("heading", { name: "Q3 baseline" });
    await waitFor(() => expect(listKnowledgeBases).toHaveBeenCalled());

    fireEvent.change(screen.getByRole("textbox", { name: "New assessment title" }), {
      target: { value: "Q4" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create assessment" }));

    expect(await screen.findByText(/"Q4" was created/)).toBeInTheDocument();
    expect(createAssessment).toHaveBeenCalledWith("org-1", "Q4", "demo-0.2", "token-a");
    expect(screen.queryByRole("combobox", { name: "Knowledge base" })).not.toBeInTheDocument();
  });

  it("still creates an assessment with the server's default when the knowledge bases cannot be loaded", async () => {
    listKnowledgeBases.mockRejectedValue(
      new ApiError(503, { detail: "The assessment knowledge bases are unavailable." }),
    );
    createAssessment.mockResolvedValue(assessment("assess-2", "Q4"));
    renderWorkspace();
    await screen.findByRole("heading", { name: "Q3 baseline" });
    await waitFor(() => expect(listKnowledgeBases).toHaveBeenCalled());

    fireEvent.change(screen.getByRole("textbox", { name: "New assessment title" }), {
      target: { value: "Q4" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create assessment" }));

    expect(await screen.findByText(/"Q4" was created/)).toBeInTheDocument();
    expect(createAssessment).toHaveBeenCalledWith("org-1", "Q4", undefined, "token-a");
    expect(screen.queryByRole("combobox", { name: "Knowledge base" })).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("does not submit a blank title", async () => {
    renderWorkspace();
    await screen.findByRole("heading", { name: "Q3 baseline" });

    fireEvent.change(screen.getByRole("textbox", { name: "New assessment title" }), {
      target: { value: "   " },
    });

    expect(screen.getByRole("button", { name: "Create assessment" })).toBeDisabled();
    fireEvent.submit(screen.getByRole("button", { name: "Create assessment" }).closest("form"));
    expect(createAssessment).not.toHaveBeenCalled();
  });

  it("shows the backend message when creating fails", async () => {
    createAssessment.mockRejectedValue(
      new ApiError(403, { detail: "Only administrators and consultants can start an assessment." }),
    );
    renderWorkspace();
    await screen.findByRole("heading", { name: "Q3 baseline" });

    fireEvent.change(screen.getByRole("textbox", { name: "New assessment title" }), {
      target: { value: "Q4" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create assessment" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Only administrators and consultants can start an assessment.",
    );
  });

  it("shows a readable validation message", async () => {
    createAssessment.mockRejectedValue(
      new ApiError(422, { detail: [{ msg: "Value error, This field cannot be blank." }] }),
    );
    renderWorkspace();
    await screen.findByRole("heading", { name: "Q3 baseline" });

    fireEvent.change(screen.getByRole("textbox", { name: "New assessment title" }), {
      target: { value: "Q4" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create assessment" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("This field cannot be blank.");
  });

  it("lets a representative see the scope but not create an assessment", async () => {
    listAssessments.mockResolvedValue([assessment("assess-9", "Existing", "org-2")]);
    getAssessmentScope.mockResolvedValue(
      scopeFor(assessment("assess-9", "Existing", "org-2"), "Beta Industries"),
    );
    renderWorkspace({ initialOrganizationId: "org-2" });

    expect(await screen.findByRole("heading", { name: "Existing" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "New assessment title" })).not.toBeInTheDocument();
    expect(listKnowledgeBases).not.toHaveBeenCalled();
    expect(
      screen.getByText(/An administrator or consultant creates assessments/),
    ).toBeInTheDocument();
  });

  it("lets a platform administrator create in any listed organization", async () => {
    renderWorkspace({ isPlatformAdmin: true, initialOrganizationId: "org-2" });

    await screen.findByText("This organization has no assessments yet.");
    expect(screen.getByRole("textbox", { name: "New assessment title" })).toBeInTheDocument();
  });

  it("shows an access message and no scope when the assessment is not available", async () => {
    getAssessmentScope.mockRejectedValue(new ApiError(404, { detail: "Organization not found." }));
    renderWorkspace();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This assessment was not found, or you do not have access to it.",
    );
    expect(screen.queryByText("PR.AA-03")).not.toBeInTheDocument();
  });

  it("explains when the user has no organization", async () => {
    listOrganizations.mockResolvedValue([]);
    renderWorkspace();

    expect(
      await screen.findByText(/You are not a member of any organization yet/),
    ).toBeInTheDocument();
    expect(listAssessments).not.toHaveBeenCalled();
  });

  it("ignores a late assessment list from the previously selected organization", async () => {
    const slowFirstList = deferred();
    listAssessments.mockImplementation((organizationId) =>
      organizationId === "org-1"
        ? slowFirstList.promise
        : Promise.resolve([assessment("assess-b", "Beta review", "org-2")]),
    );
    getAssessmentScope.mockImplementation((organizationId, assessmentId) =>
      Promise.resolve(
        scopeFor(assessment(assessmentId, "Beta review", organizationId), "Beta Industries"),
      ),
    );
    renderWorkspace();
    await waitFor(() => expect(listAssessments).toHaveBeenCalledWith("org-1", "token-a"));

    fireEvent.change(screen.getByRole("combobox", { name: "Organization" }), {
      target: { value: "org-2" },
    });
    expect(await screen.findByRole("heading", { name: "Beta review" })).toBeInTheDocument();

    await act(async () => {
      slowFirstList.resolve([assessment("assess-1", "Q3 baseline")]);
    });

    expect(screen.getByRole("heading", { name: "Beta review" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Assessment" })).toHaveValue("assess-b");
    expect(getAssessmentScope).not.toHaveBeenCalledWith("org-1", "assess-1", "token-a");
  });

  it("ignores a create that finishes after switching organization", async () => {
    const slowCreate = deferred();
    createAssessment.mockReturnValue(slowCreate.promise);
    renderWorkspace();
    await screen.findByRole("heading", { name: "Q3 baseline" });

    fireEvent.change(screen.getByRole("textbox", { name: "New assessment title" }), {
      target: { value: "Q4" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create assessment" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Organization" }), {
      target: { value: "org-2" },
    });
    expect(
      await screen.findByText("This organization has no assessments yet."),
    ).toBeInTheDocument();
    const listCalls = listAssessments.mock.calls.length;

    await act(async () => {
      slowCreate.resolve(assessment("assess-2", "Q4"));
    });

    expect(screen.queryByText(/was created/)).not.toBeInTheDocument();
    expect(listAssessments.mock.calls.length).toBe(listCalls);
    expect(screen.getByRole("combobox", { name: "Organization" })).toHaveValue("org-2");
  });

  it("ignores a create error that arrives after switching organization", async () => {
    const slowCreate = deferred();
    createAssessment.mockReturnValue(slowCreate.promise);
    renderWorkspace();
    await screen.findByRole("heading", { name: "Q3 baseline" });

    fireEvent.change(screen.getByRole("textbox", { name: "New assessment title" }), {
      target: { value: "Q4" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create assessment" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Organization" }), {
      target: { value: "org-2" },
    });
    await screen.findByText("This organization has no assessments yet.");

    await act(async () => {
      slowCreate.reject(
        new ApiError(403, {
          detail: "Only administrators and consultants can start an assessment.",
        }),
      );
    });

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("uses the refreshed token without reloading the screen", async () => {
    const { rerender } = renderWorkspace();
    await screen.findByRole("heading", { name: "Q3 baseline" });
    const callsBefore = listAssessments.mock.calls.length;

    await screen.findByRole("combobox", { name: "Knowledge base" });
    rerender(<AssessmentWorkspace accessToken="token-b" sessionId="user-a" />);
    createAssessment.mockResolvedValue(assessment("assess-2", "After refresh"));
    fireEvent.change(screen.getByRole("textbox", { name: "New assessment title" }), {
      target: { value: "After refresh" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create assessment" }));

    await waitFor(() =>
      expect(createAssessment).toHaveBeenCalledWith(
        "org-1",
        "After refresh",
        "demo-0.2",
        "token-b",
      ),
    );
    await waitFor(() => expect(listAssessments.mock.calls.length).toBe(callsBefore + 1));
    expect(listAssessments).toHaveBeenLastCalledWith("org-1", "token-b");
    expect(listOrganizations).toHaveBeenCalledTimes(1);
  });

  it("opens the interview of the selected assessment that is in progress", async () => {
    const onStartInterview = vi.fn();
    renderWorkspace({ onStartInterview });
    await screen.findByRole("heading", { name: "Q3 baseline" });

    fireEvent.click(screen.getByRole("button", { name: /Go to interview/ }));

    expect(onStartInterview).toHaveBeenCalledWith("org-1", "assess-1");
  });

  it("still offers the interview while results await review", async () => {
    listAssessments.mockResolvedValue([
      {
        ...assessment("assess-1", "Q3 baseline"),
        status: "awaiting_review",
        accepts_interviews: true,
      },
    ]);
    renderWorkspace({ onStartInterview: vi.fn() });
    await screen.findByRole("heading", { name: "Q3 baseline" });

    expect(screen.getByRole("button", { name: /Go to interview/ })).toBeInTheDocument();
  });

  it("offers no interview for a completed assessment", async () => {
    listAssessments.mockResolvedValue([
      { ...assessment("assess-1", "Q3 baseline"), status: "completed", accepts_interviews: false },
    ]);
    renderWorkspace({ onStartInterview: vi.fn() });
    await screen.findByRole("heading", { name: "Q3 baseline" });

    expect(screen.queryByRole("button", { name: /Go to interview/ })).not.toBeInTheDocument();
  });

  it("shows no interview button when the app does not provide one", async () => {
    renderWorkspace();
    await screen.findByRole("heading", { name: "Q3 baseline" });

    expect(screen.queryByRole("button", { name: /Go to interview/ })).not.toBeInTheDocument();
  });
});
