import { useEffect, useRef, useState } from "react";

import ReadRecovery from "../../components/ReadRecovery.jsx";

import { listOrganizations } from "../organizations/api.js";
import { getReportPreview } from "../reports/api.js";
import ComplianceSummary from "../reports/ComplianceSummary.jsx";
import {
  createAssessment,
  getAssessmentScope,
  listAssessments,
  listKnowledgeBases,
} from "./api.js";
import AssessmentEvidence from "./AssessmentEvidence.jsx";
import AssessmentScope from "./AssessmentScope.jsx";
import AssessmentTenantEvidence from "./AssessmentTenantEvidence.jsx";
import { acceptsInterviews, assessmentStatusLabel } from "./statusLabels.js";
import "./AssessmentWorkspace.css";
import { readAssessment, saveAssessment } from "../workspaceSelection.js";

// The backend lets administrators and consultants start an assessment (HU-04); every member can see its scope.
const CREATOR_ROLES = ["administrator", "consultant"];

function describeError(error) {
  if (error?.status === 401) {
    return "Your session has expired. Sign in again to continue.";
  }
  if (error?.status === 404) {
    return "This assessment was not found, or you do not have access to it.";
  }
  const detail = error?.body?.detail;
  if (error?.status === 422 && Array.isArray(detail) && detail[0]?.msg) {
    return detail[0].msg.replace(/^Value error, /, "");
  }
  return error?.message || "Something went wrong. Please try again.";
}

function plural(count, singular, pluralForm) {
  return `${count} ${count === 1 ? singular : pluralForm}`;
}

// e.g. "NIST CSF 2.0 MVP scope · 22 controls · provisional"
function knowledgeBaseLabel(item) {
  const parts = [item.title, plural(item.control_count, "control", "controls")];
  // Provisional until Aligo confirms the questions and their mappings.
  if (item.is_provisional) parts.push("provisional");
  return parts.join(" · ");
}

// Create an assessment and see what it covers before the interview starts (HU-04, AGRC-62).
export default function AssessmentWorkspace({
  accessToken,
  sessionId,
  isPlatformAdmin = false,
  initialOrganizationId = "",
  onOrganizationChange,
  onStartInterview,
}) {
  const [organizations, setOrganizations] = useState([]);
  const [isLoadingOrganizations, setIsLoadingOrganizations] = useState(true);
  const [organizationsError, setOrganizationsError] = useState("");
  const [organizationsReload, setOrganizationsReload] = useState(0);
  // A selection carried from another screen can start loading assessments while
  // the organization list independently confirms current membership.
  const [selectedOrganizationId, setSelectedOrganizationId] = useState(initialOrganizationId);

  const [assessments, setAssessments] = useState([]);
  const [isLoadingAssessments, setIsLoadingAssessments] = useState(false);
  const [assessmentsError, setAssessmentsError] = useState("");
  const [selectedAssessmentId, setSelectedAssessmentId] = useState("");
  const [assessmentsReload, setAssessmentsReload] = useState(0);

  const [scope, setScope] = useState(null);
  const [isLoadingScope, setIsLoadingScope] = useState(false);
  const [scopeError, setScopeError] = useState("");
  const [scopeReload, setScopeReload] = useState(0);
  const [compliancePreview, setCompliancePreview] = useState(null);
  const [complianceError, setComplianceError] = useState("");
  const [complianceReload, setComplianceReload] = useState(0);

  const [title, setTitle] = useState("");
  // The question sets a new assessment can use (AGRC-172). Empty until loaded, and if loading fails
  // the form still works: without a chosen version the server uses its default one.
  const [knowledgeBases, setKnowledgeBases] = useState([]);
  const [kbVersion, setKbVersion] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [createError, setCreateError] = useState("");
  const [notice, setNotice] = useState("");

  // Requests always use the latest token, so a token refresh does not reload the screen.
  const accessTokenRef = useRef(accessToken);
  const initialOrganizationIdRef = useRef(initialOrganizationId);
  const onOrganizationChangeRef = useRef(onOrganizationChange);
  const createdAssessmentIdRef = useRef("");
  // A create that finishes after the user switched organization must not change the new organization's screen.
  const selectedOrganizationIdRef = useRef("");
  const sessionKey = sessionId ?? accessToken;

  useEffect(() => {
    accessTokenRef.current = accessToken;
  }, [accessToken]);

  useEffect(() => {
    onOrganizationChangeRef.current = onOrganizationChange;
  }, [onOrganizationChange]);

  useEffect(() => {
    selectedOrganizationIdRef.current = selectedOrganizationId;
    if (selectedOrganizationId) {
      onOrganizationChangeRef.current?.(selectedOrganizationId);
    }
  }, [selectedOrganizationId]);

  useEffect(() => {
    let active = true;
    setIsLoadingOrganizations(true);
    setOrganizationsError("");

    listOrganizations(accessTokenRef.current)
      .then((items) => {
        if (!active) return;
        const list = Array.isArray(items) ? items : [];
        setOrganizations(list);
        const preferred = list.find((item) => item.id === initialOrganizationIdRef.current);
        setSelectedOrganizationId(preferred ? preferred.id : list[0]?.id || "");
      })
      .catch((error) => {
        if (!active) return;
        setOrganizations([]);
        setSelectedOrganizationId("");
        setOrganizationsError(describeError(error));
      })
      .finally(() => {
        if (active) setIsLoadingOrganizations(false);
      });

    return () => {
      active = false;
    };
  }, [sessionKey, organizationsReload]);

  useEffect(() => {
    let active = true;
    setAssessments([]);
    setAssessmentsError("");
    setSelectedAssessmentId("");
    if (!selectedOrganizationId) {
      setIsLoadingAssessments(false);
      return undefined;
    }
    setIsLoadingAssessments(true);

    listAssessments(selectedOrganizationId, accessTokenRef.current)
      .then((items) => {
        if (!active) return;
        const list = Array.isArray(items) ? items : [];
        setAssessments(list);
        const created = list.find((item) => item.id === createdAssessmentIdRef.current);
        createdAssessmentIdRef.current = "";
        const saved = list.find(
          (item) => item.id === readAssessment(sessionKey, "assessments", selectedOrganizationId),
        );
        setSelectedAssessmentId(created?.id || saved?.id || list[0]?.id || "");
      })
      .catch((error) => {
        if (!active) return;
        setAssessmentsError(describeError(error));
      })
      .finally(() => {
        if (active) setIsLoadingAssessments(false);
      });

    return () => {
      active = false;
    };
  }, [selectedOrganizationId, sessionKey, assessmentsReload]);

  useEffect(() => {
    let active = true;
    setScope(null);
    setScopeError("");
    if (!selectedOrganizationId || !selectedAssessmentId) {
      setIsLoadingScope(false);
      return undefined;
    }
    setIsLoadingScope(true);

    getAssessmentScope(selectedOrganizationId, selectedAssessmentId, accessTokenRef.current)
      .then((data) => {
        if (active) setScope(data);
      })
      .catch((error) => {
        if (active) setScopeError(describeError(error));
      })
      .finally(() => {
        if (active) setIsLoadingScope(false);
      });

    return () => {
      active = false;
    };
  }, [selectedOrganizationId, selectedAssessmentId, sessionKey, scopeReload]);

  useEffect(() => {
    let active = true;
    setCompliancePreview(null);
    setComplianceError("");
    if (!selectedOrganizationId || !selectedAssessmentId) return undefined;

    getReportPreview(selectedOrganizationId, selectedAssessmentId, accessTokenRef.current)
      .then((data) => {
        if (active) setCompliancePreview(data);
      })
      .catch((error) => {
        if (active) setComplianceError(describeError(error));
      });

    return () => {
      active = false;
    };
  }, [selectedOrganizationId, selectedAssessmentId, sessionKey, complianceReload]);

  const selectedOrganization =
    organizations.find((item) => item.id === selectedOrganizationId) || null;
  const visibleAssessments = assessments.filter(
    (item) => item.organization_id === selectedOrganizationId,
  );
  const selectedAssessment =
    visibleAssessments.find((item) => item.id === selectedAssessmentId) || null;
  useEffect(() => {
    if (selectedAssessment) {
      saveAssessment(sessionKey, "assessments", selectedOrganizationId, selectedAssessment.id);
    }
  }, [sessionKey, selectedOrganizationId, selectedAssessment]);
  const visibleScope =
    scope?.organization_id === selectedOrganizationId &&
    scope?.assessment?.id === selectedAssessmentId
      ? scope
      : null;
  const canCreate = Boolean(
    selectedOrganization && (isPlatformAdmin || CREATOR_ROLES.includes(selectedOrganization.role)),
  );

  useEffect(() => {
    if (!canCreate) return undefined;
    let active = true;

    listKnowledgeBases(accessTokenRef.current)
      .then((items) => {
        if (!active) return;
        const list = Array.isArray(items) ? items : [];
        setKnowledgeBases(list);
        // Start with the version the server gives new assessments by default.
        setKbVersion((list.find((item) => item.is_default) ?? list[0])?.kb_version || "");
      })
      .catch(() => {
        if (!active) return;
        setKnowledgeBases([]);
        setKbVersion("");
      });

    return () => {
      active = false;
    };
  }, [canCreate, sessionKey]);

  function selectOrganization(organizationId) {
    selectedOrganizationIdRef.current = organizationId;
    setSelectedOrganizationId(organizationId);
    setNotice("");
    setCreateError("");
  }

  function selectAssessment(assessmentId) {
    setSelectedAssessmentId(assessmentId);
    // The "was created" notice only describes the assessment that was just created.
    setNotice("");
  }

  async function submitAssessment(event) {
    event.preventDefault();
    const trimmedTitle = title.trim();
    if (!trimmedTitle || !selectedOrganizationId || isCreating) {
      return;
    }
    const organizationId = selectedOrganizationId;
    setIsCreating(true);
    setCreateError("");
    setNotice("");
    try {
      const created = await createAssessment(
        organizationId,
        trimmedTitle,
        kbVersion || undefined,
        accessTokenRef.current,
      );
      if (selectedOrganizationIdRef.current !== organizationId) return;
      setTitle("");
      setNotice(`"${created.title}" was created. Its scope is shown below.`);
      createdAssessmentIdRef.current = created.id;
      setAssessmentsReload((count) => count + 1);
    } catch (error) {
      if (selectedOrganizationIdRef.current !== organizationId) return;
      setCreateError(describeError(error));
    } finally {
      setIsCreating(false);
    }
  }

  return (
    <section className="assessment-workspace" aria-labelledby="assessment-workspace-heading">
      <p className="eyebrow">SECURITY ASSESSMENTS</p>
      <h1 id="assessment-workspace-heading">Assessments</h1>
      <p className="assessment-intro">
        Start an assessment for an organization and check which NIST CSF 2.0 functions, categories
        and controls it covers before the interview begins.
      </p>

      {isLoadingOrganizations && <p role="status">Loading organizations…</p>}
      {organizationsError && (
        <ReadRecovery
          message={organizationsError}
          label="Retry loading organizations"
          onRetry={() => setOrganizationsReload((count) => count + 1)}
        />
      )}
      {!isLoadingOrganizations && !organizationsError && organizations.length === 0 && (
        <p className="assessment-empty">
          You are not a member of any organization yet. Ask your administrator for an invitation.
        </p>
      )}

      {organizations.length > 0 && (
        <label className="assessment-field">
          Organization
          <select
            value={selectedOrganizationId}
            onChange={(event) => selectOrganization(event.target.value)}
          >
            {organizations.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
      )}

      {canCreate && (
        <form className="assessment-create-form" onSubmit={submitAssessment}>
          <label className="assessment-field">
            New assessment title
            <input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              maxLength={255}
              placeholder="e.g. Q4 identity and access review"
              required
            />
          </label>
          {knowledgeBases.length > 1 && (
            <label className="assessment-field assessment-kb-field">
              Knowledge base
              <select
                value={kbVersion}
                onChange={(event) => setKbVersion(event.target.value)}
                // The whole label on hover, where a narrow screen still cuts it.
                title={knowledgeBaseLabel(
                  knowledgeBases.find((item) => item.kb_version === kbVersion) ?? knowledgeBases[0],
                )}
              >
                {knowledgeBases.map((item) => (
                  <option key={item.kb_version} value={item.kb_version}>
                    {knowledgeBaseLabel(item)}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button className="primary-button" type="submit" disabled={isCreating || !title.trim()}>
            {isCreating ? "Creating…" : "Create assessment"}
          </button>
        </form>
      )}
      {selectedOrganization && !canCreate && (
        <p className="assessment-note">
          An administrator or consultant creates assessments. You can see the scope of the existing
          ones below.
        </p>
      )}
      {createError && <p role="alert">{createError}</p>}
      {notice && (
        <p role="status" className="assessment-success">
          {notice}
        </p>
      )}

      {isLoadingAssessments && <p role="status">Loading assessments…</p>}
      {selectedOrganization && assessmentsError && (
        <ReadRecovery
          message={assessmentsError}
          label="Retry loading assessments"
          onRetry={() => setAssessmentsReload((count) => count + 1)}
        />
      )}
      {selectedOrganization &&
        !isLoadingAssessments &&
        !assessmentsError &&
        visibleAssessments.length === 0 && (
          <p className="assessment-empty">This organization has no assessments yet.</p>
        )}

      {selectedOrganization && visibleAssessments.length > 0 && (
        <label className="assessment-field">
          Assessment
          <select
            value={selectedAssessmentId}
            onChange={(event) => selectAssessment(event.target.value)}
          >
            {visibleAssessments.map((item) => (
              <option key={item.id} value={item.id}>
                {`${item.title} · ${assessmentStatusLabel(item.status)}`}
              </option>
            ))}
          </select>
        </label>
      )}

      {selectedOrganization && onStartInterview && acceptsInterviews(selectedAssessment) && (
        <button
          className="primary-button assessment-interview-button"
          type="button"
          onClick={() => onStartInterview(selectedOrganizationId, selectedAssessment.id)}
        >
          Go to interview <span aria-hidden="true">→</span>
        </button>
      )}

      {isLoadingScope && <p role="status">Loading assessment scope…</p>}
      {selectedOrganization && scopeError && (
        <ReadRecovery
          message={scopeError}
          label="Retry loading scope"
          onRetry={() => setScopeReload((count) => count + 1)}
        />
      )}
      {selectedOrganization && complianceError && (
        <ReadRecovery
          message={`Could not load compliance summary: ${complianceError}`}
          label="Retry loading compliance summary"
          onRetry={() => setComplianceReload((count) => count + 1)}
        />
      )}
      {selectedOrganization && visibleScope && compliancePreview && (
        <ComplianceSummary
          summary={compliancePreview.summary}
          assessmentTitle={selectedAssessment?.title}
          exclusionCount={compliancePreview.exclusions?.length ?? 0}
        />
      )}
      {selectedOrganization && visibleScope && <AssessmentScope scope={visibleScope} />}
      {selectedOrganization && visibleScope && selectedAssessmentId && (
        <AssessmentEvidence
          key={`${selectedOrganizationId}:${selectedAssessmentId}`}
          organizationId={selectedOrganizationId}
          assessmentId={selectedAssessmentId}
          accessToken={accessToken}
          sessionId={sessionKey}
        />
      )}
      {selectedOrganization && visibleScope && selectedAssessmentId && canCreate && (
        <AssessmentTenantEvidence
          key={`tenant:${selectedOrganizationId}:${selectedAssessmentId}`}
          organizationId={selectedOrganizationId}
          assessmentId={selectedAssessmentId}
          accessToken={accessToken}
          sessionId={sessionKey}
        />
      )}
    </section>
  );
}
