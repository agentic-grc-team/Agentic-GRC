"""The MVP identity checks over a saved Microsoft 365 snapshot (AGRC-162).

Each check reads only the snapshot's `data` and returns evidence for one CSF subcategory: an outcome
(`pass`, `fail` or `not_available`), what it observed, and the snapshot settings it came from as
`tenant_configuration:<snapshot_id>/<path>` references. The checks never set a control's status; the
agent and the expert review still decide that.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

CHECK_VERSION = "1"
INACTIVE_AFTER_DAYS = 90
# Microsoft recommends at least two Global Administrators (break-glass) and fewer than five.
MIN_GLOBAL_ADMINS = 2
MAX_GLOBAL_ADMINS = 4


@dataclass(frozen=True)
class CheckResult:
    check_id: str
    control_code: str
    outcome: str  # "pass", "fail" or "not_available"
    summary: str
    observed: dict[str, Any]
    sources: list[dict[str, str]] = field(default_factory=list)


def _source(snapshot_id: UUID, path: str, excerpt: str) -> dict[str, str]:
    return {
        "type": "tenant_configuration",
        "ref": f"tenant_configuration:{snapshot_id}/{path}",
        "excerpt": excerpt,
    }


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    return (data.get("sections") or {}).get(name) or {"status": "not_available", "reason": "Not collected."}


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _policy_requires_mfa_for_everyone(policy: dict[str, Any]) -> bool:
    conditions = policy.get("conditions") or {}
    users = conditions.get("users") or {}
    applications = conditions.get("applications") or {}
    grant = policy.get("grantControls") or {}
    requires_mfa = "mfa" in (grant.get("builtInControls") or []) or bool(grant.get("authenticationStrength"))
    return (
        "All" in (users.get("includeUsers") or [])
        and "All" in (applications.get("includeApplications") or [])
        and requires_mfa
        # With "OR", another grant control (e.g. a compliant device) could be used instead of MFA.
        and (grant.get("operator") == "AND" or len(grant.get("builtInControls") or []) <= 1)
        # A client-app filter narrows which sign-ins must use MFA.
        and not conditions.get("clientAppTypes")
    )


def _describe_exclusions(exclusions: dict[str, Any]) -> str:
    parts = []
    if exclusions["users_and_groups"]:
        parts.append(f"{exclusions['users_and_groups']} user(s) or group(s)")
    if exclusions["roles"]:
        parts.append(f"{exclusions['roles']} directory role(s)")
    if exclusions["guests_or_external_users"]:
        parts.append("guest or external users")
    return ", ".join(parts)


def check_mfa_required(snapshot_id: UUID, data: dict[str, Any], collected_at: datetime) -> CheckResult:
    """PR.AA-03: security defaults or an enforced Conditional Access policy require MFA for all users."""
    defaults = _section(data, "securityDefaults")
    conditional = _section(data, "conditionalAccess")
    defaults_on = defaults.get("status") == "collected" and (defaults.get("data") or {}).get("isEnabled") is True
    sources = []
    if defaults.get("status") == "collected":
        sources.append(
            _source(snapshot_id, "securityDefaults/isEnabled", f"isEnabled: {str(defaults_on).lower()}")
        )

    enforcing, report_only, turned_off, partial = [], [], [], []
    exclusions = {"users_and_groups": 0, "roles": 0, "guests_or_external_users": False}
    if conditional.get("status") == "collected":
        for policy in conditional.get("data") or []:
            if not _policy_requires_mfa_for_everyone(policy):
                if "mfa" in ((policy.get("grantControls") or {}).get("builtInControls") or []):
                    partial.append(policy.get("displayName") or policy.get("id"))
                    sources.append(_source(snapshot_id, f"conditionalAccess/{policy.get('id')}",
                                           f"state: {policy.get('state')}; does not cover all users"))
                continue
            path = f"conditionalAccess/{policy.get('id')}"
            sources.append(_source(snapshot_id, path, f"state: {policy.get('state')}"))
            name = policy.get("displayName") or policy.get("id")
            if policy.get("state") == "enabled":
                enforcing.append(name)
                users = (policy.get("conditions") or {}).get("users") or {}
                exclusions["users_and_groups"] += len(users.get("excludeUsers") or []) + len(
                    users.get("excludeGroups") or []
                )
                exclusions["roles"] += len(users.get("excludeRoles") or [])
                if users.get("excludeGuestsOrExternalUsers"):
                    exclusions["guests_or_external_users"] = True
            elif policy.get("state") == "enabledForReportingButNotEnforced":
                report_only.append(name)
            else:
                turned_off.append(name)

    observed = {
        "security_defaults_enabled": defaults_on,
        "conditional_access": conditional.get("status"),
        "enforcing_policies": enforcing,
        "report_only_policies": report_only,
        "turned_off_policies": turned_off,
        "partial_policies": partial,
        "exclusions": exclusions,
    }
    if defaults.get("status") != "collected" and conditional.get("status") != "collected":
        return CheckResult("mfa_required", "PR.AA-03", "not_available",
                           "Neither security defaults nor Conditional Access could be read.", observed, sources)
    if defaults_on or enforcing:
        how = "Security defaults are on" if defaults_on else f"Conditional Access policy {enforcing[0]!r} is enforced"
        summary = f"{how}, so all users must use MFA."
        excluded = _describe_exclusions(exclusions)
        if excluded:
            summary += f" The policy excludes {excluded}."
        return CheckResult("mfa_required", "PR.AA-03", "pass", summary, observed, sources)
    summary = "No setting requires MFA for all users: security defaults are off"
    not_enforced = []
    if report_only:
        not_enforced.append(f"{', '.join(map(repr, report_only))} is only in report-only mode")
    if turned_off:
        not_enforced.append(f"{', '.join(map(repr, turned_off))} is turned off")
    if not_enforced:
        summary += " and " + " and ".join(not_enforced)
    elif conditional.get("status") != "collected":
        summary += " and Conditional Access is not available on this tenant"
    else:
        summary += " and no enforced Conditional Access policy covers all users"
    if partial:
        summary += f". MFA policies that cover only some users or sign-ins: {', '.join(map(repr, partial))}"
    return CheckResult("mfa_required", "PR.AA-03", "fail", summary + ".", observed, sources)


def check_global_admin_count(snapshot_id: UUID, data: dict[str, Any], collected_at: datetime) -> CheckResult:
    """PR.AA-05: the number of Global Administrators is small."""
    section = _section(data, "globalAdministrators")
    if section.get("status") != "collected":
        return CheckResult("global_admin_count", "PR.AA-05", "not_available",
                           "The Global Administrator role members could not be read.", {}, [])
    admins = section.get("data") or []
    names = [admin.get("userPrincipalName") or admin.get("displayName") or admin.get("id") for admin in admins]
    observed = {"count": len(admins), "members": names, "recommended_range": [MIN_GLOBAL_ADMINS, MAX_GLOBAL_ADMINS]}
    sources = [_source(snapshot_id, "globalAdministrators", f"{len(admins)} member(s)")]
    if MIN_GLOBAL_ADMINS <= len(admins) <= MAX_GLOBAL_ADMINS:
        return CheckResult("global_admin_count", "PR.AA-05", "pass",
                           f"{len(admins)} Global Administrators, within the recommended "
                           f"{MIN_GLOBAL_ADMINS} to {MAX_GLOBAL_ADMINS}.", observed, sources)
    problem = "too many to keep privileged access limited" if len(admins) > MAX_GLOBAL_ADMINS else (
        "too few to recover access if one account is lost"
    )
    return CheckResult("global_admin_count", "PR.AA-05", "fail",
                       f"{len(admins)} Global Administrator(s): {problem} (recommended "
                       f"{MIN_GLOBAL_ADMINS} to {MAX_GLOBAL_ADMINS}).", observed, sources)


def check_inactive_accounts(snapshot_id: UUID, data: dict[str, Any], collected_at: datetime) -> CheckResult:
    """PR.AA-01: no enabled account has gone unused for 90+ days (needs sign-in activity, Entra ID P1)."""
    activity = _section(data, "signInActivity")
    users = _section(data, "users")
    if activity.get("status") != "collected" or users.get("status") != "collected":
        reason = activity.get("reason") or users.get("reason") or "Sign-in activity was not collected."
        return CheckResult("inactive_accounts", "PR.AA-01", "not_available",
                           f"Sign-in activity is not available: {reason}",
                           {"threshold_days": INACTIVE_AFTER_DAYS}, [])

    cutoff = collected_at - timedelta(days=INACTIVE_AFTER_DAYS)
    inactive, checked = [], 0
    for user in users.get("data") or []:
        if not user.get("accountEnabled"):
            continue
        checked += 1
        last = _parse_time((user.get("signInActivity") or {}).get("lastSignInDateTime"))
        created = _parse_time(user.get("createdDateTime"))
        if last is None:
            if created is not None and created > cutoff:
                continue  # a new account that has not signed in yet
            inactive.append({"user": user.get("userPrincipalName") or user.get("id"), "last_sign_in": None})
        elif last < cutoff:
            inactive.append({"user": user.get("userPrincipalName") or user.get("id"),
                             "last_sign_in": last.isoformat()})

    observed = {"threshold_days": INACTIVE_AFTER_DAYS, "enabled_accounts": checked, "inactive": inactive}
    sources = [_source(snapshot_id, "users/signInActivity", f"{len(inactive)} of {checked} enabled account(s) inactive")]
    if not inactive:
        return CheckResult("inactive_accounts", "PR.AA-01", "pass",
                           f"All {checked} enabled accounts signed in within {INACTIVE_AFTER_DAYS} days.",
                           observed, sources)
    return CheckResult("inactive_accounts", "PR.AA-01", "fail",
                       f"{len(inactive)} enabled account(s) have not signed in for {INACTIVE_AFTER_DAYS}+ days.",
                       observed, sources)


def check_mfa_registration(snapshot_id: UUID, data: dict[str, Any], collected_at: datetime) -> CheckResult:
    """PR.AA-03: every enabled member account has registered an MFA method (needs Entra ID P1).

    A policy that requires MFA (check_mfa_required) is only half of the evidence: an account that has
    never registered a method can still be the weak point, for example a legacy administrator.
    Guests register in their own tenant, so only member accounts are counted.
    """
    registration = _section(data, "mfaRegistration")
    users = _section(data, "users")
    if registration.get("status") != "collected" or users.get("status") != "collected":
        reason = registration.get("reason") or users.get("reason") or "The MFA registration report was not collected."
        return CheckResult("mfa_registration", "PR.AA-03", "not_available",
                           f"The MFA registration report is not available: {reason}", {}, [])

    details = {entry.get("id"): entry for entry in registration.get("data") or []}
    unregistered, missing, checked = [], [], 0
    for user in users.get("data") or []:
        if not user.get("accountEnabled") or (user.get("userType") or "Member").lower() != "member":
            continue
        checked += 1
        name = user.get("userPrincipalName") or user.get("id")
        entry = details.get(user.get("id"))
        if entry is None:
            missing.append(name)
        elif not entry.get("isMfaRegistered"):
            unregistered.append({"user": name, "is_admin": bool(entry.get("isAdmin"))})
    # Administrators first: an unregistered administrator is the most urgent finding.
    unregistered.sort(key=lambda item: (not item["is_admin"], item["user"]))

    observed = {
        "enabled_members": checked,
        "unregistered": unregistered,
        "not_in_report": missing,
    }
    excerpt = f"{len(unregistered)} of {checked} enabled member account(s) without an MFA method"
    sources = [_source(snapshot_id, "mfaRegistration", excerpt)]
    if not unregistered and not missing:
        return CheckResult("mfa_registration", "PR.AA-03", "pass",
                           f"All {checked} enabled member accounts have registered an MFA method.",
                           observed, sources)
    if not unregistered:
        return CheckResult("mfa_registration", "PR.AA-03", "not_available",
                           f"{len(missing)} enabled member account(s) are missing from the MFA registration "
                           "report, so registration could not be confirmed.", observed, sources)
    admins = [item["user"] for item in unregistered if item["is_admin"]]
    summary = f"{len(unregistered)} enabled member account(s) have not registered an MFA method"
    if admins:
        summary += f", including {len(admins)} administrator(s): {', '.join(admins)}"
    if missing:
        summary += f". {len(missing)} more are missing from the report"
    return CheckResult("mfa_registration", "PR.AA-03", "fail", summary + ".", observed, sources)


CHECKS: tuple[Callable[[UUID, dict[str, Any], datetime], CheckResult], ...] = (
    check_mfa_required,
    check_global_admin_count,
    check_inactive_accounts,
    check_mfa_registration,
)


def run_checks(snapshot_id: UUID, data: dict[str, Any], collected_at: datetime) -> list[CheckResult]:
    return [check(snapshot_id, data, collected_at) for check in CHECKS]
