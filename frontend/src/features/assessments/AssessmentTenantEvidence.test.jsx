import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../../api/client.js";
import { collectTenantSnapshot, getLatestTenantChecks, listTenantSnapshots } from "./api.js";
import AssessmentTenantEvidence from "./AssessmentTenantEvidence.jsx";

vi.mock("./api.js", () => ({
  collectTenantSnapshot: vi.fn(),
  getLatestTenantChecks: vi.fn(),
  listTenantSnapshots: vi.fn(),
}));

const mfaCheck = {
  id: "check-1",
  check_id: "mfa_required",
  control_code: "PR.AA-03",
  outcome: "fail",
  summary: "No setting requires MFA for all users.",
  sources: [
    { ref: "tenant_configuration:snap-1/securityDefaults/isEnabled", excerpt: "isEnabled: false" },
  ],
};
const adminCheck = {
  id: "check-2",
  check_id: "global_admin_count",
  control_code: "PR.AA-05",
  outcome: "pass",
  summary: "3 Global Administrators, within the recommended 2 to 4.",
  sources: [],
};
const inactiveCheck = {
  id: "check-3",
  check_id: "inactive_accounts",
  control_code: "PR.AA-01",
  outcome: "not_available",
  summary: "Sign-in activity is not available.",
  sources: [],
};
const snapshot = { id: "snap-1", source: "sample", collected_at: "2026-11-29T09:30:00Z" };

function renderPanel() {
  return render(
    <AssessmentTenantEvidence
      organizationId="org-1"
      assessmentId="assess-1"
      accessToken="token-a"
      sessionId="user-a"
    />,
  );
}

function collectButton() {
  return screen.findByRole("button", { name: "Collect Microsoft 365 configuration" });
}

describe("AssessmentTenantEvidence", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    listTenantSnapshots.mockResolvedValue([snapshot]);
    getLatestTenantChecks.mockResolvedValue([mfaCheck, adminCheck, inactiveCheck]);
  });

  it("shows the newest snapshot date and each check with its setting", async () => {
    renderPanel();

    expect(
      await screen.findByText(
        "Collected 2026-11-29 09:30 UTC from Sample data (not a real tenant)",
      ),
    ).toBeInTheDocument();
    const checks = screen.getByRole("list", { name: "Microsoft 365 identity checks" });
    const items = within(checks)
      .getAllByRole("listitem")
      .filter((item) => item.parentElement === checks);
    expect(items.map((item) => item.querySelector(".assessment-control-code").textContent)).toEqual(
      ["PR.AA-01", "PR.AA-03", "PR.AA-05"],
    );
    expect(within(items[0]).getByText("Not available")).toBeInTheDocument();
    expect(within(items[1]).getByText("Fail")).toBeInTheDocument();
    expect(within(items[2]).getByText("Pass")).toBeInTheDocument();
    const settings = screen.getByRole("list", { name: "Settings behind PR.AA-03" });
    expect(settings).toHaveTextContent("tenant_configuration:snap-1/securityDefaults/isEnabled");
    expect(settings).toHaveTextContent("isEnabled: false");
    expect(listTenantSnapshots).toHaveBeenCalledWith("org-1", "assess-1", "token-a");
  });

  it("says when nothing has been collected yet", async () => {
    listTenantSnapshots.mockResolvedValue([]);
    getLatestTenantChecks.mockResolvedValue([]);
    renderPanel();

    expect(
      await screen.findByText("No configuration has been collected for this assessment."),
    ).toBeInTheDocument();
  });

  it("collects a snapshot and shows its checks", async () => {
    listTenantSnapshots.mockResolvedValue([]);
    getLatestTenantChecks.mockResolvedValue([]);
    collectTenantSnapshot.mockResolvedValue({ ...snapshot, checks: [adminCheck] });
    renderPanel();

    fireEvent.click(await collectButton());

    expect(await screen.findByText(adminCheck.summary)).toBeInTheDocument();
    expect(collectTenantSnapshot).toHaveBeenCalledWith("org-1", "assess-1", "token-a");
  });

  it("shows the reason when a collection fails and keeps the previous results", async () => {
    collectTenantSnapshot.mockRejectedValue(
      new ApiError(502, {
        detail: "Microsoft Graph refused to read /subscribedSkus (Authorization_RequestDenied).",
      }),
    );
    renderPanel();
    await screen.findByText(mfaCheck.summary);

    fireEvent.click(await collectButton());

    expect(await screen.findByRole("alert")).toHaveTextContent("Authorization_RequestDenied");
    expect(screen.getByText(mfaCheck.summary)).toBeInTheDocument();
  });

  it("shows why collection is not possible when it is turned off", async () => {
    collectTenantSnapshot.mockRejectedValue(
      new ApiError(409, {
        detail: "Microsoft 365 collection is turned off (MS365_DATA_MODE=disabled).",
      }),
    );
    renderPanel();

    fireEvent.click(await collectButton());

    expect(await screen.findByRole("alert")).toHaveTextContent("turned off");
  });

  it("offers a retry when loading fails", async () => {
    listTenantSnapshots.mockRejectedValueOnce(new ApiError(500, {}));
    renderPanel();

    fireEvent.click(
      await screen.findByRole("button", { name: "Retry loading Microsoft 365 configuration" }),
    );

    await waitFor(() => expect(listTenantSnapshots).toHaveBeenCalledTimes(2));
    expect(await screen.findByText(mfaCheck.summary)).toBeInTheDocument();
  });
});
