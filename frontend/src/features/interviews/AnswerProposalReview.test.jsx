import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../../api/client.js";
import { decideAnswerProposal, generateAnswerProposals, listAnswerProposals } from "./api.js";
import AnswerProposalReview from "./AnswerProposalReview.jsx";

vi.mock("./api.js", () => ({
  generateAnswerProposals: vi.fn(),
  listAnswerProposals: vi.fn(),
  decideAnswerProposal: vi.fn(),
}));

function proposal(overrides = {}) {
  return {
    id: "proposal-1",
    assessment_control_id: "control-1",
    control_code: "PR.AA-03",
    control_title: "Authentication",
    file_name: "access-policy.pdf",
    locator: { page: 4, section: "Access control" },
    excerpt: "All administrator accounts must use multi-factor authentication.",
    proposed_text: "The policy requires MFA for administrator accounts.",
    evidence_nature: "intent",
    verification: "not_verified",
    state: "proposed",
    final_text: null,
    ...overrides,
  };
}

function renderReview(onBlockingChange = vi.fn()) {
  render(
    <AnswerProposalReview
      organizationId="org-1"
      assessmentId="assessment-1"
      accessToken="token-a"
      sessionId="user-session-1"
      onBlockingChange={onBlockingChange}
    />,
  );
  return onBlockingChange;
}

describe("AnswerProposalReview", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    window.sessionStorage.clear();
    generateAnswerProposals.mockResolvedValue([proposal()]);
  });

  it("shows the proposed answer, target control and unverified source before allowing progress", async () => {
    const blocking = renderReview();

    expect(
      await screen.findByText("The policy requires MFA for administrator accounts."),
    ).toBeInTheDocument();
    expect(screen.getByText(/PR.AA-03/)).toHaveTextContent("Authentication");
    expect(screen.getByText("Document-derived proposal")).toBeInTheDocument();
    expect(screen.getByText("Unverified")).toBeInTheDocument();
    expect(screen.getByText("Awaiting your decision")).toHaveClass("answer-proposal-tag--proposed");
    expect(screen.getByText(/access-policy.pdf · page 4/)).toBeInTheDocument();
    expect(blocking).toHaveBeenLastCalledWith(true);
  });

  it("confirms only the selected proposal and unblocks the interview", async () => {
    decideAnswerProposal.mockResolvedValue(
      proposal({
        state: "confirmed",
        final_text: "The policy requires MFA for administrator accounts.",
      }),
    );
    const blocking = renderReview();
    await screen.findByRole("button", { name: "Confirm suggestion" });

    fireEvent.click(screen.getByRole("button", { name: "Confirm suggestion" }));

    expect(await screen.findByText(/Approved answer:/)).toHaveTextContent(
      "The policy requires MFA for administrator accounts.",
    );
    expect(screen.getByText("Confirmed")).toHaveClass("answer-proposal-tag--confirmed");
    expect(decideAnswerProposal).toHaveBeenCalledWith(
      "org-1",
      "assessment-1",
      "proposal-1",
      { action: "confirm" },
      "token-a",
    );
    expect(blocking).toHaveBeenLastCalledWith(false);
  });

  it("submits the representative's corrected text instead of the proposal", async () => {
    decideAnswerProposal.mockResolvedValue(
      proposal({ state: "corrected", final_text: "Only cloud administrators use MFA." }),
    );
    renderReview();
    await screen.findByRole("button", { name: "Edit and confirm" });
    fireEvent.click(screen.getByRole("button", { name: "Edit and confirm" }));
    const correction = screen.getByLabelText("Corrected answer");
    fireEvent.change(correction, { target: { value: "  Only cloud administrators use MFA.  " } });

    fireEvent.click(screen.getByRole("button", { name: "Save corrected answer" }));

    await screen.findByText(/Approved answer:/);
    expect(screen.getByText("Corrected and confirmed")).toHaveClass(
      "answer-proposal-tag--corrected",
    );
    expect(decideAnswerProposal).toHaveBeenCalledWith(
      "org-1",
      "assessment-1",
      "proposal-1",
      { action: "correct", text: "Only cloud administrators use MFA." },
      "token-a",
    );
  });

  it("rejects a suggestion without attributing an answer", async () => {
    decideAnswerProposal.mockResolvedValue(proposal({ state: "rejected" }));
    const blocking = renderReview();
    await screen.findByRole("button", { name: "Reject suggestion" });

    fireEvent.click(screen.getByRole("button", { name: "Reject suggestion" }));

    expect(await screen.findByText("Rejected")).toBeInTheDocument();
    expect(screen.getByText("Rejected")).toHaveClass("answer-proposal-tag--rejected");
    expect(screen.queryByText(/Approved answer:/)).not.toBeInTheDocument();
    expect(blocking).toHaveBeenLastCalledWith(false);
  });

  it("refreshes sibling proposals that the backend supersedes after confirmation", async () => {
    const sibling = proposal({ id: "proposal-2", file_name: "second-policy.pdf" });
    generateAnswerProposals.mockResolvedValue([proposal(), sibling]);
    const confirmed = proposal({ state: "confirmed", final_text: proposal().proposed_text });
    decideAnswerProposal.mockResolvedValue(confirmed);
    listAnswerProposals.mockResolvedValue([
      confirmed,
      proposal({ id: "proposal-2", file_name: "second-policy.pdf", state: "superseded" }),
    ]);
    const blocking = renderReview();
    const confirmButtons = await screen.findAllByRole("button", { name: "Confirm suggestion" });

    fireEvent.click(confirmButtons[0]);

    await waitFor(() => expect(blocking).toHaveBeenLastCalledWith(false));
    expect(listAnswerProposals).toHaveBeenCalledWith("org-1", "assessment-1", "token-a");
    expect(screen.queryByText("second-policy.pdf", { exact: false })).not.toBeInTheDocument();
  });

  it("shows a 409 detail and keeps an open proposal undecided", async () => {
    decideAnswerProposal.mockRejectedValue(
      new ApiError(409, {
        detail: "The interview has already reached this control, or it already has an answer.",
      }),
    );
    const blocking = renderReview();
    await screen.findByRole("button", { name: "Confirm suggestion" });

    fireEvent.click(screen.getByRole("button", { name: "Confirm suggestion" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The interview has already reached this control",
    );
    expect(screen.getByText("Awaiting your decision")).toBeInTheDocument();
    expect(blocking).toHaveBeenLastCalledWith(true);
  });

  it("keeps the interview blocked when proposal state cannot be loaded", async () => {
    generateAnswerProposals.mockRejectedValue(
      new ApiError(503, { detail: "The assessment knowledge base is unavailable." }),
    );
    const blocking = renderReview();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The assessment knowledge base is unavailable.",
    );
    expect(
      screen.getByRole("button", { name: "Try loading suggestions again" }),
    ).toBeInTheDocument();
    await waitFor(() => expect(blocking).toHaveBeenLastCalledWith(true));
  });

  it.each(["Confirm suggestion", "Reject suggestion"])(
    "regenerates stale suggestions after a 409 from %s and preserves the message",
    async (buttonName) => {
      generateAnswerProposals
        .mockResolvedValueOnce([proposal()])
        .mockResolvedValueOnce([proposal({ state: "superseded" })]);
      decideAnswerProposal.mockRejectedValue(
        new ApiError(409, { detail: "This suggestion is no longer actionable." }),
      );
      const blocking = renderReview();
      fireEvent.click(await screen.findByRole("button", { name: buttonName }));

      await waitFor(() => expect(generateAnswerProposals).toHaveBeenCalledTimes(2));
      await waitFor(() => expect(blocking).toHaveBeenLastCalledWith(false));
      expect(screen.getByRole("alert")).toHaveTextContent(
        "This suggestion is no longer actionable.",
      );
      expect(screen.queryByText("Awaiting your decision")).not.toBeInTheDocument();
      expect(listAnswerProposals).not.toHaveBeenCalled();
    },
  );

  it("offers retry and explicit continuation when conflict recovery also fails", async () => {
    generateAnswerProposals
      .mockResolvedValueOnce([proposal()])
      .mockRejectedValueOnce(new ApiError(503, { detail: "Service unavailable." }));
    decideAnswerProposal.mockRejectedValue(new ApiError(409, { detail: "Already decided." }));
    const blocking = renderReview();
    fireEvent.click(await screen.findByRole("button", { name: "Confirm suggestion" }));

    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Refresh failed:"));
    expect(blocking).toHaveBeenLastCalledWith(true);
    expect(screen.getByRole("button", { name: "Try loading suggestions again" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Continue without suggestions" }));

    expect(blocking).toHaveBeenLastCalledWith(false);
    expect(screen.queryByRole("button", { name: "Confirm suggestion" })).not.toBeInTheDocument();
    expect(decideAnswerProposal).toHaveBeenCalledTimes(1);
  });

  it("retries generation after a failure without deciding any proposal", async () => {
    generateAnswerProposals
      .mockRejectedValueOnce(new ApiError(503, { detail: "Temporarily unavailable." }))
      .mockResolvedValueOnce([proposal()]);
    const blocking = renderReview();

    fireEvent.click(await screen.findByRole("button", { name: "Try loading suggestions again" }));

    expect(await screen.findByRole("button", { name: "Confirm suggestion" })).toBeEnabled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(blocking).toHaveBeenLastCalledWith(true);
    expect(decideAnswerProposal).not.toHaveBeenCalled();
  });

  it("recovers a committed decision after the response is lost", async () => {
    decideAnswerProposal.mockRejectedValue(new Error("Network unavailable"));
    listAnswerProposals.mockResolvedValue([
      proposal({ state: "confirmed", final_text: proposal().proposed_text }),
    ]);
    const blocking = renderReview();
    fireEvent.click(await screen.findByRole("button", { name: "Confirm suggestion" }));
    expect(await screen.findByText("Suggestion confirmed.")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(blocking).toHaveBeenLastCalledWith(false);
    expect(decideAnswerProposal).toHaveBeenCalledTimes(1);
  });

  it("does not report success when a lost confirmation resolves to a different decision", async () => {
    decideAnswerProposal.mockRejectedValue(new Error("Network unavailable"));
    listAnswerProposals.mockResolvedValue([proposal({ state: "rejected" })]);
    const blocking = renderReview();
    fireEvent.click(await screen.findByRole("button", { name: "Confirm suggestion" }));

    await screen.findByText("Rejected");
    expect(screen.getByRole("alert")).toHaveTextContent("Network unavailable");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(blocking).toHaveBeenLastCalledWith(false);
  });

  it("does not report a recovered correction when the saved text is different", async () => {
    decideAnswerProposal.mockRejectedValue(new Error("Network unavailable"));
    listAnswerProposals.mockResolvedValue([
      proposal({ state: "corrected", final_text: "Another representative's correction" }),
    ]);
    renderReview();
    fireEvent.click(await screen.findByRole("button", { name: "Edit and confirm" }));
    fireEvent.change(screen.getByLabelText("Corrected answer"), { target: { value: "My draft" } });
    fireEvent.click(screen.getByRole("button", { name: "Save corrected answer" }));

    expect(await screen.findByText(/Approved answer:/)).toHaveTextContent(
      "Another representative's correction",
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Network unavailable");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it.each([
    ["another proposal", { id: "proposal-2", state: "confirmed" }],
    ["an unexpected state", { state: "rejected" }],
  ])("reconciles an unverified decision response for %s", async (_, overrides) => {
    decideAnswerProposal.mockResolvedValue(proposal(overrides));
    listAnswerProposals.mockResolvedValue([proposal()]);
    const blocking = renderReview();
    fireEvent.click(await screen.findByRole("button", { name: "Confirm suggestion" }));

    await waitFor(() => expect(listAnswerProposals).toHaveBeenCalledTimes(1));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "The decision response could not be verified.",
    );
    expect(screen.getByRole("button", { name: "Confirm suggestion" })).toBeEnabled();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(blocking).toHaveBeenLastCalledWith(true);
  });

  it("blocks every proposal decision while authoritative state is unknown", async () => {
    generateAnswerProposals.mockResolvedValue([
      proposal(),
      proposal({ id: "proposal-2", assessment_control_id: "control-2" }),
    ]);
    decideAnswerProposal.mockRejectedValue(new Error("Network unavailable"));
    listAnswerProposals.mockRejectedValue(new Error("Still unavailable"));
    const blocking = renderReview();
    const buttons = await screen.findAllByRole("button", { name: "Confirm suggestion" });
    fireEvent.click(buttons[0]);
    await screen.findByText(/Refresh failed:/);

    for (const name of ["Confirm suggestion", "Reject suggestion", "Edit and confirm"]) {
      for (const button of screen.getAllByRole("button", { name })) {
        expect(button).toBeDisabled();
        fireEvent.click(button);
      }
    }
    expect(decideAnswerProposal).toHaveBeenCalledTimes(1);
    expect(blocking).toHaveBeenLastCalledWith(true);
  });

  it("shows explicit feedback for a successful rejection", async () => {
    decideAnswerProposal.mockResolvedValue(proposal({ state: "rejected" }));
    renderReview();
    fireEvent.click(await screen.findByRole("button", { name: "Reject suggestion" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Suggestion rejected.");
  });

  it("retains corrected text after a failed decision and retry loading", async () => {
    decideAnswerProposal.mockRejectedValue(new Error("Network unavailable"));
    listAnswerProposals.mockRejectedValue(new Error("Still unavailable"));
    renderReview();
    fireEvent.click(await screen.findByRole("button", { name: "Edit and confirm" }));
    fireEvent.change(screen.getByLabelText("Corrected answer"), { target: { value: "My draft" } });
    fireEvent.click(screen.getByRole("button", { name: "Save corrected answer" }));
    await screen.findByText(/Refresh failed:/);
    expect(screen.getByRole("button", { name: "Save corrected answer" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Try loading suggestions again" }));
    await waitFor(() => expect(screen.getByLabelText("Corrected answer")).toHaveValue("My draft"));
    expect(screen.getByRole("button", { name: "Save corrected answer" })).toBeEnabled();
    expect(decideAnswerProposal).toHaveBeenCalledTimes(1);
  });

  it("restores a correction after remount and removes it on cancel", async () => {
    const props = {
      organizationId: "org-1",
      assessmentId: "assessment-1",
      accessToken: "token-a",
      sessionId: "user-session-1",
    };
    const first = render(<AnswerProposalReview {...props} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit and confirm" }));
    fireEvent.change(screen.getByLabelText("Corrected answer"), {
      target: { value: "Unsaved correction" },
    });
    first.unmount();
    const second = render(<AnswerProposalReview {...props} />);
    expect(await screen.findByLabelText("Corrected answer")).toHaveValue("Unsaved correction");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    second.unmount();
    render(<AnswerProposalReview {...props} />);
    await screen.findByRole("button", { name: "Edit and confirm" });
    expect(screen.queryByLabelText("Corrected answer")).not.toBeInTheDocument();
  });

  it("does not submit the same pending decision twice", async () => {
    let finish;
    decideAnswerProposal.mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    renderReview();
    const button = await screen.findByRole("button", { name: "Confirm suggestion" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(decideAnswerProposal).toHaveBeenCalledTimes(1);
    finish(proposal({ state: "confirmed", final_text: proposal().proposed_text }));
    await screen.findByText("Suggestion confirmed.");
  });

  it.each([
    ["assessment", { assessmentId: "assessment-2" }],
    ["organization", { organizationId: "org-2" }],
    ["user session", { sessionId: "user-session-2" }],
  ])("isolates correction drafts by %s", async (_, changes) => {
    const props = {
      organizationId: "org-1",
      assessmentId: "assessment-1",
      accessToken: "token-a",
      sessionId: "isolation-session",
    };

    const first = render(<AnswerProposalReview {...props} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit and confirm" }));
    fireEvent.change(screen.getByLabelText("Corrected answer"), {
      target: { value: "Private unsaved correction" },
    });
    first.unmount();

    const second = render(<AnswerProposalReview {...props} {...changes} />);
    await screen.findByRole("button", { name: "Edit and confirm" });
    expect(screen.queryByLabelText("Corrected answer")).not.toBeInTheDocument();
    expect(screen.queryByText("Private unsaved correction")).not.toBeInTheDocument();
    second.unmount();

    const original = render(<AnswerProposalReview {...props} />);
    expect(await screen.findByLabelText("Corrected answer")).toHaveValue(
      "Private unsaved correction",
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    original.unmount();
  });

  it.each(["confirmed", "corrected", "rejected", "superseded"])(
    "does not restore a draft for a proposal already marked %s",
    async (state) => {
      const props = {
        organizationId: "org-1",
        assessmentId: "assessment-1",
        accessToken: "token-a",
        sessionId: "resolved-session",
      };

      const first = render(<AnswerProposalReview {...props} />);
      fireEvent.click(await screen.findByRole("button", { name: "Edit and confirm" }));
      fireEvent.change(screen.getByLabelText("Corrected answer"), {
        target: { value: "Obsolete draft" },
      });
      first.unmount();

      generateAnswerProposals.mockResolvedValue([proposal({ state })]);
      const second = render(<AnswerProposalReview {...props} />);
      await waitFor(() =>
        expect(screen.queryByText(/Checking uploaded documents/)).not.toBeInTheDocument(),
      );
      expect(screen.queryByLabelText("Corrected answer")).not.toBeInTheDocument();
      second.unmount();

      generateAnswerProposals.mockResolvedValue([proposal()]);
      render(<AnswerProposalReview {...props} />);
      await screen.findByRole("button", { name: "Edit and confirm" });
      expect(screen.queryByLabelText("Corrected answer")).not.toBeInTheDocument();
    },
  );
});
