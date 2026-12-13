import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getReportVerification, verifyReportFile } from "./api.js";
import ReportVerification from "./ReportVerification.jsx";

vi.mock("./api.js", () => ({
  getReportVerification: vi.fn(),
  verifyReportFile: vi.fn(),
}));

const metadata = {
  report_id: "5b58cfaf-c49e-42ea-99cb-d7cc0f235735",
  version_no: 2,
  status: "active",
  signed_at: "2026-11-27T20:00:00Z",
  finalized_by: "consultant@example.com",
  key_id: "A1B2C3D4",
  expected_fingerprint: "AA:BB:CC",
  revoked_at: null,
  revoked_reason: null,
};

describe("ReportVerification", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getReportVerification.mockResolvedValue(metadata);
  });

  it("shows public signature metadata and validates an unchanged PDF", async () => {
    verifyReportFile.mockResolvedValue({
      ...metadata,
      result: "valid",
      uploaded_fingerprint: "AA:BB:CC",
    });
    render(<ReportVerification reportId={metadata.report_id} />);

    expect(await screen.findByText(metadata.report_id)).toBeInTheDocument();
    const file = new File(["%PDF-1.4 signed"], "report.pdf", {
      type: "application/pdf",
    });
    fireEvent.change(screen.getByLabelText("Choose the PDF to verify"), {
      target: { files: [file] },
    });

    expect(await screen.findByRole("heading", { name: "Valid signature" })).toBeInTheDocument();
    expect(verifyReportFile).toHaveBeenCalledWith(metadata.report_id, file);
    expect(screen.getByText(/identical to the report signed/)).toBeInTheDocument();
  });

  it("shows the language the PDF was signed in", async () => {
    getReportVerification.mockResolvedValue({ ...metadata, language: "es" });
    render(<ReportVerification reportId={metadata.report_id} />);

    expect(await screen.findByText("PDF language")).toBeInTheDocument();
    expect(screen.getByText("Spanish")).toBeInTheDocument();
  });

  it("shows English for a report signed before the PDF language existed", async () => {
    render(<ReportVerification reportId={metadata.report_id} />);

    expect(await screen.findByText("PDF language")).toBeInTheDocument();
    expect(screen.getByText("English")).toBeInTheDocument();
  });

  it("reports a changed PDF as modified", async () => {
    verifyReportFile.mockResolvedValue({
      ...metadata,
      result: "modified",
      uploaded_fingerprint: "DD:EE:FF",
    });
    render(<ReportVerification reportId={metadata.report_id} />);
    await screen.findByText(metadata.report_id);

    fireEvent.change(screen.getByLabelText("Choose the PDF to verify"), {
      target: { files: [new File(["changed"], "changed.pdf")] },
    });

    expect(await screen.findByRole("heading", { name: "Modified report" })).toBeInTheDocument();
    expect(screen.getByText(/does not match/)).toBeInTheDocument();
  });

  it("shows a lookup error without exposing an upload control", async () => {
    getReportVerification.mockRejectedValue(new Error("Signed report not found."));
    render(<ReportVerification reportId="missing" />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Signed report not found.");
    await waitFor(() =>
      expect(screen.queryByLabelText("Choose the PDF to verify")).not.toBeInTheDocument(),
    );
  });

  it("warns immediately when the stored signature is revoked", async () => {
    getReportVerification.mockResolvedValue({
      ...metadata,
      status: "revoked",
      revocation_reason: "Superseded by version 3",
    });
    render(<ReportVerification reportId={metadata.report_id} />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("This report signature has been revoked.");
    expect(screen.queryByText("Superseded by version 3")).not.toBeInTheDocument();
    verifyReportFile.mockResolvedValue({
      ...metadata,
      status: "revoked",
      result: "revoked",
      uploaded_fingerprint: "AA:BB:CC",
    });
    fireEvent.change(screen.getByLabelText("Choose the PDF to verify"), {
      target: { files: [new File(["signed"], "report.pdf")] },
    });
    expect(await screen.findByText("Uploaded fingerprint: AA:BB:CC")).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { name: "Revoked signature" })).toHaveLength(1);
    expect(screen.queryByText("Superseded by version 3")).not.toBeInTheDocument();
  });
});
