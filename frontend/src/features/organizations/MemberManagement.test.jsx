import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import MemberManagement from "./MemberManagement.jsx";
import { addMember, listMembers, removeMember, updateMember } from "./api.js";

vi.mock("./api.js", () => ({
  addMember: vi.fn(),
  listMembers: vi.fn(),
  removeMember: vi.fn(),
  updateMember: vi.fn(),
}));

const admin = {
  id: "membership-admin",
  organization_id: "org-1",
  user_id: "user-admin",
  email: "admin@example.com",
  role: "administrator",
  status: "active",
};
const consultant = {
  id: "membership-consultant",
  organization_id: "org-1",
  user_id: "user-consultant",
  email: "consultant@example.com",
  role: "consultant",
  status: "active",
};

function renderMembers() {
  return render(<MemberManagement organizationId="org-1" accessToken="token" currentUserId="user-admin" />);
}

function rowFor(email) {
  return screen.getByText(new RegExp(email), { selector: "strong" }).closest("li");
}

describe("MemberManagement", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listMembers.mockResolvedValue([admin, consultant]);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("lists members and hides controls on the current user's own membership", async () => {
    renderMembers();
    await screen.findByText("consultant@example.com", { selector: "strong" });

    const ownRow = rowFor("admin@example.com");
    expect(within(ownRow).getByText(/\(you\)/)).toBeInTheDocument();
    expect(within(ownRow).queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
    expect(within(rowFor("consultant@example.com")).getByRole("button", { name: "Remove" })).toBeInTheDocument();
    expect(listMembers).toHaveBeenCalledWith("org-1", "token");
  });

  it("adds an existing user with the selected role and refreshes the list", async () => {
    addMember.mockResolvedValue({ ...consultant, id: "m-new", email: "new@example.com", role: "representative" });
    renderMembers();
    await screen.findByText("consultant@example.com", { selector: "strong" });

    fireEvent.change(screen.getByLabelText("Existing user email address"), { target: { value: " new@example.com " } });
    fireEvent.change(screen.getByLabelText("Role for the new member"), { target: { value: "representative" } });
    fireEvent.click(screen.getByRole("button", { name: "Add member" }));

    await screen.findByText("new@example.com was added as a representative.");
    expect(addMember).toHaveBeenCalledWith("org-1", "new@example.com", "representative", "token");
    expect(listMembers).toHaveBeenCalledTimes(2);
  });

  it("shows the backend reason when an add is rejected", async () => {
    addMember.mockRejectedValue(Object.assign(new Error("No active account uses this email. Send an invitation instead."), { status: 404 }));
    renderMembers();
    await screen.findByText("consultant@example.com", { selector: "strong" });

    fireEvent.change(screen.getByLabelText("Existing user email address"), { target: { value: "nobody@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Add member" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Send an invitation instead.");
  });

  it("changes a role and suspends a member", async () => {
    updateMember.mockResolvedValue({});
    renderMembers();
    await screen.findByText("consultant@example.com", { selector: "strong" });

    fireEvent.change(screen.getByLabelText("Role for consultant@example.com"), { target: { value: "administrator" } });
    await waitFor(() =>
      expect(updateMember).toHaveBeenCalledWith("org-1", "membership-consultant", { role: "administrator" }, "token"),
    );
    await screen.findByText("consultant@example.com is now an administrator.");

    fireEvent.click(within(rowFor("consultant@example.com")).getByRole("button", { name: "Suspend" }));
    await waitFor(() =>
      expect(updateMember).toHaveBeenCalledWith("org-1", "membership-consultant", { status: "suspended" }, "token"),
    );
  });

  it("asks for confirmation before removing and shows a last-administrator conflict", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    removeMember.mockRejectedValue(
      Object.assign(new Error("The organization must keep at least one active administrator."), { status: 409 }),
    );
    renderMembers();
    await screen.findByText("consultant@example.com", { selector: "strong" });

    const removeButton = within(rowFor("consultant@example.com")).getByRole("button", { name: "Remove" });
    fireEvent.click(removeButton);
    expect(removeMember).not.toHaveBeenCalled();

    fireEvent.click(removeButton);
    expect(await screen.findByRole("alert")).toHaveTextContent("at least one active administrator");
    expect(removeMember).toHaveBeenCalledWith("org-1", "membership-consultant", "token");
    expect(confirm).toHaveBeenCalledTimes(2);
  });
});
