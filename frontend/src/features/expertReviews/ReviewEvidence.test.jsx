import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ReviewEvidence from "./ReviewEvidence.jsx";
import { getReviewEvidence, verifyLinkedEvidence, withdrawEvidenceVerification } from "./api.js";

vi.mock("./api.js", () => ({
  getReviewEvidence: vi.fn(),
  openReviewDocument: vi.fn(),
  verifyLinkedEvidence: vi.fn(),
  withdrawEvidenceVerification: vi.fn(),
}));

const emptyEvidence = {
  sources: [],
  linked_documents: [],
  evidence_pending: false,
  skipped_source_count: 0,
};

const document = {
  id: "file-1",
  original_filename: "MFA-policy.pdf",
  size_bytes: 2048,
  content_type: "application/pdf",
};

describe("ReviewEvidence", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    getReviewEvidence.mockResolvedValue(emptyEvidence);
  });

  it("distinguishes identically named files when opening or verifying them", async () => {
    getReviewEvidence.mockResolvedValue({
      ...emptyEvidence,
      linked_documents: [document, { ...document, id: "file-2" }],
    });
    render(<ReviewEvidence resultId="result-1" accessToken="token" />);
    expect(
      await screen.findByRole("button", { name: "Open file MFA-policy.pdf · ref file-1" }),
    ).toBeEnabled();
    expect(
      screen.getByRole("button", { name: "Verify MFA-policy.pdf · ref file-2" }),
    ).toBeEnabled();
  });

  it("keeps a reviewed document available without verification controls", async () => {
    getReviewEvidence.mockResolvedValue({ ...emptyEvidence, linked_documents: [document] });
    render(<ReviewEvidence resultId="result-1" accessToken="token" readOnly />);
    expect(await screen.findByRole("button", { name: "Open file" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Verify MFA-policy/ })).not.toBeInTheDocument();
  });

  it("distinguishes attachments, document citations and interview statements", async () => {
    getReviewEvidence.mockResolvedValue({
      ...emptyEvidence,
      evidence_pending: true,
      linked_documents: [document],
      sources: [
        {
          source_type: "document_span",
          reference: "document_span:file-1#page=4",
          document: document,
          excerpt: "MFA is required.",
        },
        {
          source_type: "interview_turn",
          reference: "interview_turn:turn-1",
          excerpt: "Only some users have MFA.",
        },
      ],
    });

    render(<ReviewEvidence resultId="result-1" accessToken="token" />);

    expect(await screen.findByText("MFA is required.")).toBeInTheDocument();

    expect(screen.getByText("Only some users have MFA.")).toBeInTheDocument();

    expect(screen.getByText(/attestations, not documentary evidence/)).toBeInTheDocument();

    expect(
      screen.getByText("Evidence was requested when this result was recorded."),
    ).toBeInTheDocument();

    expect(screen.getAllByText("MFA-policy.pdf")).toHaveLength(2);

    expect(screen.getByText("document_span:file-1#page=4")).toBeInTheDocument();

    expect(screen.queryByRole("link")).not.toBeInTheDocument();

    expect(getReviewEvidence).toHaveBeenCalledWith("result-1", "token");
  });

  it("lets the consultant verify a linked file with a note", async () => {
    getReviewEvidence.mockResolvedValue({ ...emptyEvidence, linked_documents: [document] });
    verifyLinkedEvidence.mockResolvedValue({
      result_id: "result-1",
      evidence_file_id: "file-1",
      verification: {
        verified_at: "2026-12-07T10:00:00Z",
        verified_by_you: true,
        note: "Signed and current.",
      },
    });

    render(<ReviewEvidence resultId="result-1" accessToken="token" />);

    expect(await screen.findByText(/Not yet verified/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Verify MFA-policy.pdf" }));
    fireEvent.change(screen.getByLabelText("Verification note for MFA-policy.pdf (optional)"), {
      target: { value: "Signed and current." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm verification" }));

    expect(await screen.findByText(/Verified by you on/)).toHaveTextContent("Signed and current.");
    expect(verifyLinkedEvidence).toHaveBeenCalledWith(
      "result-1",
      "file-1",
      "Signed and current.",
      "token",
    );
  });

  it("shows a colleague's verification and lets it be withdrawn", async () => {
    getReviewEvidence.mockResolvedValue({
      ...emptyEvidence,
      linked_documents: [
        {
          ...document,
          verification: { verified_at: "2026-12-06T09:00:00Z", verified_by_you: false, note: null },
        },
      ],
    });
    withdrawEvidenceVerification.mockResolvedValue({
      result_id: "result-1",
      evidence_file_id: "file-1",
      verification: null,
    });

    render(<ReviewEvidence resultId="result-1" accessToken="token" />);

    expect(await screen.findByText(/Verified by an Aligo consultant on/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Withdraw verification" }));

    await waitFor(() => {
      expect(screen.getByText(/Not yet verified/)).toBeInTheDocument();
    });
    expect(withdrawEvidenceVerification).toHaveBeenCalledWith("result-1", "file-1", "token");
  });

  it("keeps the file unverified and explains when verifying fails", async () => {
    getReviewEvidence.mockResolvedValue({ ...emptyEvidence, linked_documents: [document] });
    verifyLinkedEvidence.mockRejectedValue(
      new Error("The assessment is completed, so its evidence can no longer be verified."),
    );

    render(<ReviewEvidence resultId="result-1" accessToken="token" />);

    fireEvent.click(await screen.findByRole("button", { name: "Verify MFA-policy.pdf" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm verification" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("The assessment is completed");
    expect(screen.queryByText(/Verified by/)).not.toBeInTheDocument();
  });

  it("marks which interview statements come from the transcript", async () => {
    getReviewEvidence.mockResolvedValue({
      ...emptyEvidence,
      sources: [
        {
          source_type: "interview_turn",
          reference: "interview_turn:turn-1",
          excerpt: "We enforce MFA for admins only.",
          from_transcript: true,
        },
        {
          source_type: "interview_turn",
          reference: "interview_turn:turn-2",
          excerpt: "Saved only.",
          from_transcript: false,
        },
        {
          source_type: "interview_turn",
          reference: "interview_turn:turn-3",
          excerpt: null,
          from_transcript: false,
        },
      ],
    });

    render(<ReviewEvidence resultId="result-1" accessToken="token" />);

    expect(await screen.findByText("We enforce MFA for admins only.")).toBeInTheDocument();

    expect(screen.getByText("Quoted from the interview transcript.")).toBeInTheDocument();

    expect(screen.getByText(/Saved citation, not found in this assessment/)).toBeInTheDocument();

    expect(screen.getByText("No saved excerpt available.")).toBeInTheDocument();
  });

  it("shows missing documents and malformed-source warnings", async () => {
    getReviewEvidence.mockResolvedValue({
      ...emptyEvidence,
      skipped_source_count: 1,
      sources: [
        {
          source_type: "document_span",
          reference: "document_span:missing",
          document: null,
        },
      ],
    });

    render(<ReviewEvidence resultId="result-1" accessToken="token" />);

    expect(
      await screen.findByText("Document unavailable in this assessment context"),
    ).toBeInTheDocument();

    expect(
      screen.getByText("No documents are currently linked to this control."),
    ).toBeInTheDocument();

    expect(
      screen.getByText("No interview sources were recorded for this result."),
    ).toBeInTheDocument();

    expect(
      screen.getByText("Some saved source entries could not be displayed."),
    ).toBeInTheDocument();
  });

  it("distinguishes loading failure from absent evidence and supports retry", async () => {
    getReviewEvidence.mockRejectedValueOnce(new Error("Server unavailable"));

    render(<ReviewEvidence resultId="result-1" accessToken="token" />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This does not mean evidence is absent.",
    );

    expect(
      screen.queryByText("No documents are currently linked to this control."),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry evidence" }));

    expect(
      await screen.findByText("No documents are currently linked to this control."),
    ).toBeInTheDocument();
  });

  it.each(["success", "failure"])(
    "ignores stale %s after the result and session change",
    async (outcome) => {
      let resolveOld;
      let rejectOld;

      getReviewEvidence.mockImplementationOnce(
        () =>
          new Promise((resolve, reject) => {
            resolveOld = resolve;
            rejectOld = reject;
          }),
      );

      const { rerender } = render(<ReviewEvidence resultId="result-old" accessToken="old-token" />);

      rerender(<ReviewEvidence resultId="result-new" accessToken="new-token" />);

      await screen.findByText("No documents are currently linked to this control.");

      await act(async () => {
        if (outcome === "success") {
          resolveOld({
            ...emptyEvidence,
            linked_documents: [document],
          });
        } else {
          rejectOld(new Error("Old request failed"));
        }
      });

      expect(screen.queryByText("MFA-policy.pdf")).not.toBeInTheDocument();

      expect(screen.queryByRole("alert")).not.toBeInTheDocument();

      expect(getReviewEvidence).toHaveBeenLastCalledWith("result-new", "new-token");
    },
  );

  it("immediately hides loaded evidence when only the token changes", async () => {
    getReviewEvidence.mockResolvedValueOnce({
      ...emptyEvidence,
      linked_documents: [document],
    });

    const { rerender } = render(<ReviewEvidence resultId="result-1" accessToken="old-token" />);

    await screen.findByText("MFA-policy.pdf");

    getReviewEvidence.mockImplementationOnce(() => new Promise(() => {}));

    rerender(<ReviewEvidence resultId="result-1" accessToken="new-token" />);

    expect(screen.queryByText("MFA-policy.pdf")).not.toBeInTheDocument();

    expect(screen.getByText("Loading evidence and sources...")).toBeInTheDocument();
  });

  it("ignores the previous result's response within the same session", async () => {
    let resolveOld;

    getReviewEvidence.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveOld = resolve;
        }),
    );

    const { rerender } = render(<ReviewEvidence resultId="result-old" accessToken="token" />);

    rerender(<ReviewEvidence resultId="result-new" accessToken="token" />);

    await screen.findByText("No documents are currently linked to this control.");

    await act(async () => {
      resolveOld({
        ...emptyEvidence,
        linked_documents: [document],
      });
    });

    expect(screen.queryByText("MFA-policy.pdf")).not.toBeInTheDocument();

    expect(getReviewEvidence).toHaveBeenLastCalledWith("result-new", "token");
  });

  it("ignores a failed request after unmount", async () => {
    let rejectRequest;

    getReviewEvidence.mockImplementationOnce(
      () =>
        new Promise((resolve, reject) => {
          rejectRequest = reject;
        }),
    );

    const { unmount } = render(<ReviewEvidence resultId="result-1" accessToken="token" />);

    unmount();

    await act(async () => {
      rejectRequest(new Error("Late failure"));
    });

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
  it("keeps loaded evidence when the token refreshes for the same user", async () => {
    getReviewEvidence.mockResolvedValueOnce({
      ...emptyEvidence,
      linked_documents: [document],
    });

    const { rerender } = render(
      <ReviewEvidence resultId="result-1" accessToken="old-token" sessionId="user-1" />,
    );

    await screen.findByText("MFA-policy.pdf");

    rerender(<ReviewEvidence resultId="result-1" accessToken="new-token" sessionId="user-1" />);

    expect(screen.getByText("MFA-policy.pdf")).toBeInTheDocument();
    expect(getReviewEvidence).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("Loading evidence and sources...")).not.toBeInTheDocument();
  });

  it("uses the refreshed token when retrying", async () => {
    getReviewEvidence.mockRejectedValueOnce(new Error("Server unavailable"));

    const { rerender } = render(
      <ReviewEvidence resultId="result-1" accessToken="old-token" sessionId="user-1" />,
    );

    await screen.findByRole("alert");

    rerender(<ReviewEvidence resultId="result-1" accessToken="new-token" sessionId="user-1" />);

    expect(getReviewEvidence).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Retry evidence" }));

    await screen.findByText("No documents are currently linked to this control.");

    expect(getReviewEvidence).toHaveBeenLastCalledWith("result-1", "new-token");
  });

  it.each(["success", "failure"])(
    "ignores stale %s when the user changes for the same result",
    async (outcome) => {
      let resolveOld;
      let rejectOld;

      getReviewEvidence.mockImplementationOnce(
        () =>
          new Promise((resolve, reject) => {
            resolveOld = resolve;
            rejectOld = reject;
          }),
      );

      const { rerender } = render(
        <ReviewEvidence resultId="result-1" accessToken="old-token" sessionId="user-old" />,
      );

      rerender(<ReviewEvidence resultId="result-1" accessToken="new-token" sessionId="user-new" />);

      await screen.findByText("No documents are currently linked to this control.");

      await act(async () => {
        if (outcome === "success") {
          resolveOld({
            ...emptyEvidence,
            linked_documents: [document],
          });
        } else {
          rejectOld(new Error("Old request failed"));
        }
      });

      expect(screen.queryByText("MFA-policy.pdf")).not.toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      expect(getReviewEvidence).toHaveBeenCalledTimes(2);
    },
  );

  it.each([
    [23, null, "(23 bytes)"],
    [24500, "application/pdf", "(24.5 KB, application/pdf)"],
    [2500000, null, "(2.5 MB)"],
  ])(
    "formats a document of %i bytes with content type %s",
    async (sizeBytes, contentType, expected) => {
      getReviewEvidence.mockResolvedValueOnce({
        ...emptyEvidence,
        linked_documents: [
          {
            ...document,
            size_bytes: sizeBytes,
            content_type: contentType,
          },
        ],
      });

      render(<ReviewEvidence resultId="result-1" accessToken="token" />);

      expect(await screen.findByText(expected)).toBeInTheDocument();
    },
  );

  it("shows contradictions between sources as flags with both references", async () => {
    getReviewEvidence.mockResolvedValue({
      ...emptyEvidence,
      consistency: {
        control_code: "PR.AA-03",
        verdict: "contradiction",
        compared_sources: ["interview_answer", "document_passage"],
        note: null,
        contradictions: [
          {
            contradiction_id: "answer_vs_document:a|b",
            kind: "answer_vs_document",
            control_code: "PR.AA-03",
            summary:
              "The organization answered that the control is not implemented, but its document requires it.",
            first: {
              item_id: "a",
              source_type: "interview_answer",
              assurance: "stated",
              stance: "not_in_place",
              reference: "interview_turn:turn-1",
              content: "We don't use MFA.",
              outcome: "not_implemented",
            },
            second: {
              item_id: "b",
              source_type: "document_passage",
              assurance: "proposed",
              stance: "in_place",
              reference: "document_span:file-1#page=2",
              content: "Administrators must use MFA.",
              outcome: null,
            },
          },
        ],
      },
    });

    render(<ReviewEvidence resultId="result-1" accessToken="token" />);

    expect(await screen.findByText("Possible contradictions (1)")).toBeInTheDocument();
    expect(screen.getByText(/nothing has\s+been changed/)).toBeInTheDocument();
    expect(screen.getByText("We don't use MFA.")).toBeInTheDocument();
    expect(screen.getByText("Administrators must use MFA.")).toBeInTheDocument();
    expect(screen.getByText("interview_turn:turn-1")).toBeInTheDocument();
    expect(screen.getByText("document_span:file-1#page=2")).toBeInTheDocument();
    expect(screen.getByText(/not implemented\)/)).toBeInTheDocument();
  });

  it("says when there is not enough evidence to compare instead of flagging it", async () => {
    getReviewEvidence.mockResolvedValue({
      ...emptyEvidence,
      consistency: {
        control_code: "PR.AA-03",
        verdict: "insufficient_evidence",
        compared_sources: ["interview_answer"],
        contradictions: [],
        note: "Only the interview gives comparable evidence about this control.",
      },
    });

    render(<ReviewEvidence resultId="result-1" accessToken="token" />);

    expect(await screen.findByText(/Not enough evidence to compare sources/)).toBeInTheDocument();
    expect(screen.queryByText(/Possible contradictions/)).not.toBeInTheDocument();
  });

  it("says when the compared sources agree", async () => {
    getReviewEvidence.mockResolvedValue({
      ...emptyEvidence,
      consistency: {
        control_code: "PR.AA-03",
        verdict: "consistent",
        compared_sources: ["interview_answer", "tenant_check"],
        contradictions: [],
        note: null,
      },
    });

    render(<ReviewEvidence resultId="result-1" accessToken="token" />);

    expect(await screen.findByText(/The sources that can be compared agree/)).toBeInTheDocument();
  });
});
