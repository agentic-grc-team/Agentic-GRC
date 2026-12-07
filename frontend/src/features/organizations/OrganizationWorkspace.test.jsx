import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import OrganizationWorkspace from "./OrganizationWorkspace.jsx";
import {
  acceptInvitation,
  createInvitation,
  createOrganization,
  listIndustrySectors,
  listMyInvitations,
  listOrganizations,
  listOrganizationSizes,
} from "./api.js";

vi.mock("./api.js", () => ({
  acceptInvitation: vi.fn(),
  createInvitation: vi.fn(),
  createOrganization: vi.fn(),
  listIndustrySectors: vi.fn(),
  listMyInvitations: vi.fn(),
  listOrganizations: vi.fn(),
  listOrganizationSizes: vi.fn(),
  listMembers: vi.fn(() => Promise.resolve([])),
  updateMember: vi.fn(),
  removeMember: vi.fn(),
}));

const existingOrganization = {
  id: "existing-org-id",
  name: "Northstar Health",
  sector_code: "healthcare",
  sector: "Healthcare",
  size_code: "mid-market",
  size: "250–500 employees",
  role: "administrator",
};
const sectors = [{ code: "healthcare", label: "Healthcare" }];
const sizes = [{ code: "mid-market", label: "250–500 employees" }];

describe("OrganizationWorkspace", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listOrganizations.mockResolvedValue([]);
    listMyInvitations.mockResolvedValue([]);
    listIndustrySectors.mockResolvedValue(sectors);
    listOrganizationSizes.mockResolvedValue(sizes);
  });

  it("requires an explicit duplicate choice before retrying organization creation", async () => {
    createOrganization
      .mockRejectedValueOnce({
        status: 409,
        body: {
          detail: { code: "duplicate_name_requires_confirmation", matches: [existingOrganization] },
        },
      })
      .mockResolvedValueOnce({ ...existingOrganization, id: "new-org-id" });
    listOrganizations
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([{ ...existingOrganization, id: "new-org-id" }]);

    render(<OrganizationWorkspace accessToken="test-token" isPlatformAdmin />);
    await screen.findByRole("heading", { name: "Set up an organization" });
    fireEvent.change(screen.getByLabelText(/Organization name/), {
      target: { value: "Northstar Health" },
    });
    fireEvent.change(screen.getByLabelText(/Sector/), { target: { value: "healthcare" } });
    fireEvent.change(screen.getByLabelText(/Organization size/), {
      target: { value: "mid-market" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Create workspace/ }));

    const confirmButton = await screen.findByRole("button", {
      name: "Confirm separate workspace for Northstar Health",
    });
    expect(createOrganization).toHaveBeenCalledTimes(1);

    fireEvent.click(confirmButton);
    await waitFor(() => expect(createOrganization).toHaveBeenCalledTimes(2));
    expect(createOrganization).toHaveBeenLastCalledWith(
      {
        name: "Northstar Health",
        sector_code: "healthcare",
        size_code: "mid-market",
        confirm_duplicate_of: "existing-org-id",
      },
      "test-token",
    );
    expect(await screen.findByText(/starts empty/)).toBeInTheDocument();
  });

  it("offers a consultant or representative invitation role", async () => {
    listOrganizations.mockResolvedValue([existingOrganization]);

    render(<OrganizationWorkspace accessToken="test-token" />);

    const inviteRole = await screen.findByLabelText("Role");
    expect(
      within(inviteRole)
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toEqual(["Consultant", "Representative"]);
    expect(screen.getByRole("button", { name: /Send invitation/ })).toBeInTheDocument();
  });

  it("shows member management to an organization administrator only", async () => {
    listOrganizations.mockResolvedValue([existingOrganization]);
    const { unmount } = render(
      <OrganizationWorkspace accessToken="test-token" currentUserId="user-1" />,
    );
    expect(
      await screen.findByRole("heading", { name: "Organization members" }),
    ).toBeInTheDocument();
    unmount();

    listOrganizations.mockResolvedValue([{ ...existingOrganization, role: "consultant" }]);
    render(<OrganizationWorkspace accessToken="test-token" currentUserId="user-1" />);
    await screen.findAllByRole("heading", { name: "Northstar Health" });
    expect(screen.queryByRole("heading", { name: "Organization members" })).not.toBeInTheDocument();
  });

  it("lets a platform administrator manage members where they are not an administrator", async () => {
    listOrganizations.mockResolvedValue([{ ...existingOrganization, role: "consultant" }]);
    render(
      <OrganizationWorkspace accessToken="test-token" currentUserId="user-1" isPlatformAdmin />,
    );

    expect(
      await screen.findByRole("heading", { name: "Organization members" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Invite a teammate" })).toBeInTheDocument();
  });

  it("shows an overview instead of onboarding instructions to a representative", async () => {
    listOrganizations.mockResolvedValue([{ ...existingOrganization, role: "representative" }]);

    render(<OrganizationWorkspace accessToken="test-token" />);

    expect(
      await screen.findByRole("region", { name: "Organization overview" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/answer interview questions, provide requested evidence/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/continue its interview or view an available report/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Create an assessment in Assessments/i)).not.toBeInTheDocument();
  });

  it("sends a consultant invitation and reports the seven-day activation link", async () => {
    listOrganizations.mockResolvedValue([existingOrganization]);
    createInvitation.mockResolvedValue({ email: "teammate@example.com" });

    render(<OrganizationWorkspace accessToken="test-token" />);

    fireEvent.change(await screen.findByLabelText("Teammate email address"), {
      target: { value: "teammate@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Send invitation/ }));

    expect(createInvitation).toHaveBeenCalledWith(
      existingOrganization.id,
      "teammate@example.com",
      "consultant",
      "test-token",
    );
    expect(
      await screen.findByText(/invitation email was sent.*expires in seven days/i),
    ).toBeInTheDocument();
  });

  it("offers a retry instead of an empty workspace when loading fails", async () => {
    listOrganizations.mockRejectedValueOnce(new Error("Network unavailable"));
    listOrganizations.mockResolvedValueOnce([existingOrganization]);

    render(<OrganizationWorkspace accessToken="test-token" isPlatformAdmin />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Network unavailable");
    expect(screen.queryByText("No workspaces yet")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Create workspace/ })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry loading workspaces" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Northstar Health" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(listOrganizations).toHaveBeenCalledTimes(2);
  });

  it("retries only the refresh when organization creation already succeeded", async () => {
    listOrganizations
      .mockResolvedValueOnce([])
      .mockRejectedValueOnce(new Error("Refresh failed"))
      .mockResolvedValueOnce([existingOrganization]);
    createOrganization.mockResolvedValueOnce(existingOrganization);

    render(<OrganizationWorkspace accessToken="test-token" isPlatformAdmin />);
    await screen.findByRole("heading", { name: "Set up an organization" });
    fireEvent.change(screen.getByLabelText(/Organization name/), {
      target: { value: "Northstar Health" },
    });
    fireEvent.change(screen.getByLabelText(/Sector/), { target: { value: "healthcare" } });
    fireEvent.change(screen.getByLabelText(/Organization size/), {
      target: { value: "mid-market" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Create workspace/ }));

    expect(
      await screen.findByText(/was created successfully. Do not create it again/),
    ).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Refresh failed");
    expect(screen.queryByRole("button", { name: /Create workspace/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry loading workspaces" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Northstar Health" }),
    ).toBeInTheDocument();
    expect(createOrganization).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("retries only the refresh when invitation acceptance already succeeded", async () => {
    const invitation = {
      id: "invitation-id",
      organization_id: existingOrganization.id,
      organization_name: existingOrganization.name,
      expires_at: "2026-12-01T00:00:00Z",
    };
    listMyInvitations.mockResolvedValueOnce([invitation]).mockResolvedValue([]);
    listOrganizations
      .mockResolvedValueOnce([])
      .mockRejectedValueOnce(new Error("Refresh failed"))
      .mockResolvedValueOnce([existingOrganization]);
    acceptInvitation.mockResolvedValueOnce({ organization_id: existingOrganization.id });

    render(<OrganizationWorkspace accessToken="test-token" />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept" }));
    expect(await screen.findByText(/joined the organization successfully/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Accept" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry loading workspaces" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Northstar Health" }),
    ).toBeInTheDocument();
    expect(acceptInvitation).toHaveBeenCalledTimes(1);
  });

  it("accepts a pending invitation and refreshes the organization list", async () => {
    const invitation = {
      id: "invitation-id",
      organization_id: "invited-org-id",
      organization_name: "Invited Client",
      expires_at: "2026-12-01T00:00:00Z",
    };
    const invitedOrganization = {
      ...existingOrganization,
      id: "invited-org-id",
      name: "Invited Client",
      role: "consultant",
    };
    listMyInvitations.mockResolvedValueOnce([invitation]).mockResolvedValueOnce([]);
    listOrganizations.mockResolvedValueOnce([]).mockResolvedValueOnce([invitedOrganization]);
    acceptInvitation.mockResolvedValue({ invitation_id: invitation.id });

    render(<OrganizationWorkspace accessToken="test-token" />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept" }));

    await waitFor(() => {
      expect(acceptInvitation).toHaveBeenCalledWith(invitation.id, "test-token");
      expect(listOrganizations).toHaveBeenCalledTimes(2);
    });
    expect(
      await screen.findByText(
        "You joined the organization. It is now available in your workspace list.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Invited Client" })).toBeInTheDocument();
  });
});
