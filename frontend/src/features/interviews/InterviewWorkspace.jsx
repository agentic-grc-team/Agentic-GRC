import { useEffect, useRef, useState } from "react";

import ReadRecovery from "../../components/ReadRecovery.jsx";

import { listAssessments } from "../assessments/api.js";
import { acceptsInterviews, assessmentStatusLabel } from "../assessments/statusLabels.js";
import { listOrganizations } from "../organizations/api.js";
import { readAssessment, saveAssessment } from "../workspaceSelection.js";
import { getInterview, getKickoffStatus, openInterview } from "./api.js";
import AnswerProposalReview from "./AnswerProposalReview.jsx";
import InterviewConversation from "./InterviewConversation.jsx";
import { preloadInterviewAvatar } from "./InterviewAvatar.jsx";
import { describeInterviewError } from "./errors.js";
import "./InterviewWorkspace.css";

function describeReadError(error) {
  if ([502, 503, 504].includes(error?.status)) {
    return "The server is temporarily unavailable. Please try again.";
  }
  return describeInterviewError(error);
}

export default function InterviewWorkspace({
  accessToken,
  sessionId,
  initialOrganizationId = "",
  initialAssessmentId = "",
  onOrganizationChange,
  onAssessmentChange,
  participantName,
  canReviewAnswerProposals = false,
  answerProposalRoleLoading = false,
}) {
  const accessTokenRef = useRef(accessToken);
  const startSeqRef = useRef(0);
  const [organizations, setOrganizations] = useState([]);
  const [organizationsLoaded, setOrganizationsLoaded] = useState(false);
  const [organizationId, setOrganizationId] = useState(initialOrganizationId);
  const [assessments, setAssessments] = useState([]);
  const [assessmentsOrgId, setAssessmentsOrgId] = useState("");
  const [assessmentsLoaded, setAssessmentsLoaded] = useState(false);
  const [assessmentId, setAssessmentId] = useState(initialAssessmentId);
  const [interview, setInterview] = useState(null);
  const [kickoffStatus, setKickoffStatus] = useState(null);
  const [showSetup, setShowSetup] = useState(true);
  const [isStarting, setIsStarting] = useState(false);
  const [proposalReviewState, setProposalReviewState] = useState(null);
  const [error, setError] = useState("");
  const [organizationsError, setOrganizationsError] = useState("");
  const [assessmentsError, setAssessmentsError] = useState("");
  const [organizationsReload, setOrganizationsReload] = useState(0);
  const [assessmentsReload, setAssessmentsReload] = useState(0);

  useEffect(() => {
    accessTokenRef.current = accessToken;
  }, [accessToken]);

  useEffect(() => {
    preloadInterviewAvatar();
  }, []);

  useEffect(() => {
    let active = true;
    setOrganizationsLoaded(false);
    setOrganizationsError("");
    setError("");
    listOrganizations(accessTokenRef.current, { activeMembershipsOnly: true })
      .then((items) => {
        if (!active) {
          return;
        }
        setOrganizations(items);
        setOrganizationId((current) =>
          items.some((item) => item.id === current)
            ? current
            : items.length === 1
              ? items[0].id
              : "",
        );
      })
      .catch((caught) => {
        if (active) {
          setOrganizations([]);
          setOrganizationsError(describeReadError(caught));
        }
      })
      .finally(() => {
        if (active) {
          setOrganizationsLoaded(true);
        }
      });
    return () => {
      active = false;
    };
  }, [sessionId, organizationsReload]);

  useEffect(() => {
    if (organizationsLoaded) onOrganizationChange?.(organizationId);
  }, [organizationId, organizationsLoaded, onOrganizationChange]);

  useEffect(() => {
    setAssessmentsError("");
    if (!organizationId) {
      setAssessments([]);
      setAssessmentsOrgId("");
      setAssessmentsLoaded(false);
      return undefined;
    }
    let active = true;
    setAssessmentsLoaded(false);
    listAssessments(organizationId, accessTokenRef.current)
      .then((items) => {
        if (!active) {
          return;
        }
        setAssessments(items);
        setAssessmentsOrgId(organizationId);
        const saved = readAssessment(sessionId, "interview", organizationId);
        setAssessmentId((current) =>
          items.some((item) => item.id === current)
            ? current
            : items.find((item) => item.id === saved)?.id ||
              (items.length === 1 ? items[0].id : ""),
        );
      })
      .catch((caught) => {
        if (active) {
          setAssessments([]);
          setAssessmentsOrgId("");
          setAssessmentId("");
          setAssessmentsError(describeReadError(caught));
        }
      })
      .finally(() => {
        if (active) {
          setAssessmentsLoaded(true);
        }
      });
    return () => {
      active = false;
    };
  }, [organizationId, sessionId, assessmentsReload]);

  useEffect(() => {
    startSeqRef.current += 1;
    setInterview(null);
    setIsStarting(false);
    setProposalReviewState(null);
  }, [organizationId, assessmentId]);

  const selectedAssessment =
    assessmentsOrgId === organizationId
      ? assessments.find((item) => item.id === assessmentId)
      : null;
  useEffect(() => {
    if (!assessmentsLoaded || !organizationId) return;
    if (selectedAssessment) saveAssessment(sessionId, "interview", organizationId, assessmentId);
    onAssessmentChange?.(selectedAssessment ? assessmentId : "");
  }, [
    sessionId,
    organizationId,
    assessmentId,
    assessmentsLoaded,
    selectedAssessment,
    onAssessmentChange,
  ]);
  const selectionKey = JSON.stringify([sessionId, organizationId, assessmentId]);
  const selectedSession = kickoffStatus?.key === selectionKey ? kickoffStatus : null;
  const proposalReviewRequired = Boolean(
    canReviewAnswerProposals &&
    selectedAssessment &&
    acceptsInterviews(selectedAssessment) &&
    !selectedSession?.session?.closed &&
    !interview,
  );
  const proposalReviewReady =
    selectedSession?.session?.closed ||
    (!answerProposalRoleLoading &&
      (!proposalReviewRequired ||
        Boolean(proposalReviewState?.key === selectionKey && !proposalReviewState.blocking)));
  const canOpen =
    !isStarting &&
    !organizationsError &&
    !assessmentsError &&
    Boolean(
      selectedAssessment &&
      selectedSession &&
      (selectedSession.session?.closed || acceptsInterviews(selectedAssessment)) &&
      proposalReviewReady,
    );

  useEffect(() => {
    if (!organizationId || !assessmentId) return undefined;

    setKickoffStatus(null);
    let active = true;
    getKickoffStatus(organizationId, assessmentId, accessTokenRef.current)
      .then((session) => {
        if (active) setKickoffStatus({ key: selectionKey, session });
      })
      .catch(() => {
        if (active) setKickoffStatus({ key: selectionKey, unavailable: true });
      });
    return () => {
      active = false;
    };
  }, [organizationId, assessmentId, selectionKey]);

  function markSessionClosed(sessionId) {
    setKickoffStatus((current) =>
      current?.key === selectionKey && current.session?.id === sessionId
        ? { ...current, session: { ...current.session, closed: true } }
        : current,
    );
  }

  function changeOrganization(event) {
    const value = event.target.value;
    setError("");
    setOrganizationId(value);
    setAssessmentId("");
  }

  function changeAssessment(event) {
    setError("");
    setAssessmentId(event.target.value);
  }

  async function startInterview() {
    if (!canOpen) {
      return;
    }
    const seq = startSeqRef.current + 1;
    startSeqRef.current = seq;
    setIsStarting(true);
    setError("");
    try {
      const data = selectedSession.session?.closed
        ? await getInterview(
            organizationId,
            assessmentId,
            selectedSession.session.id,
            accessTokenRef.current,
          )
        : await openInterview(organizationId, assessmentId, accessTokenRef.current);
      if (seq !== startSeqRef.current) {
        return;
      }
      if (!data?.session) {
        setError("The interview could not be started. Try again.");
        return;
      }
      setKickoffStatus({ key: selectionKey, session: data.session });
      setInterview({ organizationId, assessmentId, data, openedAt: seq });
      setShowSetup(false);
    } catch (caught) {
      if (seq === startSeqRef.current) {
        setError(describeInterviewError(caught));
      }
    } finally {
      if (seq === startSeqRef.current) {
        setIsStarting(false);
      }
    }
  }

  const session = selectedSession?.session;
  let interviewStatus;
  if (selectedSession && !selectedSession.unavailable) {
    interviewStatus = session?.ended_at
      ? "Completed"
      : session?.closed
        ? "Closed"
        : session
          ? "In progress"
          : "Not started";
  }

  let openLabel = "Start interview";
  if (isStarting) {
    openLabel = "Opening…";
  } else if (selectedSession?.session?.closed) {
    openLabel = "View interview";
  } else if (answerProposalRoleLoading) {
    openLabel = "Checking organization role…";
  } else if (selectedAssessment && !selectedSession) {
    openLabel = "Checking interview…";
  } else if (proposalReviewRequired && !proposalReviewReady) {
    openLabel = "Review document suggestions";
  } else if (selectedSession?.session) {
    openLabel = "Resume interview";
  } else if (selectedSession?.unavailable) {
    openLabel = "Open interview";
  }

  return (
    <section className={`interview-workspace ${interview ? "is-interview-active" : ""}`}>
      <p className="eyebrow">ASSESSMENT INTERVIEW</p>
      <h1>Interview</h1>
      <p className="interview-intro">
        Answer the assistant’s questions about your organization’s security practices. Your answers
        are saved as you go, and you can come back to continue where you left off.
      </p>

      {organizationsError && (
        <ReadRecovery
          message={organizationsError}
          label="Retry loading organizations"
          onRetry={() => setOrganizationsReload((count) => count + 1)}
        />
      )}
      {!organizationsError && assessmentsError && (
        <ReadRecovery
          message={assessmentsError}
          label="Retry loading assessments"
          onRetry={() => setAssessmentsReload((count) => count + 1)}
        />
      )}
      {error && (
        <p className="inline-error" role="alert">
          {error}
        </p>
      )}

      {interview?.data?.hosted_model && (
        <p className="hosted-model-notice" role="note">
          This interview uses a hosted AI model. Enter synthetic test data only, never real
          information about your organization.
        </p>
      )}

      {interview && (
        <div className="interview-context">
          <span>{organizations.find((item) => item.id === organizationId)?.name}</span>
          <button
            type="button"
            aria-expanded={showSetup}
            aria-controls="interview-pickers"
            onClick={() => setShowSetup((current) => !current)}
          >
            {showSetup ? "Hide selection" : "Change assessment"}
          </button>
        </div>
      )}

      <div
        id="interview-pickers"
        className="interview-pickers"
        hidden={Boolean(interview) && !showSetup}
      >
        <label>
          Organization
          <select
            value={organizationId}
            onChange={changeOrganization}
            disabled={!organizationsLoaded || Boolean(organizationsError)}
          >
            <option value="">Select an organization</option>
            {organizations.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Assessment
          <select
            value={assessmentId}
            onChange={changeAssessment}
            disabled={!organizationId || !assessmentsLoaded || Boolean(organizationsError)}
          >
            <option value="">Select an assessment</option>
            {assessments.map((item) => (
              <option key={item.id} value={item.id}>
                {item.title} · {assessmentStatusLabel(item.status)}
              </option>
            ))}
          </select>
        </label>
        <button
          className="primary-button"
          type="button"
          onClick={startInterview}
          disabled={!canOpen}
        >
          {openLabel}
        </button>
      </div>

      {proposalReviewRequired && (
        <AnswerProposalReview
          key={selectionKey}
          organizationId={organizationId}
          assessmentId={assessmentId}
          sessionId={sessionId}
          accessToken={accessToken}
          onBlockingChange={(blocking) => {
            setProposalReviewState({ key: selectionKey, blocking });
          }}
        />
      )}

      {selectedAssessment && interviewStatus && (
        <p className="interview-hint">Interview status: {interviewStatus}</p>
      )}

      {organizationsLoaded && !organizationsError && !error && organizations.length === 0 && (
        <p className="interview-hint">You are not a member of any organization yet.</p>
      )}
      {organizationId &&
        assessmentsLoaded &&
        !organizationsError &&
        !assessmentsError &&
        !error &&
        assessments.length === 0 && (
          <p className="interview-hint">This organization has no assessments yet.</p>
        )}
      {selectedAssessment && !acceptsInterviews(selectedAssessment) && (
        <p className="interview-hint">
          {selectedAssessment.status === "completed"
            ? "This assessment is completed and no longer accepts interview answers."
            : "Only assessments that are in progress or awaiting review accept interview answers."}
        </p>
      )}

      {interview && (
        <InterviewConversation
          key={`${interview.organizationId}:${interview.assessmentId}:${interview.openedAt}`}
          organizationId={interview.organizationId}
          assessmentId={interview.assessmentId}
          interview={interview.data}
          participantName={participantName}
          onSessionClosed={markSessionClosed}
          accessToken={accessToken}
        />
      )}
    </section>
  );
}
