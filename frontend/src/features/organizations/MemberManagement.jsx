import { useCallback, useEffect, useState } from "react";

import { addMember, listMembers, removeMember, updateMember } from "./api.js";

const ROLE_OPTIONS = [
  { value: "consultant", label: "Consultant" },
  { value: "representative", label: "Representative" },
  { value: "administrator", label: "Administrator" },
];

function describeMemberError(error) {
  if (error?.status === 401) {
    return "Your session has expired. Sign in again to continue.";
  }
  return error?.message || "Something went wrong. Please try again.";
}

function MemberRow({ member, isCurrentUser, isBusy, onChangeRole, onToggleStatus, onRemove }) {
  const isSuspended = member.status === "suspended";
  return (
    <li className="invitation-item member-item">
      <div className="invitation-details">
        <strong>{member.email}{isCurrentUser ? " (you)" : ""}</strong>
        <span>{member.role} · {isSuspended ? "suspended" : "active"}</span>
      </div>
      {isCurrentUser ? (
        <span className="muted-copy member-self-note">Another administrator manages your access</span>
      ) : (
        <div className="member-actions">
          <label className="visually-hidden" htmlFor={`member-role-${member.id}`}>Role for {member.email}</label>
          <select
            id={`member-role-${member.id}`}
            value={member.role}
            disabled={isBusy}
            onChange={(event) => onChangeRole(member, event.target.value)}
          >
            {ROLE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
          <button className="secondary-button" type="button" disabled={isBusy} onClick={() => onToggleStatus(member)}>
            {isSuspended ? "Reactivate" : "Suspend"}
          </button>
          <button className="secondary-button" type="button" disabled={isBusy} onClick={() => onRemove(member)}>
            Remove
          </button>
        </div>
      )}
    </li>
  );
}

export default function MemberManagement({ organizationId, accessToken, currentUserId = "" }) {
  const [members, setMembers] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [busyId, setBusyId] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("consultant");
  const [isAdding, setIsAdding] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadMembers = useCallback(async () => {
    try {
      setMembers(await listMembers(organizationId, accessToken));
    } catch (loadError) {
      setError(describeMemberError(loadError));
    } finally {
      setIsLoading(false);
    }
  }, [organizationId, accessToken]);

  useEffect(() => {
    setIsLoading(true);
    setError("");
    setNotice("");
    void loadMembers();
  }, [loadMembers]);

  async function runChange(member, action, successMessage) {
    setError("");
    setNotice("");
    setBusyId(member.id);
    try {
      await action();
      await loadMembers();
      setNotice(successMessage);
    } catch (changeError) {
      setError(describeMemberError(changeError));
    } finally {
      setBusyId("");
    }
  }

  function changeRole(member, nextRole) {
    if (nextRole === member.role) {
      return;
    }
    void runChange(
      member,
      () => updateMember(organizationId, member.id, { role: nextRole }, accessToken),
      `${member.email} is now ${nextRole === "administrator" ? "an" : "a"} ${nextRole}.`,
    );
  }

  function toggleStatus(member) {
    const nextStatus = member.status === "suspended" ? "active" : "suspended";
    void runChange(
      member,
      () => updateMember(organizationId, member.id, { status: nextStatus }, accessToken),
      nextStatus === "suspended"
        ? `${member.email} is suspended and can no longer open this organization.`
        : `${member.email} has access again.`,
    );
  }

  function remove(member) {
    if (!window.confirm(`Remove ${member.email} from this organization? They lose access immediately.`)) {
      return;
    }
    void runChange(
      member,
      () => removeMember(organizationId, member.id, accessToken),
      `${member.email} was removed from the organization.`,
    );
  }

  async function submitMember(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    setIsAdding(true);
    try {
      const added = await addMember(organizationId, email.trim(), role, accessToken);
      setEmail("");
      await loadMembers();
      setNotice(`${added.email} was added as ${added.role === "administrator" ? "an" : "a"} ${added.role}.`);
    } catch (addError) {
      setError(describeMemberError(addError));
    } finally {
      setIsAdding(false);
    }
  }

  return (
    <section className="invite-card member-card" aria-labelledby="members-title">
      <div className="section-heading">
        <div>
          <p className="eyebrow">TEAM ACCESS</p>
          <h2 id="members-title">Organization members</h2>
        </div>
        <span className="count-pill">{members.length}</span>
      </div>
      <p className="muted-copy">
        Add people who already have an account, change their role, or suspend and remove their access.
        Changes apply to their next request.
      </p>

      {error && <div className="alert alert-error member-alert" role="alert"><span aria-hidden="true">!</span>{error}</div>}
      {notice && <div className="alert alert-success member-alert" role="status"><span aria-hidden="true">✓</span>{notice}</div>}

      {isLoading ? (
        <p className="muted-copy" role="status">Loading members…</p>
      ) : (
        <ul className="invitation-list" aria-label="Members">
          {members.map((member) => (
            <MemberRow
              key={member.id}
              member={member}
              isCurrentUser={member.user_id === currentUserId}
              isBusy={busyId === member.id}
              onChangeRole={changeRole}
              onToggleStatus={toggleStatus}
              onRemove={remove}
            />
          ))}
        </ul>
      )}

      <form className="invite-form" onSubmit={submitMember}>
        <label className="visually-hidden" htmlFor="member-email">Existing user email address</label>
        <input
          id="member-email"
          type="email"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          placeholder="existing.user@company.com"
          autoComplete="off"
          maxLength={254}
          required
        />
        <label className="visually-hidden" htmlFor="member-role">Role for the new member</label>
        <select id="member-role" value={role} onChange={(event) => setRole(event.target.value)}>
          {ROLE_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>{option.label}</option>
          ))}
        </select>
        <button className="secondary-button" type="submit" disabled={isAdding}>
          {isAdding ? "Adding…" : "Add member"}
        </button>
      </form>
    </section>
  );
}
