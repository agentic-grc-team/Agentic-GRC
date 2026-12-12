import { useEffect, useRef, useState } from "react";

import { checkApiHealth } from "./api/client.js";
import { useAuth } from "./auth/AuthProvider.jsx";
import InvitationActivation from "./auth/InvitationActivation.jsx";
import EvidencePage from "./features/organizations/EvidencePage.jsx";
import OrganizationWorkspace from "./features/organizations/OrganizationWorkspace.jsx";
import { getOrganization } from "./features/organizations/api.js";
import ExpertReviewWorkspace from "./features/expertReviews/ExpertReviewWorkspace.jsx";
import InterviewWorkspace from "./features/interviews/InterviewWorkspace.jsx";
import ReportWorkspace from "./features/reports/ReportWorkspace.jsx";
import ReportVerification from "./features/reports/ReportVerification.jsx";
import AssessmentWorkspace from "./features/assessments/AssessmentWorkspace.jsx";
import LandingPage from "./features/landing/LandingPage.jsx";
import BrandLockup from "./components/BrandLockup.jsx";
import { currentAppPath, toBrowserPath } from "./basePath.js";
import { clearInterviewDrafts } from "./features/interviews/draftStorage.js";
import { clearWorkspace, readWorkspace, saveWorkspace } from "./features/workspaceSelection.js";

const EVIDENCE_PATH = "/evidence";
const organizationRoleLabels = {
  administrator: "Administrator",
  consultant: "Consultant",
  representative: "Representative",
};

function AccountChip({ user, organizationId, organization, onOpenOrganizations }) {
  const role = user.is_platform_admin
    ? "Platform administrator"
    : organizationRoleLabels[organization?.role];

  return (
    <>
      <div className="organization-context">
        {organization?.name && (
          <span className="organization-context-name">
            <span className="sr-only">Active organization: </span>
            {organization.name}
          </span>
        )}
        {onOpenOrganizations && (
          <button
            className="organization-context-button"
            type="button"
            onClick={onOpenOrganizations}
          >
            {organizationId ? "Change organization" : "Choose organization"}
          </button>
        )}
      </div>
      <div className="account-chip" title={user.email}>
        <span className="account-email">{user.email}</span>
        {role && <span className="account-role">{role}</span>}
      </div>
    </>
  );
}

function ApiStatus({ status, onRetry }) {
  const labels = {
    checking: "Checking API",
    online: "API connected",
    offline: "API unavailable",
  };
  return (
    <button
      className={`api-status status-${status}`}
      type="button"
      onClick={status === "offline" ? onRetry : undefined}
      disabled={status !== "offline"}
      aria-live="polite"
    >
      <span className="status-indicator" />
      {labels[status]}
    </button>
  );
}

function LoginPanel({ authError, onSignIn, isSupabaseConfigured, apiStatus, onRetryApi }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setShowPassword(false);
    setIsSubmitting(true);
    try {
      await onSignIn(email, password);
    } catch {
      setPassword("");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <section className="login-panel" aria-labelledby="login-title">
      <h2 id="login-title">Sign in to your workspace</h2>
      <p className="login-description">Use the email address linked to your platform account.</p>
      {authError && (
        <p className="inline-error" role="alert">
          {authError}
        </p>
      )}
      <form className="login-form" onSubmit={submit}>
        <label>
          Email address
          <input
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            autoComplete="email"
            maxLength={320}
            required
            disabled={!isSupabaseConfigured}
          />
        </label>
        <div className="login-password-field">
          <label htmlFor="login-password">Password</label>
          <div className="login-password-control">
            <input
              id="login-password"
              type={showPassword ? "text" : "password"}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              maxLength={128}
              required
              disabled={!isSupabaseConfigured}
            />
            <button
              className="login-password-toggle"
              type="button"
              aria-controls="login-password"
              aria-label={showPassword ? "Hide password" : "Show password"}
              onClick={() => setShowPassword((current) => !current)}
              disabled={!isSupabaseConfigured || isSubmitting}
            >
              <svg
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.75"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
                focusable="false"
              >
                {showPassword ? (
                  <>
                    <path d="M3 3l18 18M10.6 10.6a2 2 0 0 0 2.8 2.8" />
                    <path d="M9.9 5.2A10.8 10.8 0 0 1 12 5c6 0 10 7 10 7a17 17 0 0 1-3 3.7M6.2 6.2C3.6 8.3 2 12 2 12s4 7 10 7a9.9 9.9 0 0 0 5.1-1.7" />
                  </>
                ) : (
                  <>
                    <path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7-10-7-10-7Z" />
                    <circle cx="12" cy="12" r="3" />
                  </>
                )}
              </svg>
            </button>
          </div>
        </div>
        <button
          className="primary-button sign-in-button"
          type="submit"
          disabled={isSubmitting || !isSupabaseConfigured}
        >
          {isSubmitting ? "Signing in…" : "Sign in"}
          {!isSubmitting && <span aria-hidden="true">→</span>}
        </button>
      </form>
      <div className="login-divider">
        <span>OR</span>
      </div>
      <button
        className="secondary-button google-sign-in-button"
        type="button"
        disabled
        aria-label="Continue with Google, pending configuration"
      >
        <span className="google-mark" aria-hidden="true">
          G
        </span>
        <span>Continue with Google</span>
        <span className="google-pending-tag">Pending</span>
      </button>
      <p className="login-help">New here? Ask your organization administrator for an invitation.</p>
      {apiStatus === "offline" && (
        <div className="login-service-notice" role="status">
          <p>
            Agentic GRC can't be reached right now, so signing in may not work. Please try again in
            a few minutes.
          </p>
          <button className="secondary-button" type="button" onClick={onRetryApi}>
            Try again
          </button>
        </div>
      )}
    </section>
  );
}

function App() {
  const { user, isLoading, authError, signIn, signOut, isSupabaseConfigured } = useAuth();
  const [apiStatus, setApiStatus] = useState("checking");
  const [healthRetry, setHealthRetry] = useState(0);
  const [currentView, setCurrentView] = useState("organizations");
  const [pathname, setPathname] = useState(currentAppPath);
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const [reviewOrganizationId, setReviewOrganizationId] = useState("");
  const [interviewAssessmentId, setInterviewAssessmentId] = useState("");
  const [organizationContext, setOrganizationContext] = useState(null);
  const [workspaceOwner, setWorkspaceOwner] = useState(null);
  // The account last signed in to this tab. It outlives an expired session, so signing in again
  // as the same person continues where they left off, while another account starts fresh.
  const lastUserIdRef = useRef(null);
  const isEvidencePage = pathname === EVIDENCE_PATH;
  const isExpertReview = !isEvidencePage && currentView === "expert-reviews";
  const headerOrganizationId = isExpertReview
    ? reviewOrganizationId || selectedOrganizationId
    : selectedOrganizationId;
  const organization =
    organizationContext?.id === headerOrganizationId ? organizationContext.data : null;
  const isRepresentative = !user?.is_platform_admin && organization?.role === "representative";
  const isAdministrator = Boolean(
    user && (user.is_platform_admin || organization?.role === "administrator"),
  );
  const roleClass = isAdministrator
    ? "role-administrator"
    : isRepresentative
      ? "role-representative"
      : user && organization?.role === "consultant"
        ? "role-consultant"
        : "";
  const isRoleLoading = Boolean(
    headerOrganizationId &&
    organizationContext?.id !== headerOrganizationId &&
    !user?.is_platform_admin,
  );

  useEffect(() => {
    if (!user?.accessToken || !headerOrganizationId) return undefined;
    let active = true;
    getOrganization(headerOrganizationId, user.accessToken)
      .then((data) => {
        if (active) setOrganizationContext({ id: headerOrganizationId, data });
      })
      .catch(() => {
        if (active) setOrganizationContext({ id: headerOrganizationId, data: null });
      });
    return () => {
      active = false;
    };
  }, [user?.accessToken, headerOrganizationId]);

  useEffect(() => {
    if (isRepresentative && currentView === "expert-reviews") setCurrentView("assessments");
  }, [isRepresentative, currentView]);

  useEffect(() => {
    const syncPath = () => setPathname(currentAppPath());
    window.addEventListener("popstate", syncPath);
    return () => window.removeEventListener("popstate", syncPath);
  }, []);

  useEffect(() => {
    if (!isExpertReview) setReviewOrganizationId("");
  }, [isExpertReview]);

  function navigate(path) {
    window.history.pushState({}, "", toBrowserPath(path));
    setPathname(currentAppPath());
  }

  function showView(view) {
    setCurrentView(view);
    if (isEvidencePage) {
      navigate("/");
    }
  }

  function refreshApiStatus() {
    setApiStatus("checking");
    setHealthRetry((count) => count + 1);
  }

  useEffect(() => {
    let active = true;
    let nextCheck;
    let timeout;
    let controller;
    let generation = 0;

    async function check() {
      if (document.hidden) return;
      const checkGeneration = generation;
      controller = new AbortController();
      const currentController = controller;
      const timeoutId = setTimeout(() => currentController.abort(), 5000);
      timeout = timeoutId;
      try {
        await checkApiHealth({ signal: currentController.signal });
        if (active && !document.hidden && checkGeneration === generation) setApiStatus("online");
      } catch {
        if (active && !document.hidden && checkGeneration === generation) setApiStatus("offline");
      } finally {
        clearTimeout(timeoutId);
        if (active && !document.hidden && checkGeneration === generation)
          nextCheck = setTimeout(check, 15000);
      }
    }

    function onVisibilityChange() {
      generation += 1;
      if (document.hidden) {
        clearTimeout(nextCheck);
        clearTimeout(timeout);
        controller?.abort();
      } else {
        clearTimeout(nextCheck);
        void check();
      }
    }

    document.addEventListener("visibilitychange", onVisibilityChange);
    void check();
    return () => {
      active = false;
      document.removeEventListener("visibilitychange", onVisibilityChange);
      clearTimeout(nextCheck);
      clearTimeout(timeout);
      controller?.abort();
    };
  }, [healthRetry]);

  useEffect(() => {
    if (currentAppPath() === "/auth/callback" && !isLoading && user) {
      window.history.replaceState({}, document.title, toBrowserPath("/"));
    }
  }, [isLoading, user]);

  function resetWorkspace() {
    setSelectedOrganizationId("");
    setReviewOrganizationId("");
    setInterviewAssessmentId("");
    setOrganizationContext(null);
    setCurrentView("organizations");
    if (currentAppPath() !== "/") {
      navigate("/");
    }
  }

  useEffect(() => {
    if (!user?.id) return;
    const previousUserId = lastUserIdRef.current;
    lastUserIdRef.current = user.id;
    if (previousUserId && previousUserId !== user.id) {
      clearWorkspace(previousUserId);
      resetWorkspace();
      clearInterviewDrafts();
    } else {
      const saved = readWorkspace(user.id);
      if (saved) {
        setCurrentView(saved.view);
        setSelectedOrganizationId(saved.organizationId);
        setInterviewAssessmentId(saved.interviewAssessmentId);
      }
    }
    setWorkspaceOwner(user.id);
    // resetWorkspace only uses state setters and the current path.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  useEffect(() => {
    if (user?.id !== workspaceOwner || !workspaceOwner) return;
    saveWorkspace(workspaceOwner, {
      view: currentView,
      organizationId: selectedOrganizationId,
      interviewAssessmentId,
    });
  }, [user?.id, workspaceOwner, currentView, selectedOrganizationId, interviewAssessmentId]);

  function openInterview(organizationId, assessmentId) {
    setSelectedOrganizationId(organizationId);
    setInterviewAssessmentId(assessmentId);
    showView("interview");
  }

  function handleSignOut() {
    clearWorkspace(user?.id);
    lastUserIdRef.current = null;
    setWorkspaceOwner(null);
    resetWorkspace();
    void signOut();
  }

  const verificationMatch = currentAppPath().match(/^\/verify-report\/([0-9a-f-]{36})$/i);
  if (verificationMatch) {
    return <ReportVerification reportId={verificationMatch[1]} />;
  }

  if (currentAppPath() === "/invite/accept") {
    return <InvitationActivation />;
  }

  if (currentAppPath() === "/auth/callback" && isLoading) {
    return (
      <div className="loading-screen" role="status">
        <span className="loading-orb" />
        Completing secure sign-in…
      </div>
    );
  }

  if (!user?.accessToken) {
    if (isLoading) {
      return (
        <div className="loading-screen loading-screen-standalone" role="status">
          <span className="loading-orb" />
          Loading secure workspace…
        </div>
      );
    }
    return (
      <LandingPage>
        <LoginPanel
          authError={authError}
          onSignIn={signIn}
          isSupabaseConfigured={isSupabaseConfigured}
          apiStatus={apiStatus}
          onRetryApi={refreshApiStatus}
        />
      </LandingPage>
    );
  }

  return (
    <main
      className={`app-shell ${currentView === "interview" ? "is-interview-active" : ""} ${roleClass}`}
    >
      <aside className="app-rail">
        <BrandLockup />

        <div className="rail-divider" />
        <p className="rail-label">WORKSPACE</p>
        {!isRepresentative && !isRoleLoading && (
          <button
            className={`rail-navigation-item ${!isEvidencePage && currentView === "organizations" ? "is-active" : ""}`}
            type="button"
            onClick={() => showView("organizations")}
            disabled={!user?.accessToken}
            aria-label="Client onboarding"
            title="Client onboarding"
            aria-current={!isEvidencePage && currentView === "organizations" ? "page" : undefined}
          >
            <span className="rail-current-icon" aria-hidden="true">
              ⌂
            </span>
            <span>Client onboarding</span>
            {!isEvidencePage && currentView === "organizations" && (
              <span className="rail-active-dot" />
            )}
          </button>
        )}

        <button
          className={`rail-navigation-item ${!isEvidencePage && currentView === "assessments" ? "is-active" : ""}`}
          type="button"
          onClick={() => showView("assessments")}
          disabled={!user?.accessToken}
          aria-label="Assessments"
          title="Assessments"
          aria-current={!isEvidencePage && currentView === "assessments" ? "page" : undefined}
        >
          <span className="rail-current-icon" aria-hidden="true">
            ◇
          </span>
          <span>Assessments</span>
          {!isEvidencePage && currentView === "assessments" && <span className="rail-active-dot" />}
        </button>

        <button
          className={`rail-navigation-item ${!isEvidencePage && currentView === "interview" ? "is-active" : ""}`}
          type="button"
          onClick={() => showView("interview")}
          disabled={!user?.accessToken}
          aria-label="Interview"
          title="Interview"
          aria-current={!isEvidencePage && currentView === "interview" ? "page" : undefined}
        >
          <span className="rail-current-icon" aria-hidden="true">
            ✎
          </span>
          <span>Interview</span>
          {!isEvidencePage && currentView === "interview" && <span className="rail-active-dot" />}
        </button>

        {!isRepresentative && !isRoleLoading && (
          <button
            className={`rail-navigation-item ${!isEvidencePage && currentView === "expert-reviews" ? "is-active" : ""}`}
            type="button"
            onClick={() => showView("expert-reviews")}
            disabled={!user?.accessToken}
            aria-label="Expert reviews"
            title="Expert reviews"
            aria-current={!isEvidencePage && currentView === "expert-reviews" ? "page" : undefined}
          >
            <span className="rail-current-icon" aria-hidden="true">
              ✓
            </span>
            <span>Expert reviews</span>
            {!isEvidencePage && currentView === "expert-reviews" && (
              <span className="rail-active-dot" />
            )}
          </button>
        )}

        <button
          className={`rail-navigation-item ${!isEvidencePage && currentView === "reports" ? "is-active" : ""}`}
          type="button"
          onClick={() => showView("reports")}
          disabled={!user?.accessToken}
          aria-label="Reports"
          title="Reports"
          aria-current={!isEvidencePage && currentView === "reports" ? "page" : undefined}
        >
          <span className="rail-current-icon" aria-hidden="true">
            ▤
          </span>
          <span>Reports</span>
          {!isEvidencePage && currentView === "reports" && <span className="rail-active-dot" />}
        </button>

        <div className="rail-bottom">
          <div className="rail-help-mark" aria-hidden="true">
            ?
          </div>
          <div>
            <strong>Need a hand?</strong>
            <span>Ask your administrator</span>
          </div>
        </div>
      </aside>

      <section className="app-main">
        <header className="topbar">
          <div className="breadcrumb">
            <span>Platform</span>
            <span aria-hidden="true">/</span>
            <strong aria-current="page">
              {isEvidencePage
                ? "Evidence upload"
                : currentView === "assessments"
                  ? "Assessments"
                  : currentView === "interview"
                    ? "Interview"
                    : currentView === "reports"
                      ? "Reports"
                      : currentView === "expert-reviews"
                        ? "Expert reviews"
                        : isRepresentative
                          ? "Organizations"
                          : "Organization setup"}
            </strong>
          </div>
          <div className="topbar-actions">
            <ApiStatus status={apiStatus} onRetry={refreshApiStatus} />
            {user && (
              <>
                <AccountChip
                  key={JSON.stringify([user.id, headerOrganizationId])}
                  user={user}
                  organizationId={headerOrganizationId}
                  organization={organization}
                  onOpenOrganizations={
                    isEvidencePage || currentView !== "organizations"
                      ? () => showView("organizations")
                      : undefined
                  }
                />
                <button className="sign-out-button" type="button" onClick={handleSignOut}>
                  Sign out
                </button>
              </>
            )}
          </div>
        </header>

        {isLoading ? (
          <div className="loading-screen" role="status">
            <span className="loading-orb" />
            Loading secure workspace…
          </div>
        ) : isEvidencePage ? (
          <EvidencePage
            accessToken={user.accessToken}
            sessionId={user.id}
            onNavigate={navigate}
            onOrganizationChange={setSelectedOrganizationId}
          />
        ) : currentView === "assessments" ? (
          <AssessmentWorkspace
            key={user.id}
            accessToken={user.accessToken}
            sessionId={user.id}
            isPlatformAdmin={user.is_platform_admin}
            initialOrganizationId={selectedOrganizationId}
            onOrganizationChange={setSelectedOrganizationId}
            onStartInterview={openInterview}
          />
        ) : currentView === "reports" ? (
          <ReportWorkspace
            accessToken={user.accessToken}
            sessionId={user.id}
            initialOrganizationId={selectedOrganizationId}
            onOrganizationChange={setSelectedOrganizationId}
          />
        ) : currentView === "interview" ? (
          <InterviewWorkspace
            key={`${user.id}:${interviewAssessmentId}`}
            accessToken={user.accessToken}
            sessionId={user.id}
            initialOrganizationId={selectedOrganizationId}
            initialAssessmentId={interviewAssessmentId}
            onOrganizationChange={setSelectedOrganizationId}
            onAssessmentChange={setInterviewAssessmentId}
            participantName={user.displayName}
            canReviewAnswerProposals={isRepresentative}
            answerProposalRoleLoading={isRoleLoading}
          />
        ) : currentView === "expert-reviews" ? (
          <ExpertReviewWorkspace
            key={user.id}
            accessToken={user.accessToken}
            sessionId={user.id}
            onOrganizationChange={setReviewOrganizationId}
          />
        ) : (
          <>
            <OrganizationWorkspace
              accessToken={user.accessToken}
              isPlatformAdmin={user.is_platform_admin}
              currentUserId={user.id}
              initialOrganizationId={selectedOrganizationId}
              onOrganizationChange={setSelectedOrganizationId}
            />
          </>
        )}
      </section>
    </main>
  );
}

export default App;
