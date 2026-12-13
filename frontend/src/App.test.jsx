import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App.jsx";
import { checkApiHealth } from "./api/client.js";
import { getOrganization, listOrganizations } from "./features/organizations/api.js";

const { authMock } = vi.hoisted(() => ({
  authMock: {
    user: null,
    isLoading: false,
    authError: "",
    signIn: vi.fn(),
    signInWithGoogle: vi.fn(),
    signOut: vi.fn(),
    isSupabaseConfigured: true,
  },
}));

vi.mock("./auth/AuthProvider.jsx", () => ({
  useAuth: () => authMock,
}));

vi.mock("./features/reports/ReportWorkspace.jsx", () => ({
  default: () => <div>Report workspace</div>,
}));

vi.mock("./api/client.js", () => ({
  checkApiHealth: vi.fn().mockResolvedValue({}),
}));

vi.mock("./features/organizations/api.js", () => ({
  listOrganizations: vi.fn(),
  getOrganization: vi.fn().mockResolvedValue(null),
  listMyInvitations: vi.fn().mockResolvedValue([]),
  listIndustrySectors: vi.fn().mockResolvedValue([]),
  listOrganizationSizes: vi.fn().mockResolvedValue([]),
  createOrganization: vi.fn(),
  createInvitation: vi.fn(),
  acceptInvitation: vi.fn(),
  uploadEvidence: vi.fn(),
}));

describe("App sign-in options", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    Object.assign(authMock, {
      user: null,
      isLoading: false,
      authError: "",
      isSupabaseConfigured: true,
    });
    vi.clearAllMocks();
    getOrganization.mockResolvedValue(null);
    window.history.replaceState({}, "", "/");
    listOrganizations.mockResolvedValue([
      { id: "alpha", name: "Alpha", sector: "Other", size: "Unknown", role: "consultant" },
      { id: "beta", name: "Beta", sector: "Other", size: "Unknown", role: "consultant" },
    ]);
  });

  it("restores the signed-in user's workspace after refresh and clears it on sign-out", async () => {
    window.sessionStorage.setItem(
      "agrc.workspace-selection:member",
      JSON.stringify({
        view: "reports",
        organizationId: "alpha",
        interviewAssessmentId: "",
      }),
    );
    authMock.user = {
      id: "member",
      accessToken: "token",
      email: "member@example.com",
      is_platform_admin: true,
    };
    render(<App />);
    expect(await screen.findByRole("button", { name: "Reports" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(window.sessionStorage.getItem("agrc.workspace-selection:member")).toBeNull();
  });

  it("checks service availability periodically without showing a header indicator", async () => {
    vi.useFakeTimers();
    try {
      checkApiHealth
        .mockResolvedValueOnce({})
        .mockRejectedValueOnce(new Error("offline"))
        .mockResolvedValueOnce({});
      authMock.user = { id: "member", accessToken: "token", email: "member@example.com" };
      const { unmount } = render(<App />);
      await act(async () => {});
      expect(
        screen.queryByText(/API connected|Checking API|API unavailable/),
      ).not.toBeInTheDocument();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(15000);
      });
      expect(screen.queryByRole("button", { name: "API unavailable" })).not.toBeInTheDocument();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(15000);
      });
      expect(
        screen.queryByText(/API connected|Checking API|API unavailable/),
      ).not.toBeInTheDocument();
      unmount();
      const calls = checkApiHealth.mock.calls.length;
      await act(async () => {
        await vi.advanceTimersByTimeAsync(15000);
      });
      expect(checkApiHealth).toHaveBeenCalledTimes(calls);
    } finally {
      vi.useRealTimers();
    }
  });

  it("pauses health polling in a hidden tab and checks immediately when visible", async () => {
    vi.useFakeTimers();
    const originalHidden = Object.getOwnPropertyDescriptor(document, "hidden");
    try {
      Object.defineProperty(document, "hidden", { configurable: true, value: false });
      const { unmount } = render(<App />);
      await act(async () => {});
      expect(checkApiHealth).toHaveBeenCalledTimes(1);

      Object.defineProperty(document, "hidden", { configurable: true, value: true });
      fireEvent(document, new Event("visibilitychange"));
      await act(async () => vi.advanceTimersByTimeAsync(45000));
      expect(checkApiHealth).toHaveBeenCalledTimes(1);

      Object.defineProperty(document, "hidden", { configurable: true, value: false });
      fireEvent(document, new Event("visibilitychange"));
      await act(async () => {});
      expect(checkApiHealth).toHaveBeenCalledTimes(2);
      unmount();
    } finally {
      if (originalHidden) Object.defineProperty(document, "hidden", originalHidden);
      vi.useRealTimers();
    }
  });

  it("shows Google sign-in as pending and prevents starting OAuth", () => {
    render(<App />);

    const googleButton = screen.getByRole("button", {
      name: "Continue with Google, pending configuration",
    });

    expect(googleButton).toBeDisabled();
    expect(screen.getByText("Pending")).toBeInTheDocument();

    fireEvent.click(googleButton);

    expect(authMock.signInWithGoogle).not.toHaveBeenCalled();
  });

  it("toggles password visibility without submitting or changing the password", async () => {
    render(<App />);
    await act(async () => {});

    const password = screen.getByLabelText("Password", { exact: true });
    expect(password).toHaveAttribute("type", "password");
    fireEvent.change(password, { target: { value: "example-password" } });

    fireEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(password).toHaveAttribute("type", "text");
    expect(password).toHaveValue("example-password");

    fireEvent.click(screen.getByRole("button", { name: "Hide password" }));
    expect(password).toHaveAttribute("type", "password");
    expect(password).toHaveValue("example-password");
    expect(authMock.signIn).not.toHaveBeenCalled();
  });

  it("shows signed-out visitors the landing page without the workspace navigation", async () => {
    const { container } = render(<App />);
    await act(async () => {});

    expect(container.querySelector(".app-rail")).toBeNull();
    expect(screen.queryByRole("button", { name: "Assessments" })).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 1, name: /run as a conversation/ }),
    ).toBeInTheDocument();
    const signIn = screen.getByRole("region", { name: "Sign in to your workspace" });
    expect(within(signIn).getByLabelText("Email address")).toBeInTheDocument();
    expect(within(signIn).getByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^API / })).not.toBeInTheDocument();
    expect(container).not.toHaveTextContent(/API|FastAPI|Supabase|health check/);
  });

  it("explains an unreachable service in plain language and lets the visitor retry", async () => {
    checkApiHealth.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({});
    const { container } = render(<App />);

    const notice = await screen.findByText(/can't be reached right now/);
    expect(container).not.toHaveTextContent(/API|FastAPI/);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    await act(async () => {});
    expect(checkApiHealth).toHaveBeenCalledTimes(2);
    expect(notice).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
  });

  it("shows a standalone loading state while the session is restored", () => {
    authMock.isLoading = true;
    const { container } = render(<App />);

    expect(screen.getByRole("status")).toHaveTextContent("Loading secure workspace…");
    expect(container.querySelector(".app-rail")).toBeNull();
    expect(container.querySelector(".landing")).toBeNull();
  });

  it("treats a session without an access token as signed out", () => {
    authMock.user = { id: "member", email: "member@example.com" };
    const { container } = render(<App />);

    expect(container.querySelector(".app-rail")).toBeNull();
    expect(screen.getByRole("region", { name: "Sign in to your workspace" })).toBeInTheDocument();
  });

  it("keeps the workspace navigation for signed-in users", () => {
    authMock.user = { id: "member", accessToken: "token", email: "member@example.com" };
    const { container } = render(<App />);

    expect(container.querySelector(".app-rail")).not.toBeNull();
    expect(container.querySelector(".landing")).toBeNull();
    expect(screen.getByRole("button", { name: "Assessments" })).toBeEnabled();
  });

  it("preserves the selected workspace when navigating to the legacy evidence URL and back", async () => {
    authMock.user = { accessToken: "token", email: "member@example.com" };
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: /Beta/ }));
    window.history.pushState({}, "", "/evidence?organization_id=beta");
    window.dispatchEvent(new PopStateEvent("popstate"));
    expect(await screen.findByRole("combobox")).toHaveValue("beta");
    fireEvent.click(screen.getByRole("link", { name: /Back to workspaces/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Beta" })).toBeInTheDocument();
  });

  it("shows the account role for the selected workspace and updates it on a switch", async () => {
    authMock.user = { id: "member", accessToken: "token", email: "member@example.com" };
    getOrganization.mockImplementation(async (id) => ({
      name: id === "alpha" ? "Alpha" : "Beta",
      role: id === "alpha" ? "consultant" : "representative",
    }));
    render(<App />);

    expect(
      screen.getByText("member@example.com", { selector: ".account-email" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("Consultant", { selector: ".account-role" }),
    ).toBeInTheDocument();

    fireEvent.click(await screen.findByRole("button", { name: /Beta/ }));
    expect(
      await screen.findByText("Representative", { selector: ".account-role" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Consultant", { selector: ".account-role" })).not.toBeInTheDocument();
    expect(
      screen.getByText("Beta", { selector: ".organization-context-name" }),
    ).toBeInTheDocument();

    window.history.pushState({}, "", "/evidence?organization_id=beta");
    window.dispatchEvent(new PopStateEvent("popstate"));
    expect(await screen.findByRole("combobox")).toHaveValue("beta");
    fireEvent.click(screen.getByRole("button", { name: "Change organization" }));
    expect(await screen.findByRole("button", { name: /Beta/ })).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("requires organization selection when opening evidence without context", async () => {
    window.history.replaceState({}, "", "/evidence");
    authMock.user = { accessToken: "token", email: "member@example.com" };
    render(<App />);
    expect(await screen.findByRole("combobox")).toHaveValue("");
    expect(screen.getByRole("button", { name: /Drag and drop files here/ })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
  });
});
