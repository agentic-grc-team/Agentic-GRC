import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import TenantEvidenceSection from "./TenantEvidenceSection.jsx";

const tenantEvidence = {
  snapshot_id: "snap-1",
  collected_at: "2026-11-29T09:30:00Z",
  source: "sample",
  source_label: "Sample data (not a real tenant)",
  tenant_name: "Halverston Community Bank (sample)",
  checks: [
    {
      check_id: "mfa_required",
      title: "MFA is required for all users",
      control_code: "PR.AA-03",
      outcome: "fail",
      outcome_label: "Fail",
      summary: "No setting requires MFA for all users.",
      settings: [
        {
          reference: "tenant_configuration:snap-1/securityDefaults/isEnabled",
          excerpt: "isEnabled: false",
        },
      ],
    },
  ],
};

describe("TenantEvidenceSection", () => {
  it("shows each tenant result with its date and the setting it came from", () => {
    render(<TenantEvidenceSection tenantEvidence={tenantEvidence} />);

    expect(screen.getByText(/collected 2026-11-29 09:30 UTC from Sample data/)).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Microsoft 365 configuration evidence" });
    const row = within(table).getByText("PR.AA-03").closest("tr");
    expect(row).toHaveTextContent("MFA is required for all users");
    expect(row).toHaveTextContent("Fail");
    expect(within(row).getByRole("list", { name: "Settings behind PR.AA-03" })).toHaveTextContent(
      "tenant_configuration:snap-1/securityDefaults/isEnabled — isEnabled: false",
    );
  });

  it("says when no configuration was collected", () => {
    render(<TenantEvidenceSection tenantEvidence={null} />);

    expect(
      screen.getByText("No Microsoft 365 configuration has been collected."),
    ).toBeInTheDocument();
  });
});
