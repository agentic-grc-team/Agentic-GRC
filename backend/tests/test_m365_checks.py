"""The three Microsoft 365 identity checks (AGRC-162), over sample snapshots: no network, no database."""

import copy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.services.m365.checks import (
    check_global_admin_count,
    check_inactive_accounts,
    check_mfa_required,
    run_checks,
)
from app.services.m365.graph import GraphCredentials, GraphTenantReader
from app.services.m365.sample import sample_transport

SNAPSHOT_ID = uuid4()
COLLECTED_AT = datetime.now(UTC)


def days_ago(days):
    return (COLLECTED_AT - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
NOT_AVAILABLE = {"status": "not_available", "reason": "The tenant licence does not include this data (X)."}


@pytest.fixture(scope="module")
def sample_data():
    reader = GraphTenantReader(GraphCredentials("t", "c", "s"), transport=sample_transport())
    with reader:
        return reader.collect()


@pytest.fixture
def data(sample_data):
    return copy.deepcopy(sample_data)


def sections(data):
    return data["sections"]


MFA_FOR_ALL = {
    "id": "mfa-all",
    "displayName": "Require MFA for all users",
    "state": "enabled",
    "conditions": {"users": {"includeUsers": ["All"]}, "applications": {"includeApplications": ["All"]}},
    "grantControls": {"operator": "OR", "builtInControls": ["mfa"]},
}


# MFA required for all users (PR.AA-03)

def test_mfa_fails_on_the_sample_tenant_and_names_the_admin_only_policy(data):
    result = check_mfa_required(SNAPSHOT_ID, data, COLLECTED_AT)

    assert (result.control_code, result.outcome) == ("PR.AA-03", "fail")
    assert "'Require MFA for administrators'" in result.summary
    assert result.observed["partial_policies"] == ["Require MFA for administrators"]
    refs = [source["ref"] for source in result.sources]
    assert f"tenant_configuration:{SNAPSHOT_ID}/securityDefaults/isEnabled" in refs
    assert result.observed["security_defaults_enabled"] is False


def test_mfa_passes_with_security_defaults_on(data):
    sections(data)["securityDefaults"]["data"]["isEnabled"] = True

    result = check_mfa_required(SNAPSHOT_ID, data, COLLECTED_AT)

    assert result.outcome == "pass"
    assert result.sources[0]["excerpt"] == "isEnabled: true"


def test_mfa_passes_with_an_enforced_policy_for_all_users(data):
    sections(data)["conditionalAccess"]["data"].append(copy.deepcopy(MFA_FOR_ALL))

    result = check_mfa_required(SNAPSHOT_ID, data, COLLECTED_AT)

    assert result.outcome == "pass"
    assert result.observed["enforcing_policies"] == ["Require MFA for all users"]
    assert f"tenant_configuration:{SNAPSHOT_ID}/conditionalAccess/mfa-all" in [s["ref"] for s in result.sources]


def test_a_report_only_policy_for_all_users_does_not_count(data):
    policy = copy.deepcopy(MFA_FOR_ALL)
    policy["state"] = "enabledForReportingButNotEnforced"
    sections(data)["conditionalAccess"]["data"].append(policy)

    result = check_mfa_required(SNAPSHOT_ID, data, COLLECTED_AT)

    assert result.outcome == "fail"
    assert "report-only" in result.summary


def test_a_turned_off_policy_for_all_users_is_not_called_report_only(data):
    policy = copy.deepcopy(MFA_FOR_ALL)
    policy["state"] = "disabled"
    policy["displayName"] = "Old MFA policy"
    sections(data)["conditionalAccess"]["data"] = [policy]

    result = check_mfa_required(SNAPSHOT_ID, data, COLLECTED_AT)

    assert result.outcome == "fail"
    assert "'Old MFA policy' is turned off" in result.summary
    assert "report-only" not in result.summary
    assert result.observed["turned_off_policies"] == ["Old MFA policy"]


def test_a_policy_that_offers_another_way_than_mfa_does_not_count(data):
    policy = copy.deepcopy(MFA_FOR_ALL)
    policy["grantControls"]["builtInControls"] = ["mfa", "compliantDevice"]
    sections(data)["conditionalAccess"]["data"].append(policy)

    assert check_mfa_required(SNAPSHOT_ID, data, COLLECTED_AT).outcome == "fail"


def test_mfa_policy_exclusions_are_reported(data):
    policy = copy.deepcopy(MFA_FOR_ALL)
    policy["conditions"]["users"]["excludeUsers"] = ["break-glass-1"]
    sections(data)["conditionalAccess"]["data"].append(policy)

    result = check_mfa_required(SNAPSHOT_ID, data, COLLECTED_AT)

    assert result.outcome == "pass"
    assert "excludes 1" in result.summary


def test_mfa_policy_role_and_guest_exclusions_are_reported(data):
    policy = copy.deepcopy(MFA_FOR_ALL)
    policy["conditions"]["users"]["excludeRoles"] = ["62e90394-69f5-4237-9190-012177145e10"]
    policy["conditions"]["users"]["excludeGuestsOrExternalUsers"] = {"guestOrExternalUserTypes": "b2bCollaborationGuest"}
    sections(data)["conditionalAccess"]["data"].append(policy)

    result = check_mfa_required(SNAPSHOT_ID, data, COLLECTED_AT)

    assert result.outcome == "pass"
    assert "excludes 1 directory role(s), guest or external users" in result.summary
    assert result.observed["exclusions"] == {
        "users_and_groups": 0, "roles": 1, "guests_or_external_users": True
    }


def test_without_conditional_access_only_security_defaults_count(data):
    sections(data)["conditionalAccess"] = NOT_AVAILABLE

    result = check_mfa_required(SNAPSHOT_ID, data, COLLECTED_AT)

    assert result.outcome == "fail"
    assert "Conditional Access is not available" in result.summary


# Number of Global Administrators (PR.AA-05)

def test_three_global_admins_pass(data):
    result = check_global_admin_count(SNAPSHOT_ID, data, COLLECTED_AT)

    assert (result.control_code, result.outcome) == ("PR.AA-05", "pass")
    assert result.observed["count"] == 3
    assert result.sources[0]["ref"] == f"tenant_configuration:{SNAPSHOT_ID}/globalAdministrators"


@pytest.mark.parametrize("count, word", [(6, "too many"), (1, "too few")])
def test_too_many_or_too_few_global_admins_fail(data, count, word):
    sections(data)["globalAdministrators"]["data"] = [{"id": f"a{n}"} for n in range(count)]

    result = check_global_admin_count(SNAPSHOT_ID, data, COLLECTED_AT)

    assert result.outcome == "fail"
    assert word in result.summary


# Accounts inactive for 90+ days (PR.AA-01)

def test_the_stale_sample_admin_fails_the_inactive_accounts_check(data):
    result = check_inactive_accounts(SNAPSHOT_ID, data, COLLECTED_AT)

    assert (result.control_code, result.outcome) == ("PR.AA-01", "fail")
    assert [item["user"] for item in result.observed["inactive"]] == ["legacy@halverstoncb.example"]
    assert result.observed["enabled_accounts"] == 4  # the disabled Front Desk account is not counted


def test_accounts_that_signed_in_recently_pass(data):
    for user in sections(data)["users"]["data"]:
        user["signInActivity"] = {"lastSignInDateTime": days_ago(1)}

    assert check_inactive_accounts(SNAPSHOT_ID, data, COLLECTED_AT).outcome == "pass"


def test_an_old_account_that_never_signed_in_is_inactive_but_a_new_one_is_not(data):
    users = sections(data)["users"]["data"]
    for user in users:
        user["signInActivity"] = {"lastSignInDateTime": days_ago(1)}
    users[0]["signInActivity"] = {"lastSignInDateTime": None}  # created 2024
    users[1]["signInActivity"] = {"lastSignInDateTime": None}
    users[1]["createdDateTime"] = days_ago(9)

    result = check_inactive_accounts(SNAPSHOT_ID, data, COLLECTED_AT)

    assert result.observed["inactive"] == [{"user": users[0]["userPrincipalName"], "last_sign_in": None}]


def test_without_entra_id_p1_the_inactive_accounts_check_is_not_available(data):
    sections(data)["signInActivity"] = NOT_AVAILABLE

    result = check_inactive_accounts(SNAPSHOT_ID, data, COLLECTED_AT)

    assert result.outcome == "not_available"
    assert "licence" in result.summary
    assert result.sources == []


def test_run_checks_returns_one_result_per_subcategory(data):
    results = run_checks(SNAPSHOT_ID, data, COLLECTED_AT)

    assert {(r.check_id, r.control_code) for r in results} == {
        ("mfa_required", "PR.AA-03"),
        ("global_admin_count", "PR.AA-05"),
        ("inactive_accounts", "PR.AA-01"),
    }
    assert all(source["type"] == "tenant_configuration" for r in results for source in r.sources)
