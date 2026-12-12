import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import GapList from "./GapList.jsx";

const gapList = {
  organization_id: "org-1",
  assessment_id: "assessment-1",
  generated_at: "2026-11-15T12:00:00Z",
  rules_id: "rule:risk-classification",
  rules_version: "0.1",
  rules_provisional: true,
  remediation_rules_id: "rule:remediation",
  remediation_rules_version: "0.1",
  remediation_rules_provisional: true,
  pending_controls: 1,
  gaps: [
    {
      control_code: "PR.AA-03",
      control_title: "Users are authenticated",
      control_status: "not_implemented",
      status_label: "Not implemented",
      classified: true,
      priority: "High",
      risks: [
        { name: "Unauthorized access", severity: "Extreme" },
        { name: "System compromise", severity: "Extreme" },
      ],
      reason: "Authentication of administrator accounts governs privileged access.",
      result_version: 1,
      basis: "accepted_agent_result",
      explanation: "MFA is not enforced.",
      evidence_pending: false,
      evidence: [],
      linked_evidence: [],
      evidence_absent: true,
      remediation_needs_review: false,
      remediation: {
        statement: "Authentication of privileged accounts",
        issue: "Administrator accounts that sign in with a password alone can be taken over.",
        requirement: "Every administrator account must use a second authentication factor.",
        task: "Enforce multi-factor authentication for all administrator accounts",
        task_description:
          "Identify every privileged account and enforce a second factor for all of them.",
        how_to: [
          "List every administrator account.",
          "Register a second factor.",
          "Enforce it centrally.",
        ],
        dependency: "Technology",
        time_horizon: "Short term",
        evidence_to_close: ["Conditional access policy", "Authentication methods report"],
        justification: "PR.AA-03 was assessed as not implemented (question IAM-01).",
      },
    },
    {
      control_code: "PR.AA-01",
      control_title: "Identities are managed",
      control_status: "partially_implemented",
      status_label: "Partially implemented",
      classified: false,
      priority: null,
      risks: [],
      reason: null,
      result_version: 2,
      basis: "consultant_version",
      explanation: "Leavers are disabled late.",
      evidence_pending: false,
      evidence: [
        { source_type: "interview_turn", reference: "Interview turn 4", nature: "attestation" },
      ],
      linked_evidence: [
        {
          id: "file-1",
          file_name: "leavers-procedure.pdf",
          file_type: "PDF",
          size_bytes: 2048,
          sha256: "a".repeat(64),
          uploaded_at: "2026-11-14T09:00:00Z",
          linked_at: "2026-11-14T10:00:00Z",
          added_after_review: false,
          verification: "not_verified",
          verification_label: "Not verified",
        },
      ],
      evidence_absent: false,
    },
  ],
};

function renderGapList(list = gapList) {
  return render(<GapList gapList={list} />);
}

describe("GapList", () => {
  it("lists the gaps in the order the API returns them, with their classification", async () => {
    renderGapList();

    const table = await screen.findByRole("table", { name: "Gaps by criticality" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).getByText("1")).toBeInTheDocument();
    expect(within(rows[0]).getByText("PR.AA-03")).toBeInTheDocument();
    expect(within(rows[0]).getByText("High")).toBeInTheDocument();
    expect(within(rows[0]).getByText("Unauthorized access (Extreme)")).toBeInTheDocument();
    expect(within(rows[0]).getByText("Unauthorized access (Extreme)")).toHaveClass(
      "gap-risk--extreme",
    );
    expect(within(rows[0]).getByText("System compromise (Extreme)")).toBeInTheDocument();
    expect(
      within(rows[0]).getByText(
        "Authentication of administrator accounts governs privileged access.",
      ),
    ).toBeInTheDocument();
    expect(
      within(rows[0]).getByText("Based on version 1 · accepted agent result"),
    ).toBeInTheDocument();
    expect(within(rows[1]).getByText("PR.AA-01")).toBeInTheDocument();
  });

  it("shows a risk without a severity from Aligo as pending, and a gap with no fitting risk (AGRC-202)", async () => {
    const pendingRisk = {
      ...gapList.gaps[0],
      control_code: "PR.AA-02",
      risks: [
        { name: "Unauthorized access", severity: "Extreme" },
        { name: "Lack of individual accountability", severity: null },
      ],
    };
    const noRisk = { ...gapList.gaps[0], control_code: "RC.RP-02", priority: "Medium", risks: [] };
    renderGapList({ ...gapList, gaps: [pendingRisk, noRisk] });

    const table = await screen.findByRole("table", { name: "Gaps by criticality" });
    const [pendingRow, noRiskRow] = within(table).getAllByRole("row").slice(1);
    expect(within(pendingRow).getByText("Unauthorized access (Extreme)")).toBeInTheDocument();
    expect(
      within(pendingRow).getByText("Lack of individual accountability (severity pending Aligo)"),
    ).toBeInTheDocument();
    expect(
      within(pendingRow).getByText("Lack of individual accountability (severity pending Aligo)"),
    ).toHaveClass("gap-risk--pending");
    expect(within(pendingRow).queryByText(/null/)).not.toBeInTheDocument();
    expect(within(noRiskRow).getByText("No risk from Aligo's list fits yet")).toBeInTheDocument();
  });

  it("shows a gap without a rule as not classified, without inventing a priority", async () => {
    renderGapList();

    const table = await screen.findByRole("table", { name: "Gaps by criticality" });
    const unclassified = within(table).getAllByRole("row")[2];
    expect(within(unclassified).getByText("Not classified")).toBeInTheDocument();
    expect(within(unclassified).getByText("—")).toBeInTheDocument();
    expect(
      within(unclassified).getByText("No classification rule for this control yet."),
    ).toBeInTheDocument();
    expect(within(unclassified).queryByText(/High|Critical|Medium|Low/)).not.toBeInTheDocument();
  });

  it("shows each gap's evidence, or says plainly that there is none (HU-16)", async () => {
    renderGapList();

    const table = await screen.findByRole("table", { name: "Gaps by criticality" });
    const [, withoutEvidence, withEvidence] = within(table).getAllByRole("row");
    expect(within(withoutEvidence).getByText("No evidence")).toBeInTheDocument();
    expect(within(withEvidence).getByText("leavers-procedure.pdf")).toBeInTheDocument();
    expect(within(withEvidence).getByText("PDF · Not verified")).toBeInTheDocument();
    expect(within(withEvidence).queryByText(/Added after the review/)).not.toBeInTheDocument();
    expect(within(withEvidence).getByText("Interview turn 4")).toBeInTheDocument();
    expect(within(withEvidence).queryByText("No evidence")).not.toBeInTheDocument();
  });

  it("marks a file linked after the review and does not present it as supporting evidence", async () => {
    const [first, second] = gapList.gaps;
    const lateFile = { ...second.linked_evidence[0], added_after_review: true };
    renderGapList({
      ...gapList,
      gaps: [
        first,
        { ...second, evidence: [], linked_evidence: [lateFile], evidence_absent: true },
      ],
    });

    const table = await screen.findByRole("table", { name: "Gaps by criticality" });
    const row = within(table).getAllByRole("row")[2];
    expect(within(row).getByText("No evidence at the time of the review")).toBeInTheDocument();
    expect(within(row).getByText("leavers-procedure.pdf")).toBeInTheDocument();
    expect(
      within(row).getByText("PDF · Not verified · Added after the review"),
    ).toBeInTheDocument();
  });

  it("says that the rules are provisional and how many controls have no final result yet", async () => {
    renderGapList();

    expect(
      await screen.findByText(
        "Priorities and risks follow Aligo's classification guide and are provisional until Aligo confirms them (rules 0.1).",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("1 control(s) without a final reviewed result yet are not included."),
    ).toBeInTheDocument();
  });

  it("says so when there are no gaps and hides the provisional note when the rules are confirmed", async () => {
    renderGapList({ ...gapList, gaps: [], pending_controls: 0, rules_provisional: false });

    expect(await screen.findByText("No gaps among the reviewed results.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.queryByText(/provisional/)).not.toBeInTheDocument();
    expect(screen.queryByText(/without a final reviewed result/)).not.toBeInTheDocument();
  });

  it("lists a remediation recommendation for each gap, with steps and the reason behind it (HU-18)", async () => {
    renderGapList();

    const plan = await screen.findByRole("list", { name: "Remediation recommendations" });
    const [withRecommendation, withoutRecommendation] = within(plan).getAllByRole("listitem", {
      name: (_, element) => element.parentElement === plan,
    });
    expect(within(withRecommendation).getByText("PR.AA-03")).toBeInTheDocument();
    expect(
      within(withRecommendation).getByText(
        "Recommendation: Enforce multi-factor authentication for all administrator accounts",
      ),
    ).toBeInTheDocument();
    expect(within(withRecommendation).getByText("Short term · Technology")).toBeInTheDocument();
    const steps = within(withRecommendation).getByRole("list", { name: "Steps for PR.AA-03" });
    expect(
      within(steps)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual([
      "List every administrator account.",
      "Register a second factor.",
      "Enforce it centrally.",
    ]);
    expect(
      within(withRecommendation).getByText(
        "Evidence that closes the gap: Conditional access policy; Authentication methods report",
      ),
    ).toBeInTheDocument();
    expect(
      within(withRecommendation).getByText(
        "Why: PR.AA-03 was assessed as not implemented (question IAM-01).",
      ),
    ).toBeInTheDocument();
    // The unclassified gap gets no invented recommendation.
    expect(within(withoutRecommendation).getByText("PR.AA-01")).toBeInTheDocument();
    expect(
      within(withoutRecommendation).getByText(
        /No remediation recommendation without a classification\./,
      ),
    ).toBeInTheDocument();
  });

  it("says when a classified gap has no recommendation and that recommendations are provisional", async () => {
    const [first, second] = gapList.gaps;
    renderGapList({
      ...gapList,
      gaps: [{ ...first, remediation: null, remediation_needs_review: true }, second],
    });

    expect(
      await screen.findByText(/No remediation recommendation for this control yet\./),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /Remediation recommendations are provisional templates until Aligo confirms them/,
      ),
    ).toBeInTheDocument();
  });

  it("flags only the gaps without a recommendation for human review (HU-18)", async () => {
    const [first, second] = gapList.gaps;
    renderGapList({
      ...gapList,
      gaps: [first, { ...second, remediation: null, remediation_needs_review: true }],
    });

    const plan = await screen.findByRole("list", { name: "Remediation recommendations" });
    const [withRecommendation, flagged] = plan.children;
    expect(within(flagged).getByText("Needs human review")).toBeInTheDocument();
    expect(within(withRecommendation).queryByText("Needs human review")).not.toBeInTheDocument();
  });

  it("renders nothing without a gap list", () => {
    const { container } = render(<GapList gapList={undefined} />);

    expect(container).toBeEmptyDOMElement();
  });
});

describe("GapList recommendations by risk level (AGRC-281)", () => {
  const [mfaGap, identityGap] = gapList.gaps;
  const plan = {
    rules_id: "rule:remediation-by-risk-0.1",
    provisional: true,
    cross_cutting: 1,
    without_recommendation: ["GV.OC-01"],
    levels: [
      {
        level: "Extreme",
        label: "Extreme risk",
        recommendations: [
          {
            control_code: "PR.AA-03",
            control_title: mfaGap.control_title,
            priority: "High",
            task: mfaGap.remediation.task,
            time_horizon: "Short term",
            specific_risk: mfaGap.remediation.issue,
            mitigates: mfaGap.risks,
            also_relevant_to: [],
          },
        ],
      },
      {
        level: "pending",
        label: "Risk severity pending Aligo",
        recommendations: [
          {
            control_code: "PR.AA-01",
            control_title: identityGap.control_title,
            priority: identityGap.priority,
            task: "Define and enforce an offboarding procedure",
            time_horizon: "Short term",
            specific_risk:
              "Former employees' accounts stay active and can still be used to sign in.",
            mitigates: [{ name: "Lack of individual accountability", severity: null }],
            also_relevant_to: ["PR.AA-05"],
          },
        ],
      },
    ],
  };

  it("groups the recommendations by risk level with the risks they mitigate", () => {
    render(<GapList gapList={gapList} remediationByRisk={plan} />);

    const extreme = screen.getByRole("region", { name: "Extreme risk" });
    expect(within(extreme).getByRole("heading", { name: "Extreme risk (1)" })).toBeInTheDocument();
    expect(
      within(extreme).getByText(
        "Risk category: Unauthorized access (Extreme); System compromise (Extreme)",
      ),
    ).toBeInTheDocument();
    expect(
      within(extreme).getByText(mfaGap.remediation.task, { exact: false }),
    ).toBeInTheDocument();
    expect(within(extreme).queryByText(/Cross-cutting/)).not.toBeInTheDocument();

    const pending = screen.getByRole("region", { name: "Risk severity pending Aligo" });
    expect(
      within(pending).getByText(
        "Mitigates: Former employees' accounts stay active and can still be used to sign in.",
      ),
    ).toBeInTheDocument();
    expect(
      within(pending).getByText(
        "Risk category: Lack of individual accountability (severity pending Aligo)",
      ),
    ).toBeInTheDocument();
    expect(
      within(pending).getByText("Cross-cutting: also relevant to PR.AA-05"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Without a recommendation (a consultant decides what to do): GV.OC-01."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("list", { name: "Remediation recommendations" }),
    ).not.toBeInTheDocument();
  });

  it("keeps the list per gap when there is no plan (saved runs)", () => {
    render(<GapList gapList={gapList} />);

    expect(screen.getByRole("list", { name: "Remediation recommendations" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Extreme risk" })).not.toBeInTheDocument();
  });
});

describe("GapList priority review (AGRC-276)", () => {
  const [mfaGap] = gapList.gaps;

  it("shows a priority a consultant changed or confirmed", () => {
    render(
      <GapList
        gapList={{
          ...gapList,
          gaps: [
            {
              ...mfaGap,
              priority: "Medium",
              priority_review: {
                action: "changed",
                rule_priority: "High",
                priority: "Medium",
                reason: "Only two test accounts are affected.",
                result_version: 1,
                reviewed_by: "Aligo consultant",
                reviewed_at: "2026-12-11T20:00:00Z",
              },
            },
            {
              ...gapList.gaps[1],
              priority_review: {
                action: "confirmed",
                rule_priority: gapList.gaps[1].priority,
                priority: gapList.gaps[1].priority,
                reason: null,
                result_version: 1,
                reviewed_by: "Aligo consultant",
                reviewed_at: "2026-12-11T20:00:00Z",
              },
            },
          ],
        }}
      />,
    );

    expect(screen.getByText("Changed by a consultant from High")).toBeInTheDocument();
    expect(screen.getByText("Confirmed by a consultant")).toBeInTheDocument();
    expect(screen.getByText(/the others are still provisional/)).toBeInTheDocument();
    // Without a handler (a representative, or the demo), there is nothing to edit.
    expect(screen.queryByRole("button", { name: /Review the priority/ })).not.toBeInTheDocument();
  });

  it("needs a reason to change the priority and sends only the priority and reason", async () => {
    const onReviewPriority = vi.fn().mockResolvedValue(undefined);
    render(<GapList gapList={gapList} onReviewPriority={onReviewPriority} />);

    fireEvent.click(screen.getByRole("button", { name: "Review the priority of PR.AA-03" }));
    const form = screen.getByRole("form", { name: "Review the priority of PR.AA-03" });
    fireEvent.change(within(form).getByLabelText("Priority"), { target: { value: "Low" } });
    fireEvent.click(within(form).getByRole("button", { name: "Change priority" }));

    expect(await within(form).findByRole("alert")).toHaveTextContent(
      "Write why the priority changes.",
    );
    expect(onReviewPriority).not.toHaveBeenCalled();

    fireEvent.change(within(form).getByLabelText("Reason (required)"), {
      target: { value: "  Compensating control in place.  " },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Change priority" }));

    await waitFor(() => {
      expect(onReviewPriority).toHaveBeenCalledWith(mfaGap, {
        priority: "Low",
        reason: "Compensating control in place.",
      });
    });
    await waitFor(() => {
      expect(screen.queryByRole("form", { name: /Review the priority/ })).not.toBeInTheDocument();
    });
  });

  it("confirms the rule's priority without a reason and shows a failed save", async () => {
    const onReviewPriority = vi.fn().mockRejectedValue(new Error("Assessment not found."));
    render(<GapList gapList={gapList} onReviewPriority={onReviewPriority} />);

    fireEvent.click(screen.getByRole("button", { name: "Review the priority of PR.AA-03" }));
    const form = screen.getByRole("form", { name: "Review the priority of PR.AA-03" });
    expect(within(form).getByRole("option", { name: "High (rule)" })).toBeInTheDocument();
    expect(within(form).getByText(/Confirms the rule's priority \(High\)/)).toBeInTheDocument();
    fireEvent.click(within(form).getByRole("button", { name: "Confirm priority" }));

    expect(onReviewPriority).toHaveBeenCalledWith(mfaGap, { priority: "High", reason: undefined });
    expect(await within(form).findByRole("alert")).toHaveTextContent("Assessment not found.");
  });
});
