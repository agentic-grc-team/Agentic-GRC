import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getPostureTrend } from "./api.js";
import PostureDashboard from "./PostureDashboard.jsx";

vi.mock("./api.js", () => ({
  getPostureTrend: vi.fn(),
}));

const maturity = {
  by_function: [
    { function: "GV", assessed: 1, average_current: 1, average_target: 3, below_target: 1 },
    { function: "PR", assessed: 2, average_current: 0.5, average_target: 3, below_target: 2 },
  ],
};

const trend = {
  points: [
    {
      assessment_id: "a-1",
      title: "First assessment",
      completed_at: "2026-06-01T10:00:00Z",
      is_current: false,
      compliance_pct: 37.5,
      average_current: 0.8,
      average_target: 3,
    },
    {
      assessment_id: "a-2",
      title: "Second assessment",
      completed_at: null,
      is_current: true,
      compliance_pct: null,
      average_current: null,
      average_target: null,
    },
  ],
};

function renderDashboard(props = {}) {
  return render(
    <PostureDashboard
      maturity={maturity}
      organizationId="org-1"
      assessmentId="a-2"
      accessToken="token"
      {...props}
    />,
  );
}

describe("PostureDashboard", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    getPostureTrend.mockResolvedValue(trend);
  });

  it("puts partial coverage beside the current score only", async () => {
    getPostureTrend.mockResolvedValueOnce({
      points: [trend.points[0], { ...trend.points[1], compliance_pct: 100 }],
    });
    renderDashboard({ summary: { finalized: 1, controls_in_scope: 3 } });
    const table = await screen.findByRole("table", { name: "Posture across assessments" });
    expect(screen.getByText(/Partial review/)).toBeInTheDocument();
    expect(within(table).getByText("100.0%")).toHaveTextContent("1 of 3 reviewed");
  });

  it("charts the per-function averages from the same numbers as its table", async () => {
    renderDashboard();

    const chart = screen.getByRole("img", { name: /Average maturity by CSF function/ });
    expect(chart).toHaveAccessibleName(
      "Average maturity by CSF function. Govern: current 1.00, target 3.00; Protect: current 0.50, target 3.00.",
    );
    const table = screen.getByRole("table", { name: "Maturity by CSF function" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("Govern11.003.001");
    expect(rows[1]).toHaveTextContent("Protect20.503.002");
    expect(screen.getByText(/not a NIST rating/)).toBeInTheDocument();
    await screen.findByRole("table", { name: "Posture across assessments" });
  });

  it("shows the trend oldest first with unavailable figures marked, never as zero", async () => {
    renderDashboard();

    const table = await screen.findByRole("table", { name: "Posture across assessments" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("First assessment2026-06-0137.5%0.803.00");
    expect(rows[1]).toHaveTextContent(
      "Second assessment (this assessment)In progressNot available——",
    );
    expect(
      screen.getByRole("img", { name: /Compliance across assessments: First assessment 37.5%/ }),
    ).toBeInTheDocument();
    expect(getPostureTrend).toHaveBeenCalledWith("org-1", "a-2", "token");
  });

  it("explains the empty cases", async () => {
    getPostureTrend.mockResolvedValue({ points: [trend.points[1]] });
    renderDashboard({ maturity: { by_function: [] } });

    expect(screen.getByText(/No assessed subcategories yet/)).toBeInTheDocument();
    expect(await screen.findByText(/No earlier completed assessment/)).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("reports a trend that cannot be loaded", async () => {
    getPostureTrend.mockRejectedValue(new Error("Assessment not found."));
    renderDashboard();

    expect(await screen.findByRole("alert")).toHaveTextContent("Assessment not found.");
    expect(screen.getByRole("table", { name: "Maturity by CSF function" })).toBeInTheDocument();
  });
});
