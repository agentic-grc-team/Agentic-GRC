import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import MaturitySection from "./MaturitySection.jsx";

const maturity = {
  disclaimer: "Maturity uses Aligo's five-level scale. NIST does not define maturity levels.",
  assessed: 1,
  not_applicable: 1,
  insufficient_information: 0,
  pending_review: 1,
  below_target: 1,
  average_current: 2,
  average_target: 3,
  controls: [
    {
      code: "GV.OC-01",
      state: "not_applicable",
      reasons: [],
    },
    {
      code: "PR.AA-03",
      state: "assessed",
      current: 2,
      current_label: "Documented",
      current_basis: "rule",
      target: 3,
      target_label: "Managed",
      target_basis: "provisional_default",
      gap: 1,
      requires_review: true,
      reasons: ["A document of the organization is about this subcategory: 2 Documented."],
    },
    {
      code: "PR.AA-05",
      state: "pending_review",
      reasons: [],
    },
  ],
};

describe("MaturitySection", () => {
  it("shows current, target and gap per subcategory, labelled as provisional", () => {
    render(<MaturitySection maturity={maturity} />);

    expect(screen.getByText(/NIST does not define maturity levels/)).toBeInTheDocument();
    expect(
      screen.getByText(/Average current 2.00, average target 3.00, 1 below target/),
    ).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Maturity by subcategory" });
    const row = within(table).getByText("PR.AA-03").closest("tr");
    expect(row).toHaveTextContent("2 Documented");
    expect(row).toHaveTextContent("3 Managed");
    expect(row).toHaveTextContent("Rule (provisional); default target; needs review");
  });

  it("gives no level to subcategories that are excluded or not final", () => {
    render(<MaturitySection maturity={maturity} />);

    const table = screen.getByRole("table", { name: "Maturity by subcategory" });
    expect(within(table).getByText("GV.OC-01").closest("tr")).toHaveTextContent("Not applicable");
    expect(within(table).getByText("PR.AA-05").closest("tr")).toHaveTextContent("Pending review");
  });

  it("says when there is nothing in scope", () => {
    render(<MaturitySection maturity={null} />);

    expect(screen.getByText("No subcategories in scope.")).toBeInTheDocument();
  });
});
