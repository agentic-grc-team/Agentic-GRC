import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getGapAnalysisRuns, regenerateGapAnalysis } from "./api.js";
import GapRunHistory from "./GapRunHistory.jsx";

vi.mock("./api.js", () => ({
  getGapAnalysisRuns: vi.fn(),
  regenerateGapAnalysis: vi.fn(),
}));

function gapList(codes) {
  return {
    generated_at: "2026-12-01T10:00:00Z",
    rules_version: "rules-0.1",
    rules_provisional: false,
    remediation_rules_version: "remediation-0.1",
    remediation_rules_provisional: false,
    pending_controls: 0,
    gaps: codes.map((code) => ({
      control_code: code,
      control_title: `Title of ${code}`,
      control_status: "not_implemented",
      status_label: "Not implemented",
      result_version: 1,
      basis: "accepted_agent_result",
      classified: false,
      priority: null,
      risks: [],
      reason: "",
      evidence: [],
      linked_evidence: [],
      remediation: null,
    })),
  };
}

const completionRun = {
  id: "run-1",
  trigger: "completion",
  requested_by_user_id: null,
  requested_by_you: false,
  created_at: "2026-12-01T10:00:00Z",
  gap_count: 2,
  gap_list: gapList(["PR.AA-03", "GV.OC-01"]),
};

const regenerationRun = {
  id: "run-2",
  trigger: "regeneration",
  requested_by_user_id: "user-1",
  requested_by_you: true,
  created_at: "2026-12-05T15:30:00Z",
  gap_count: 1,
  gap_list: gapList(["PR.AA-03"]),
};

function renderHistory(props = {}) {
  return render(
    <GapRunHistory
      organizationId="org-1"
      assessmentId="assessment-1"
      accessToken="token"
      {...props}
    />,
  );
}

describe("GapRunHistory", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    getGapAnalysisRuns.mockResolvedValue([regenerationRun, completionRun]);
  });

  it("lists the saved runs with when, how, who and how many gaps", async () => {
    renderHistory();

    const table = await screen.findByRole("table", { name: "Saved gap analyses" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("Regenerated");
    expect(rows[0]).toHaveTextContent("You");
    expect(rows[0]).toHaveTextContent("1");
    expect(rows[1]).toHaveTextContent("Saved when the assessment was completed");
    expect(rows[1]).toHaveTextContent("2");
    expect(getGapAnalysisRuns).toHaveBeenCalledWith("org-1", "assessment-1", "token");
  });

  it("opens an earlier run read-only and closes it", async () => {
    renderHistory();

    const table = await screen.findByRole("table", { name: "Saved gap analyses" });
    const rows = within(table).getAllByRole("row").slice(1);
    fireEvent.click(within(rows[1]).getByRole("button", { name: /^Open the run saved/ }));

    expect(screen.getByText(/Read-only snapshot/)).toBeInTheDocument();
    const saved = screen.getByRole("table", { name: /^Saved run from/ });
    expect(within(saved).getByText("GV.OC-01")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Regenerate gap analysis" }),
    ).not.toBeInTheDocument();

    fireEvent.click(within(rows[1]).getByRole("button", { name: /^Close the run saved/ }));
    expect(screen.queryByText(/Read-only snapshot/)).not.toBeInTheDocument();
  });

  it("says when nothing has been saved yet", async () => {
    getGapAnalysisRuns.mockResolvedValue([]);
    renderHistory();

    expect(await screen.findByText(/No gap analysis has been saved yet/)).toBeInTheDocument();
  });

  it("lets a consultant save a new run for a completed assessment", async () => {
    const newRun = {
      ...regenerationRun,
      id: "run-3",
      created_at: "2026-12-07T09:00:00Z",
      gap_count: 0,
    };
    regenerateGapAnalysis.mockResolvedValue(newRun);
    renderHistory({ canRegenerate: true, isCompleted: true });

    await screen.findByRole("table", { name: "Saved gap analyses" });
    fireEvent.click(screen.getByRole("button", { name: "Regenerate gap analysis" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "A new gap analysis was saved with 0 gap(s).",
    );
    const rows = within(screen.getByRole("table", { name: "Saved gap analyses" }))
      .getAllByRole("row")
      .slice(1);
    expect(rows).toHaveLength(3);
    expect(regenerateGapAnalysis).toHaveBeenCalledWith("org-1", "assessment-1", "token");
  });

  it("hides regeneration until the assessment is completed or for other roles", async () => {
    const { unmount } = renderHistory({ canRegenerate: true, isCompleted: false });
    await screen.findByRole("table", { name: "Saved gap analyses" });
    expect(
      screen.queryByRole("button", { name: "Regenerate gap analysis" }),
    ).not.toBeInTheDocument();
    unmount();

    renderHistory({ canRegenerate: false, isCompleted: true });
    await screen.findByRole("table", { name: "Saved gap analyses" });
    expect(
      screen.queryByRole("button", { name: "Regenerate gap analysis" }),
    ).not.toBeInTheDocument();
  });

  it("shows a load error with a retry", async () => {
    getGapAnalysisRuns.mockRejectedValueOnce(new Error("Assessment not found."));
    renderHistory();

    expect(await screen.findByRole("alert")).toHaveTextContent("Assessment not found.");
    fireEvent.click(screen.getByRole("button", { name: "Retry saved gap analyses" }));
    expect(await screen.findByRole("table", { name: "Saved gap analyses" })).toBeInTheDocument();
  });
});
