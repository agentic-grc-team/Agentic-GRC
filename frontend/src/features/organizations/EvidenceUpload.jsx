import { useEffect, useId, useRef, useState } from "react";

import { uploadEvidence } from "./api.js";

const ALLOWED_EXTENSIONS = [".pdf", ".txt", ".docx", ".csv", ".xlsx"];
const MAX_FILE_SIZE = 10 * 1024 * 1024;

function validateFile(file) {
  const extension = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
  if (!ALLOWED_EXTENSIONS.includes(extension)) {
    return `Format not allowed. Supported: ${ALLOWED_EXTENSIONS.join(", ")}.`;
  }
  if (file.size > MAX_FILE_SIZE) {
    return "File exceeds 10MB limit.";
  }
  return "";
}

function describeError(status, detail) {
  if (status === 401) {
    return "Your session has expired. Sign in again to continue.";
  }
  if (status === 403) {
    return "You need active membership in this organization to upload evidence.";
  }
  if (typeof detail === "string") {
    return detail;
  }
  return `Upload failed (${status}).`;
}

export default function EvidenceUpload({
  organizationId,
  accessToken,
  sessionId = "",
  disabled = false,
  assessmentId = "",
  interviewContext,
  onUploaded,
  title = "Upload evidence",
  example,
}) {
  const exampleId = useId();
  const inputRef = useRef(null);
  const requestRef = useRef(null);
  const uploadingRef = useRef(false);
  const tokenRef = useRef(accessToken);
  const [isDragging, setIsDragging] = useState(false);
  const [status, setStatus] = useState("idle");
  const [message, setMessage] = useState("");
  const [result, setResult] = useState(null);
  const [fileResults, setFileResults] = useState([]);

  const isUploading = status === "uploading";
  const isDisabled = disabled || !organizationId || !accessToken || isUploading;

  useEffect(() => {
    tokenRef.current = accessToken;
  }, [accessToken]);

  useEffect(() => {
    setStatus("idle");
    setMessage("");
    setResult(null);
    setFileResults([]);
    return () => {
      requestRef.current?.abort();
      requestRef.current = null;
      uploadingRef.current = false;
    };
  }, [organizationId, assessmentId, sessionId]);

  async function uploadFiles(files) {
    if (isDisabled || uploadingRef.current) {
      return;
    }
    const selected = Array.from(files || []);
    if (!selected.length) return;

    const controller = new AbortController();
    requestRef.current = controller;
    uploadingRef.current = true;
    setStatus("uploading");
    setMessage("");
    setResult(null);
    const entries = selected.map((file, index) => ({
      id: index,
      name: file.name,
      status: "waiting",
      message: "Waiting",
    }));
    setFileResults(entries);
    let successes = 0;
    let failures = 0;
    try {
      for (const [index, file] of selected.entries()) {
        if (controller.signal.aborted) return;
        const validationError = validateFile(file);
        if (validationError) {
          failures += 1;
          entries[index] = { ...entries[index], status: "error", message: validationError };
          setFileResults([...entries]);
          if (selected.length === 1) setMessage(validationError);
          continue;
        }
        entries[index] = { ...entries[index], status: "uploading", message: "Uploading…" };
        setFileResults([...entries]);
        setMessage(`Uploading ${file.name}...`);
        try {
          const body = await uploadEvidence(
            organizationId,
            file,
            tokenRef.current,
            controller.signal,
            assessmentId,
            interviewContext,
          );
          if (controller.signal.aborted) return;
          successes += 1;
          entries[index] = {
            ...entries[index],
            status: "success",
            message: "Uploaded",
            result: body,
          };
          setResult(body);
          setFileResults([...entries]);
          onUploaded?.(body);
          if (selected.length === 1)
            setMessage(body.info || "File uploaded and parsed successfully.");
        } catch (error) {
          if (controller.signal.aborted) return;
          failures += 1;
          const detail = describeError(error?.status, error?.message);
          entries[index] = { ...entries[index], status: "error", message: detail };
          setFileResults([...entries]);
          if (selected.length === 1) setMessage(detail);
        }
      }
      setStatus(failures ? "error" : "success");
      if (selected.length > 1) {
        setMessage(`${successes} uploaded · ${failures} failed`);
      }
    } finally {
      if (requestRef.current === controller) {
        requestRef.current = null;
        uploadingRef.current = false;
      }
    }
  }

  function handleFiles(files) {
    if (files?.length && !isDisabled) {
      void uploadFiles(files);
    }
  }

  function handleDrop(event) {
    event.preventDefault();
    setIsDragging(false);
    handleFiles(event.dataTransfer.files);
  }

  function handleDragOver(event) {
    event.preventDefault();
    setIsDragging(true);
  }

  function handleKeyDown(event) {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      if (!isDisabled) {
        inputRef.current?.click();
      }
    }
  }

  return (
    <div className="form-card evidence-upload">
      <div className="form-card-heading">
        <span className="step-indicator">EV</span>
        <div>
          <h2>{title}</h2>
          <p className="muted-copy">
            Select one or more PDF, DOCX, TXT, CSV or XLSX files, up to 10MB each.
          </p>
        </div>
      </div>

      {example && (
        <p id={exampleId} className="evidence-example">
          <strong>Example evidence.</strong> {example}
        </p>
      )}
      <div
        className={`evidence-dropzone${isDragging ? " is-dragging" : ""}${isUploading ? " is-busy" : ""}${isDisabled ? " is-disabled" : ""}`}
        role="button"
        tabIndex={isDisabled ? -1 : 0}
        aria-disabled={isDisabled}
        aria-describedby={example ? exampleId : undefined}
        onClick={() => !isDisabled && inputRef.current?.click()}
        onKeyDown={handleKeyDown}
        onDragOver={handleDragOver}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
      >
        <strong>{isDragging ? "Drop files to upload" : "Drag and drop files here"}</strong>
        <span>or click to browse</span>
        <input
          ref={inputRef}
          type="file"
          multiple
          hidden
          disabled={isDisabled}
          accept={ALLOWED_EXTENSIONS.join(",")}
          onChange={(event) => {
            handleFiles(event.target.files);
            event.target.value = "";
          }}
        />
      </div>

      {message && (
        <p
          className={status === "error" ? "inline-error" : "muted-copy"}
          role={status === "error" ? "alert" : "status"}
        >
          {message}
        </p>
      )}

      {fileResults.length > 1 && (
        <ul className="evidence-upload-results" aria-label="Upload results">
          {fileResults.map((file) => (
            <li key={file.id}>
              <strong>{file.name}</strong> · {file.message}
            </li>
          ))}
        </ul>
      )}

      {result?.extracted_content_preview && (
        <div className="evidence-preview">
          <span className="muted-copy">{result.original_filename}</span>
          <pre>{result.extracted_content_preview}</pre>
        </div>
      )}
    </div>
  );
}
