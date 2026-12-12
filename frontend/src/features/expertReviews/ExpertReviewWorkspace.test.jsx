import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ExpertReviewWorkspace from "./ExpertReviewWorkspace.jsx";
import {
  listPendingReviews,
  listReviewedResults,
  getReviewEvidence,
  getReviewTrace,
  submitReviewDecision,
} from "./api.js";

vi.mock("./api.js", () => ({
  listPendingReviews: vi.fn(),
  listReviewedResults: vi.fn(),
  getReviewEvidence: vi.fn(),
  getReviewTrace: vi.fn(),
  submitReviewDecision: vi.fn(),
  verifyLinkedEvidence: vi.fn(),
  withdrawEvidenceVerification: vi.fn(),
}));

const pendingReview = {
  result_id: "result-demo-001",
  organization_id: "org-demo",
  assessment_id: "assessment-demo-001",
  control_code: "PR.AA-03",
  control_title: "Users, services, and hardware are authenticated",
  control_status: "partially_implemented",
  maturity_current: 2,
  confidence: 0.78,
  explanation: "MFA is enabled for some administrator accounts.",
  evidence_summary: "The policy and configuration evidence disagree.",
  requires_human_review: true,
};

describe("ExpertReviewWorkspace", () => {
  beforeEach(() => {
    vi.resetAllMocks();

    listPendingReviews.mockResolvedValue([pendingReview]);
    listReviewedResults.mockResolvedValue([]);

    getReviewEvidence.mockResolvedValue({
      sources: [],
      linked_documents: [],
      evidence_pending: false,
      skipped_source_count: 0,
    });

    submitReviewDecision.mockResolvedValue({
      result_id: "result-demo-001",
      outcome: "accepted",
      comment: "",
      message: "Review decision received successfully.",
    });
  });

  it("recovers from a failed queue read without submitting a review", async () => {
    listPendingReviews.mockRejectedValueOnce(
      new Error("The server is temporarily unavailable. Please try again."),
    );
    render(<ExpertReviewWorkspace accessToken="test-token" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The server is temporarily unavailable.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry loading reviews" }));
    expect(await screen.findByRole("heading", { name: "PR.AA-03" })).toBeInTheDocument();
    expect(listPendingReviews).toHaveBeenCalledTimes(2);
    expect(submitReviewDecision).not.toHaveBeenCalled();
  });

  it("loads and displays a pending AI result", async () => {
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    expect(
      await screen.findByRole("heading", {
        name: "PR.AA-03",
      }),
    ).toBeInTheDocument();

    expect(screen.getByText("Users, services, and hardware are authenticated")).toBeInTheDocument();

    expect(screen.getByText("78%")).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Proposed passages for PR.AA-03" }),
    ).toBeInTheDocument();

    expect(listPendingReviews).toHaveBeenCalledWith("test-token");
  });

  it("shows a completed decision in a read-only reviewed view", async () => {
    listPendingReviews.mockResolvedValue([]);
    listReviewedResults.mockResolvedValue([
      {
        ...pendingReview,
        outcome: "modified",
        final_status: "implemented",
        final_explanation: "The consultant confirmed the policy.",
        review_comment: "Verified the configuration.",
        reviewed_at: "2026-12-10T18:00:00Z",
      },
    ]);
    render(<ExpertReviewWorkspace accessToken="test-token" />);
    fireEvent.click(await screen.findByRole("tab", { name: "Reviewed (1)" }));
    expect(screen.getByText(/Final status:/).parentElement).toHaveTextContent("implemented");
    expect(screen.getByText(/Verified the configuration/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Accept result/i })).not.toBeInTheDocument();
  });

  it("selects a result in another assessment and submits only that result", async () => {
    const onOrganizationChange = vi.fn();
    const otherResult = {
      ...pendingReview,
      result_id: "result-other",
      assessment_id: "assessment-other",
      assessment_title: "Control Label Test",
      control_code: "PR.AA-05",
      control_title: "Access permissions",
    };
    listPendingReviews.mockResolvedValue([
      { ...pendingReview, assessment_title: "Alpha Demo" },
      otherResult,
    ]);
    render(
      <ExpertReviewWorkspace
        accessToken="test-token"
        onOrganizationChange={onOrganizationChange}
      />,
    );

    await screen.findByRole("heading", { name: "PR.AA-03" });
    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: { value: "Comment for the first result" },
    });
    expect(screen.getByRole("group", { name: "Control Label Test" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Pending result"), {
      target: { value: otherResult.result_id },
    });

    expect(screen.getByRole("heading", { name: "PR.AA-05" })).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Proposed passages for PR.AA-05" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Proposed passages for PR.AA-03" }),
    ).not.toBeInTheDocument();
    // The workspace reports its organization from an effect after the queue loads.
    await waitFor(() => expect(onOrganizationChange).toHaveBeenLastCalledWith("org-demo"));
    expect(screen.getByLabelText("Review comment")).toHaveValue("");
    expect(getReviewEvidence).toHaveBeenLastCalledWith(otherResult.result_id, "test-token");
    expect(submitReviewDecision).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    expect(
      await screen.findByRole("heading", { name: "Assessment review complete" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Control Label Test" })).toBeInTheDocument();
    expect(submitReviewDecision).toHaveBeenCalledWith(
      otherResult.result_id,
      "accepted",
      "",
      "test-token",
    );
  });

  it("opens on the active organization and lists only its pending results", async () => {
    const onOrganizationChange = vi.fn();
    const qaResult = {
      ...pendingReview,
      result_id: "result-qa",
      organization_id: "org-qa",
      organization_name: "QA Test Org",
      assessment_id: "assessment-qa",
      assessment_title: "QA regression",
      control_code: "ID.AM-01",
    };
    const aligoResult = {
      ...pendingReview,
      organization_name: "Aligo Demo",
      assessment_title: "Aligo review test",
    };
    listPendingReviews.mockResolvedValue([qaResult, aligoResult]);
    render(
      <ExpertReviewWorkspace
        accessToken="test-token"
        initialOrganizationId="org-demo"
        onOrganizationChange={onOrganizationChange}
      />,
    );

    expect(await screen.findByRole("heading", { name: "PR.AA-03" })).toBeInTheDocument();
    const organization = screen.getByLabelText("Organization");
    expect(organization).toHaveValue("org-demo");
    expect(screen.getByRole("option", { name: "Aligo Demo (1 pending)" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "QA Test Org (1 pending)" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "QA regression" })).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Pending (1)" })).toBeInTheDocument();
    // The workspace reports its organization from an effect after the queue loads.
    await waitFor(() => expect(onOrganizationChange).toHaveBeenLastCalledWith("org-demo"));

    fireEvent.change(organization, { target: { value: "org-qa" } });

    expect(screen.getByRole("heading", { name: "ID.AM-01" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "QA regression" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Aligo review test" })).not.toBeInTheDocument();
    expect(onOrganizationChange).toHaveBeenLastCalledWith("org-qa");
  });

  it("opens on an organization with pending results when none is active", async () => {
    listPendingReviews.mockResolvedValue([
      {
        ...pendingReview,
        result_id: "result-qa",
        organization_id: "org-qa",
        organization_name: "QA Test Org",
        control_code: "ID.AM-01",
      },
    ]);
    listReviewedResults.mockResolvedValue([
      {
        ...pendingReview,
        organization_name: "Aligo Demo",
        outcome: "accepted",
        review_comment: "",
        reviewed_at: "2026-12-09T15:00:00Z",
      },
    ]);
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    expect(await screen.findByRole("heading", { name: "ID.AM-01" })).toBeInTheDocument();
    expect(screen.getByLabelText("Organization")).toHaveValue("org-qa");
    expect(screen.getByRole("tab", { name: "Reviewed (0)" })).toBeInTheDocument();
  });

  it("requires a comment when rejecting a result", async () => {
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", {
      name: "PR.AA-03",
    });

    fireEvent.click(
      screen.getByRole("button", {
        name: "Reject",
      }),
    );

    expect(screen.getByRole("alert")).toHaveTextContent(
      "A review comment is required when modifying or rejecting a result.",
    );

    expect(submitReviewDecision).not.toHaveBeenCalled();
  });

  it("submits an accepted decision and clears the queue", async () => {
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", {
      name: "PR.AA-03",
    });

    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: {
        value: "  Evidence is sufficient.  ",
      },
    });

    fireEvent.click(
      screen.getByRole("button", {
        name: "Accept",
      }),
    );

    await waitFor(() => {
      expect(submitReviewDecision).toHaveBeenCalledWith(
        "result-demo-001",
        "accepted",
        "Evidence is sufficient.",
        "test-token",
      );
    });

    expect(
      await screen.findByRole("heading", {
        name: "Assessment review complete",
      }),
    ).toBeInTheDocument();

    expect(screen.getByRole("status")).toHaveTextContent("The result was successfully accepted.");
  });
  it("preserves the result and comment when submission fails", async () => {
    submitReviewDecision.mockRejectedValueOnce(new Error("Unable to submit review."));

    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });

    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: { value: "Evidence needs another check." },
    });

    fireEvent.click(screen.getByRole("button", { name: "Accept" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Unable to submit review.");

    expect(screen.getByRole("heading", { name: "PR.AA-03" })).toBeInTheDocument();

    expect(screen.getByLabelText("Review comment")).toHaveValue("Evidence needs another check.");

    expect(screen.getByRole("button", { name: "Accept" })).toBeEnabled();
  });

  it("disables the form while submitting a decision", async () => {
    let resolveSubmission;

    submitReviewDecision.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSubmission = resolve;
        }),
    );

    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });

    const acceptButton = screen.getByRole("button", { name: "Accept" });

    fireEvent.click(acceptButton);

    expect(acceptButton).toBeDisabled();
    expect(screen.getByRole("button", { name: "Edit result" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();
    expect(screen.getByLabelText("Review comment")).toBeDisabled();

    fireEvent.click(acceptButton);

    expect(submitReviewDecision).toHaveBeenCalledTimes(1);

    await act(async () => {
      resolveSubmission({
        result_id: pendingReview.result_id,
        outcome: "accepted",
        comment: "",
        message: "Review decision received successfully.",
      });
    });

    expect(screen.getByRole("heading", { name: "Assessment review complete" })).toBeInTheDocument();
  });

  it("ignores an old loading response after the token changes", async () => {
    let resolveOldRequest;

    listPendingReviews.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveOldRequest = resolve;
        }),
    );

    const newReview = {
      ...pendingReview,
      result_id: "result-new-session",
      control_code: "PR.AA-05",
    };

    listPendingReviews.mockResolvedValueOnce([newReview]);

    const { rerender } = render(<ExpertReviewWorkspace accessToken="old-token" />);

    rerender(<ExpertReviewWorkspace accessToken="new-token" />);

    expect(await screen.findByRole("heading", { name: "PR.AA-05" })).toBeInTheDocument();

    expect(listPendingReviews).toHaveBeenNthCalledWith(1, "old-token");
    expect(listPendingReviews).toHaveBeenNthCalledWith(2, "new-token");

    await act(async () => {
      resolveOldRequest([pendingReview]);
    });

    expect(screen.getByRole("heading", { name: "PR.AA-05" })).toBeInTheDocument();

    expect(screen.queryByRole("heading", { name: "PR.AA-03" })).not.toBeInTheDocument();
  });
  it("ignores an old submission response after the token changes", async () => {
    let resolveOldSubmission;

    submitReviewDecision.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveOldSubmission = resolve;
        }),
    );

    const { rerender } = render(<ExpertReviewWorkspace accessToken="old-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });

    fireEvent.click(screen.getByRole("button", { name: "Accept" }));

    expect(submitReviewDecision).toHaveBeenCalledWith(
      pendingReview.result_id,
      "accepted",
      "",
      "old-token",
    );

    listPendingReviews.mockResolvedValueOnce([
      {
        ...pendingReview,
        result_id: "result-new-session",
        control_code: "PR.AA-05",
      },
    ]);

    rerender(<ExpertReviewWorkspace accessToken="new-token" />);

    await screen.findByRole("heading", { name: "PR.AA-05" });

    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: { value: "Comment for the new session." },
    });

    await act(async () => {
      resolveOldSubmission({
        result_id: pendingReview.result_id,
        outcome: "accepted",
        comment: "",
        message: "Review decision received successfully.",
      });
    });

    expect(screen.getByRole("heading", { name: "PR.AA-05" })).toBeInTheDocument();

    expect(screen.getByLabelText("Review comment")).toHaveValue("Comment for the new session.");

    expect(screen.queryByRole("status")).not.toBeInTheDocument();

    expect(screen.getByRole("button", { name: "Accept" })).toBeEnabled();
  });
  it("opens the editor with the current result values", async () => {
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });

    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));

    expect(screen.getByLabelText("Modified status")).toHaveValue("partially_implemented");

    expect(screen.getByLabelText("Modified explanation")).toHaveValue(pendingReview.explanation);

    expect(submitReviewDecision).not.toHaveBeenCalled();
  });

  it("submits the modified result with trimmed text", async () => {
    submitReviewDecision.mockResolvedValueOnce({
      result_id: pendingReview.result_id,
      outcome: "modified",
      comment: "Corrected after checking the configuration.",
      message: "Review decision received successfully.",
    });

    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });

    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));

    fireEvent.change(screen.getByLabelText("Modified status"), {
      target: { value: "not_implemented" },
    });

    fireEvent.change(screen.getByLabelText("Modified explanation"), {
      target: { value: "  MFA is not enabled for privileged accounts.  " },
    });

    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: {
        value: "  Corrected after checking the configuration.  ",
      },
    });

    fireEvent.click(screen.getByRole("button", { name: "Submit modified result" }));

    await waitFor(() => {
      expect(submitReviewDecision).toHaveBeenCalledWith(
        pendingReview.result_id,
        "modified",
        "Corrected after checking the configuration.",
        "test-token",
        {
          control_status: "not_implemented",
          explanation: "MFA is not enabled for privileged accounts.",
        },
      );
    });

    expect(
      await screen.findByRole("heading", {
        name: "Assessment review complete",
      }),
    ).toBeInTheDocument();
  });

  it("keeps a rejected result in the queue until the consultant gives their version", async () => {
    submitReviewDecision.mockResolvedValueOnce({
      result_id: pendingReview.result_id,
      outcome: "rejected",
      comment: "The answer was misread.",
      message: "Review decision saved successfully.",
    });

    render(<ExpertReviewWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "PR.AA-03" });

    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: { value: "The answer was misread." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));

    // AGRC-264: the control stays open with only one way forward.
    expect(await screen.findByRole("heading", { name: "Rejected AI result" })).toBeInTheDocument();
    expect(screen.getByText("The answer was misread.")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Provide the consultant version");
    expect(screen.queryByRole("button", { name: "Accept" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reject" })).not.toBeInTheDocument();
    expect(screen.getByRole("option", { name: "PR.AA-03 (rejected)" })).toBeInTheDocument();

    submitReviewDecision.mockResolvedValueOnce({
      result_id: pendingReview.result_id,
      outcome: "modified",
      comment: "Consultant version.",
      message: "Review decision saved successfully.",
    });

    // The decision cooldown (1 s) keeps the actions disabled for a moment after a decision.
    const provide = screen.getByRole("button", { name: "Provide consultant version" });
    await waitFor(() => expect(provide).toBeEnabled(), { timeout: 2000 });
    fireEvent.click(provide);
    fireEvent.change(screen.getByLabelText("Modified status"), {
      target: { value: "not_implemented" },
    });
    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: { value: "Consultant version." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit consultant version" }));

    await waitFor(() => {
      expect(submitReviewDecision).toHaveBeenLastCalledWith(
        pendingReview.result_id,
        "modified",
        "Consultant version.",
        "test-token",
        {
          control_status: "not_implemented",
          explanation: pendingReview.explanation,
        },
      );
    });
    expect(
      await screen.findByRole("heading", { name: "Assessment review complete" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("The consultant version was saved.");
  });

  it("shows a result rejected earlier with only the consultant version action", async () => {
    listPendingReviews.mockResolvedValueOnce([
      { ...pendingReview, rejected: true, rejection_comment: "Misread answer." },
    ]);

    render(<ExpertReviewWorkspace accessToken="test-token" />);

    expect(await screen.findByRole("heading", { name: "Rejected AI result" })).toBeInTheDocument();
    expect(screen.getByText("Misread answer.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Provide consultant version" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit result" })).not.toBeInTheDocument();
  });

  it("requires a non-blank modified explanation", async () => {
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });

    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));

    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: { value: "The result needs correction." },
    });

    fireEvent.change(screen.getByLabelText("Modified explanation"), {
      target: { value: "   " },
    });

    fireEvent.click(screen.getByRole("button", { name: "Submit modified result" }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      "An explanation is required for a modified result.",
    );

    expect(submitReviewDecision).not.toHaveBeenCalled();
  });

  it.each([
    [
      "not_applicable",
      "Justification for not applicable",
      "A justification is required for not applicable.",
      "justification",
    ],
    [
      "not_assessed",
      "Reason for not assessed",
      "A reason is required for not assessed.",
      "not_assessed_reason",
    ],
  ])(
    "requires and submits the additional reason for %s",
    async (status, fieldLabel, errorMessage, payloadField) => {
      submitReviewDecision.mockResolvedValueOnce({
        result_id: pendingReview.result_id,
        outcome: "modified",
        comment: "Updated after review.",
        message: "Review decision received successfully.",
      });

      render(<ExpertReviewWorkspace accessToken="test-token" />);

      await screen.findByRole("heading", { name: "PR.AA-03" });

      fireEvent.click(screen.getByRole("button", { name: "Edit result" }));

      fireEvent.change(screen.getByLabelText("Modified status"), {
        target: { value: status },
      });

      fireEvent.change(screen.getByLabelText("Review comment"), {
        target: { value: "Updated after review." },
      });

      fireEvent.change(screen.getByLabelText(fieldLabel), {
        target: { value: "   " },
      });

      fireEvent.click(screen.getByRole("button", { name: "Submit modified result" }));

      expect(screen.getByRole("alert")).toHaveTextContent(errorMessage);
      expect(submitReviewDecision).not.toHaveBeenCalled();

      fireEvent.change(screen.getByLabelText(fieldLabel), {
        target: { value: "  Reason confirmed by the consultant.  " },
      });

      fireEvent.click(screen.getByRole("button", { name: "Submit modified result" }));

      await waitFor(() => {
        expect(submitReviewDecision).toHaveBeenCalledWith(
          pendingReview.result_id,
          "modified",
          "Updated after review.",
          "test-token",
          {
            control_status: status,
            explanation: pendingReview.explanation,
            [payloadField]: "Reason confirmed by the consultant.",
          },
        );
      });

      await screen.findByRole("heading", {
        name: "Assessment review complete",
      });
    },
  );

  it("preserves the edited fields when submission fails", async () => {
    submitReviewDecision.mockRejectedValueOnce(new Error("Unable to submit review."));

    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });

    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));

    fireEvent.change(screen.getByLabelText("Modified status"), {
      target: { value: "not_implemented" },
    });

    fireEvent.change(screen.getByLabelText("Modified explanation"), {
      target: { value: "No MFA configuration was found." },
    });

    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: { value: "Configuration checked." },
    });

    fireEvent.click(screen.getByRole("button", { name: "Submit modified result" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Unable to submit review.");

    expect(screen.getByLabelText("Modified status")).toHaveValue("not_implemented");

    expect(screen.getByLabelText("Modified explanation")).toHaveValue(
      "No MFA configuration was found.",
    );

    expect(screen.getByLabelText("Review comment")).toHaveValue("Configuration checked.");

    expect(screen.getByRole("button", { name: "Submit modified result" })).toBeEnabled();
  });

  it("cancels editing without submitting a decision", async () => {
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });

    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));

    fireEvent.click(screen.getByRole("button", { name: "Cancel editing" }));

    expect(screen.queryByLabelText("Modified status")).not.toBeInTheDocument();

    expect(screen.getByRole("button", { name: "Accept" })).toBeEnabled();

    expect(submitReviewDecision).not.toHaveBeenCalled();
  });

  it("shows placeholders for missing agent assessment values", async () => {
    listPendingReviews.mockResolvedValueOnce([
      {
        ...pendingReview,
        maturity_current: null,
        confidence: null,
        evidence_summary: "",
        requires_human_review: false,
      },
    ]);

    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });

    expect(screen.getAllByText("Not available")).toHaveLength(2);
    expect(screen.getByText("No evidence summary available.")).toBeInTheDocument();

    expect(screen.queryByText("0%")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Accept" })).toBeEnabled();
  });

  it("displays zero confidence as a valid value", async () => {
    listPendingReviews.mockResolvedValueOnce([
      {
        ...pendingReview,
        confidence: 0,
      },
    ]);

    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });

    expect(screen.getByText("0%")).toBeInTheDocument();
    expect(screen.queryByText("Not available")).not.toBeInTheDocument();
  });
  it("preserves editing on token refresh and submits with the latest token", async () => {
    const { rerender } = render(
      <ExpertReviewWorkspace accessToken="old-token" sessionId="user-1" />,
    );

    await screen.findByRole("heading", { name: "PR.AA-03" });
    await screen.findByText("No documents are currently linked to this control.");

    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));

    fireEvent.change(screen.getByLabelText("Modified explanation"), {
      target: { value: "Configuration checked by the consultant." },
    });

    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: { value: "Updated after checking evidence." },
    });

    rerender(<ExpertReviewWorkspace accessToken="new-token" sessionId="user-1" />);

    expect(screen.getByLabelText("Modified explanation")).toHaveValue(
      "Configuration checked by the consultant.",
    );

    expect(screen.getByLabelText("Review comment")).toHaveValue("Updated after checking evidence.");

    expect(listPendingReviews).toHaveBeenCalledTimes(1);
    expect(getReviewEvidence).toHaveBeenCalledTimes(1);

    submitReviewDecision.mockResolvedValueOnce({
      result_id: pendingReview.result_id,
      outcome: "modified",
    });

    fireEvent.click(screen.getByRole("button", { name: "Submit modified result" }));

    await waitFor(() => {
      expect(submitReviewDecision).toHaveBeenCalledWith(
        pendingReview.result_id,
        "modified",
        "Updated after checking evidence.",
        "new-token",
        {
          control_status: "partially_implemented",
          explanation: "Configuration checked by the consultant.",
        },
      );
    });

    await screen.findByRole("heading", {
      name: "Assessment review complete",
    });
  });

  it("opens the reasoning trace of the current result without losing unsaved edits", async () => {
    getReviewTrace.mockResolvedValue({
      result_id: pendingReview.result_id,
      organization_id: "org-1",
      organization_name: "Halverston Community Bank",
      assessment_id: pendingReview.assessment_id,
      assessment_title: "Q4 identity review",
      control_code: pendingReview.control_code,
      control_title: pendingReview.control_title,
      result_version: 1,
      result_author: "agent",
      result_trace_id: null,
      steps: [],
    });

    render(<ExpertReviewWorkspace accessToken="test-token" sessionId="user-1" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });
    expect(getReviewTrace).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));
    fireEvent.change(screen.getByLabelText("Modified explanation"), {
      target: { value: "Unsaved consultant wording." },
    });
    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: { value: "Checking the trace first." },
    });

    fireEvent.click(screen.getByRole("button", { name: "Show reasoning trace" }));

    expect(await screen.findByText("Halverston Community Bank")).toBeInTheDocument();
    expect(getReviewTrace).toHaveBeenCalledWith(pendingReview.result_id, "test-token");
    expect(screen.getByLabelText("Modified explanation")).toHaveValue(
      "Unsaved consultant wording.",
    );
    expect(screen.getByLabelText("Review comment")).toHaveValue("Checking the trace first.");
    expect(listPendingReviews).toHaveBeenCalledTimes(1);
  });

  it("submits the maturity levels the consultant changes", async () => {
    submitReviewDecision.mockResolvedValueOnce({
      result_id: pendingReview.result_id,
      outcome: "modified",
      comment: "Maturity set after the evidence review.",
      message: "Review decision received successfully.",
    });

    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });
    expect(screen.queryByText("Target maturity:")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));

    expect(screen.getByLabelText("Current maturity")).toHaveValue("2");
    expect(screen.getByLabelText("Target maturity")).toHaveValue("");

    fireEvent.change(screen.getByLabelText("Target maturity"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: { value: "Maturity set after the evidence review." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit modified result" }));

    await waitFor(() => {
      expect(submitReviewDecision).toHaveBeenCalledWith(
        pendingReview.result_id,
        "modified",
        "Maturity set after the evidence review.",
        "test-token",
        {
          control_status: "partially_implemented",
          explanation: pendingReview.explanation,
          maturity_target: 4,
        },
      );
    });
  });

  it("tells the reviewer when the subcategory is only partially assessed", async () => {
    listPendingReviews.mockResolvedValueOnce([
      {
        ...pendingReview,
        partial_assessment: {
          label: "Partially assessed",
          questions: ["INC-03"],
          covered: "Who must be told about a serious incident is written down (Ex2).",
          left_out: [
            "Whether the status of every ongoing incident is tracked and validated (Ex1).",
          ],
        },
      },
    ]);

    render(<ExpertReviewWorkspace accessToken="test-token" />);

    expect(await screen.findByRole("heading", { name: "Partially assessed" })).toBeInTheDocument();
    expect(screen.getByText(/rests on INC-03/)).toBeInTheDocument();
    expect(
      screen.getByText(
        "Whether the status of every ongoing incident is tracked and validated (Ex1).",
      ),
    ).toBeInTheDocument();
  });

  it("shows no partial note for a fully covered subcategory", async () => {
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });
    expect(screen.queryByRole("heading", { name: "Partially assessed" })).not.toBeInTheDocument();
  });

  it("sends the maturity levels the consultant sets while accepting", async () => {
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });
    expect(screen.getByLabelText("Accepted current maturity")).toHaveValue("");

    fireEvent.change(screen.getByLabelText("Accepted current maturity"), {
      target: { value: "3" },
    });
    fireEvent.change(screen.getByLabelText("Accepted target maturity"), {
      target: { value: "4" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));

    await waitFor(() => {
      expect(submitReviewDecision).toHaveBeenCalledWith(
        pendingReview.result_id,
        "accepted",
        "",
        "test-token",
        null,
        { maturity_current: 3, maturity_target: 4 },
      );
    });
  });

  it("sends only the accepted level the consultant chose", async () => {
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });
    fireEvent.change(screen.getByLabelText("Accepted target maturity"), {
      target: { value: "5" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));

    await waitFor(() => {
      expect(submitReviewDecision).toHaveBeenCalledWith(
        pendingReview.result_id,
        "accepted",
        "",
        "test-token",
        null,
        { maturity_target: 5 },
      );
    });
  });

  it("offers no accepted maturity for a not applicable result or while editing", async () => {
    listPendingReviews.mockResolvedValueOnce([
      { ...pendingReview, control_status: "not_applicable", maturity_current: null },
    ]);

    const { unmount } = render(<ExpertReviewWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "PR.AA-03" });
    expect(screen.queryByLabelText("Accepted current maturity")).not.toBeInTheDocument();
    unmount();

    render(<ExpertReviewWorkspace accessToken="test-token" />);
    await screen.findByRole("heading", { name: "PR.AA-03" });
    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));
    expect(screen.queryByLabelText("Accepted current maturity")).not.toBeInTheDocument();
  });

  it("hides the maturity levels for a not applicable result", async () => {
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });
    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));
    fireEvent.change(screen.getByLabelText("Modified status"), {
      target: { value: "not_applicable" },
    });

    expect(screen.queryByLabelText("Current maturity")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Target maturity")).not.toBeInTheDocument();
  });

  it("clears a saved level when the consultant chooses to derive it by rule", async () => {
    submitReviewDecision.mockResolvedValueOnce({
      result_id: pendingReview.result_id,
      outcome: "modified",
      comment: "Back to the provisional rule.",
      message: "Review decision received successfully.",
    });

    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });
    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));
    fireEvent.change(screen.getByLabelText("Current maturity"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Review comment"), {
      target: { value: "Back to the provisional rule." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit modified result" }));

    await waitFor(() => {
      expect(submitReviewDecision).toHaveBeenCalledWith(
        pendingReview.result_id,
        "modified",
        "Back to the provisional rule.",
        "test-token",
        {
          control_status: "partially_implemented",
          explanation: pendingReview.explanation,
          maturity_current: null,
        },
      );
    });
  });

  it("warns when a high level is set on a not implemented result", async () => {
    render(<ExpertReviewWorkspace accessToken="test-token" />);

    await screen.findByRole("heading", { name: "PR.AA-03" });
    fireEvent.click(screen.getByRole("button", { name: "Edit result" }));
    fireEvent.change(screen.getByLabelText("Modified status"), {
      target: { value: "not_implemented" },
    });

    expect(screen.getByRole("note")).toHaveTextContent("usually level 0 or 1");
  });
});
