import { useEffect, useState } from "react";

import { getReportVerification, verifyReportFile } from "./api.js";
import { toBrowserPath } from "../../basePath.js";
import "./ReportVerification.css";

const RESULT_COPY = {
  valid: ["Valid signature", "This PDF is identical to the report signed by Agentic GRC."],
  modified: ["Modified report", "This PDF does not match the signed report version."],
  revoked: ["Revoked signature", "This report signature has been revoked."],
  invalid_signature: [
    "Invalid signature",
    "The stored cryptographic signature could not be verified.",
  ],
};

export default function ReportVerification({ reportId }) {
  const [metadata, setMetadata] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [isChecking, setIsChecking] = useState(true);

  useEffect(() => {
    let active = true;
    getReportVerification(reportId)
      .then((data) => active && setMetadata(data))
      .catch((caught) => active && setError(caught?.message || "Signed report not found."))
      .finally(() => active && setIsChecking(false));
    return () => {
      active = false;
    };
  }, [reportId]);

  async function verify(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setIsChecking(true);
    setError("");
    setResult(null);
    try {
      setResult(await verifyReportFile(reportId, file));
    } catch (caught) {
      setError(caught?.message || "The report could not be verified.");
    } finally {
      setIsChecking(false);
      event.target.value = "";
    }
  }

  const resultCopy = result?.result ? RESULT_COPY[result.result] : null;
  return (
    <main className="verification-page">
      <section className="verification-card">
        <p className="eyebrow">AGENTIC GRC REPORT VERIFICATION</p>
        <h1>Verify a signed report</h1>
        {isChecking && !metadata && <p role="status">Loading signature record…</p>}
        {error && (
          <p className="inline-error" role="alert">
            {error}
          </p>
        )}
        {metadata && (
          <>
            {metadata.status === "revoked" && result?.result !== "revoked" && (
              <div className="verification-result is-revoked" role="alert">
                <h2>Revoked signature</h2>
                <p>This report signature has been revoked.</p>
              </div>
            )}
            <dl className="verification-metadata">
              <div>
                <dt>Report ID</dt>
                <dd>{metadata.report_id}</dd>
              </div>
              <div>
                <dt>Version</dt>
                <dd>{metadata.version_no}</dd>
              </div>
              <div>
                <dt>PDF language</dt>
                <dd>{metadata.language === "es" ? "Spanish" : "English"}</dd>
              </div>
              <div>
                <dt>Signed</dt>
                <dd>{new Date(metadata.signed_at).toLocaleString()}</dd>
              </div>
              <div>
                <dt>Key ID</dt>
                <dd>{metadata.key_id}</dd>
              </div>
              <div>
                <dt>Expected fingerprint</dt>
                <dd>{metadata.expected_fingerprint}</dd>
              </div>
            </dl>
            <label className="verification-upload">
              <span>{isChecking ? "Verifying…" : "Choose the PDF to verify"}</span>
              <span className="verification-upload-button" aria-hidden="true">
                {isChecking ? "Verifying…" : "Select PDF file"}
              </span>
              <span className="verification-upload-hint" aria-hidden="true">
                PDF · Maximum 25 MB
              </span>
              <input
                aria-label="Choose the PDF to verify"
                type="file"
                accept="application/pdf,.pdf"
                onChange={verify}
                disabled={isChecking}
              />
            </label>
          </>
        )}
        {resultCopy && (
          <div className={`verification-result is-${result.result}`} role="status">
            <h2>{resultCopy[0]}</h2>
            <p>{resultCopy[1]}</p>
            <p className="verification-fingerprint">
              Uploaded fingerprint: {result.uploaded_fingerprint}
            </p>
          </div>
        )}
        <a className="text-button verification-home" href={toBrowserPath("/")}>
          Return to Agentic GRC
        </a>
      </section>
    </main>
  );
}
