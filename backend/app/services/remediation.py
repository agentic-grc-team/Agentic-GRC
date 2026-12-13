"""Remediation recommendations for assessment gaps (HU-18).

The gap list (app/services/gaps.py) attaches the recommendation to each classified gap, so it
is shown with the gap in GET .../gaps and in the report preview.

HU-18: recommend remediation with justification, so that the organization knows what to do
about each gap and why.

Each gap classified by HU-17 (`risk_classification.classify_gap`) gets one recommendation,
shaped like a finding in Aligo's finding data model (handover 07_cynomi_data_model):

- `issue` and `requirement` are a matched pair: the consequence of the gap and the target state.
- `task`, `task_description` and ordered `how_to` steps say what to do.
- `dependency` (People, Process, Technology) says what kind of change closes the gap.
- `time_horizon` (Short term, Mid term, Long term) places it on the roadmap, as in Aligo's
  Risk Remediation Plan.
- `evidence_to_close` says what proof will show the gap is closed. It repeats the
  knowledge-base `evidence_examples` of the question mapped to the control (a test checks this).

Priority and risks come unchanged from HU-17. The recommendation never changes them, and the
status, the priority and the remediation are separate scales (docs/design/trace-schema.md).

The recommendation is a deterministic template per control, not a model call: the same gap
always gets the same recommendation, it adds no model latency, and its decision trace uses
prompt_id "rule:remediation". A partially implemented control gets steps that start from what
already exists; a control that is not implemented gets the full steps.

Not included yet: `estimated_effort_hours` and `improvement_score`. Aligo's materials give no
values for these controls, so none are invented. The templates are provisional until Aligo or
the Product Owner confirms them, and every recommendation is preliminary until a consultant
reviews it (HU-19).
"""

from dataclasses import dataclass, fields, replace
from uuid import UUID

from app.schemas.decision_trace import DecisionTrace, TraceSource
from app.schemas.report import STATUS_LABELS
from app.services.risk_classification import (
    GAP_STATUS_ORDER,
    NON_PRIVILEGED_MFA,
    GapClassification,
    order_gaps,
)
from app.services.risk_classification import RULE_ID as CLASSIFICATION_RULE_ID
from app.services.risk_classification import RULE_VERSION as CLASSIFICATION_RULE_VERSION

RULE_ID = "rule:remediation"
# 0.2 (AGRC-202): templates for the 19 subcategories csf-0.3 adds.
# 0.3 (AGRC-278): the PR.AA-03 template for an MFA gap that only non-privileged users have.
# 0.4 (AGRC-251): target password and staff MFA gaps independently of priority.
RULE_VERSION = "0.4"
RULES_PROVISIONAL = True

# Aligo's value sets.
DEPENDENCIES = ("People", "Process", "Technology")
TIME_HORIZONS = ("Short term", "Mid term", "Long term")


@dataclass(frozen=True)
class RemediationTemplate:
    question_code: str
    statement: str
    issue: str
    requirement: str
    task: str
    task_description: str
    how_to: tuple[str, ...]
    partial_how_to: tuple[str, ...]
    dependency: str
    time_horizon: str
    basis: str
    evidence_to_close: tuple[str, ...]


# Provisional templates, one per control in a knowledge-base scope.
# question_code is the KB question mapped to the control; the recommendation answers that
# question's intent, because that is what the participant was assessed on.
REMEDIATION_TEMPLATES = {
    "PR.AA-01": RemediationTemplate(
        question_code="IAM-03",
        statement="Identity lifecycle and offboarding",
        issue=(
            "Accounts of people who have left the organization can stay active, so former "
            "employees or anyone who obtains their credentials could still sign in to company "
            "systems."
        ),
        requirement=(
            "Accounts and access of people who leave are disabled in every system within a "
            "defined time, and each removal is recorded."
        ),
        task="Define and enforce an offboarding procedure for accounts and access",
        task_description=(
            "Agree on a maximum time to disable a leaver's accounts, make HR notify IT of every "
            "departure, and disable access in all systems, cloud services included, with a record "
            "of when each account was disabled."
        ),
        how_to=(
            "Agree on the maximum time between an employee's last day and disabling their "
            "accounts (for example, the same working day).",
            "List every system where people have accounts, including cloud services and shared "
            "or service accounts they used.",
            "Make HR notify IT of every departure on or before the last day, through a ticket or "
            "an automated feed.",
            "Disable the leaver's accounts in every listed system and revoke active sessions and "
            "tokens.",
            "Record the leaving date and the date each account was disabled.",
            "Every month, compare the HR leavers list with active accounts and disable any that "
            "were missed.",
        ),
        partial_how_to=(
            "Compare the HR leavers list for the last three months with the accounts that are "
            "still active, and disable any that were missed.",
            "Find the systems or account types the current procedure does not cover, such as "
            "cloud services or shared accounts, and add them to it.",
            "Set or confirm the maximum time to disable a leaver's accounts, and record the "
            "disable date for every leaver.",
            "Every month, compare the HR leavers list with active accounts.",
        ),
        dependency="Process",
        time_horizon="Short term",
        basis=(
            "Disabling leavers' accounts closes the most direct path to unauthorized access, and "
            "it needs a procedure and coordination with HR rather than new tools."
        ),
        evidence_to_close=(
            "Offboarding procedure",
            "List of disabled accounts with each employee's leaving date",
        ),
    ),
    "PR.AA-03": RemediationTemplate(
        question_code="IAM-01",
        statement="Authentication of privileged accounts",
        issue=(
            "Administrator accounts that sign in with a password alone can be taken over with a "
            "single stolen or guessed password, which gives an attacker control over critical "
            "settings and data."
        ),
        requirement=(
            "Every account with administrator privileges, cloud services included, must use a "
            "second authentication factor, and this is enforced by policy, not left to each user."
        ),
        task="Enforce multi-factor authentication for all administrator accounts",
        task_description=(
            "Identify every privileged account and enforce a second factor for all of them "
            "through a central policy, such as a conditional access policy scoped to "
            "administrator roles, with a short, documented list of exceptions."
        ),
        how_to=(
            "List every account with administrator privileges in each system, including cloud "
            "services such as Microsoft 365 and emergency (break-glass) accounts.",
            "Choose the second factor (authenticator app or hardware key) and register it for "
            "each administrator.",
            "Enforce it centrally, for example with a conditional access policy that requires "
            "MFA for all administrator roles.",
            "Keep exceptions to a documented minimum, such as one monitored break-glass account "
            "with a long, securely stored password.",
            "Check the authentication methods report and confirm that every administrator is "
            "registered and covered by the policy.",
        ),
        partial_how_to=(
            "Compare the list of administrator accounts with the accounts covered by the MFA "
            "policy, cloud services included.",
            "Register a second factor for the administrators who do not have one.",
            "Extend the enforcing policy to every administrator role, so MFA does not depend on "
            "each user's own setting.",
            "Document the remaining exceptions and check coverage again in the authentication "
            "methods report.",
        ),
        dependency="Technology",
        time_horizon="Short term",
        basis=(
            "A second factor on privileged accounts blocks most account takeovers, and it can be "
            "enforced with settings the organization usually already has."
        ),
        evidence_to_close=(
            "Conditional access policy requiring MFA for administrative roles (Entra ID)",
            "Authentication methods registration report for administrators",
        ),
    ),
    "PR.AA-05": RemediationTemplate(
        question_code="IAM-02",
        statement="Least privilege and periodic access review",
        issue=(
            "Without a regular access review, people keep permissions they no longer need, which "
            "widens the damage a compromised or misused account can do and allows privilege "
            "escalation."
        ),
        requirement=(
            "Access to important systems is reviewed on a defined schedule by a named owner, and "
            "permissions that are no longer needed are removed and recorded."
        ),
        task="Establish a periodic access review with named owners",
        task_description=(
            "Decide which systems are reviewed, how often and by whom, run the first review, "
            "remove unneeded permissions, and keep a dated record of each review and its result."
        ),
        how_to=(
            "List the important systems and, for each one, the owner who approves access.",
            "Set the review frequency (for example, quarterly for privileged access and every "
            "six months for other access).",
            "Export the current access of each system and ask its owner to confirm or remove "
            "each permission.",
            "Remove the permissions that are no longer needed and record what was removed.",
            "Keep a dated record of each review with its owner and result, and schedule the next "
            "one.",
        ),
        partial_how_to=(
            "Find the important systems that the current review does not cover and assign each "
            "one an owner.",
            "Set a fixed frequency for every review, if it is not defined yet.",
            "Make sure unneeded permissions found in a review are actually removed, not only "
            "reported.",
            "Keep a dated record of each review with its owner and result.",
        ),
        dependency="Process",
        time_horizon="Mid term",
        basis=(
            "A review cycle needs system owners and a first full review before it runs on its "
            "own, so it takes longer than a configuration change."
        ),
        evidence_to_close=("Record of the last access review with its date and owner",),
    ),
    # --- csf-0.3: the 19 subcategories it adds (AGRC-202, dependency and horizon approved by the PO).
    # Each template answers the main csf-0.3 question mapped to the control: its highest-confidence
    # mapping, or the broader question when two are equal. PR.AA-02 cites ACC-01 (identity proofing),
    # although ACC-02 (personal accounts) is mapped with a slightly higher confidence, because the
    # template covers both and starts from the account request.
    "GV.PO-01": RemediationTemplate(
        question_code="ISM-01",
        statement="Information security policy",
        issue=(
            "Without an approved and communicated security policy, staff do not know what is "
            "expected of them, and security decisions depend on each person, so nobody can be held "
            "to a common standard."
        ),
        requirement=(
            "An information security policy is approved by management and communicated to all "
            "staff, and new staff receive it when they join."
        ),
        task="Write, approve and communicate an information security policy",
        task_description=(
            "Write a short policy that sets the organization's security rules and who is "
            "responsible for them, have management approve it, and communicate it to every member "
            "of staff."
        ),
        how_to=(
            "Name an owner for the policy, for example the IT manager or a security lead.",
            "Write a short policy covering the main rules: accounts and passwords, devices, data "
            "handling, incident reporting and acceptable use.",
            "Have senior management approve it and record the approval date.",
            "Publish it where staff can find it, such as the intranet, and announce it to everyone.",
            "Add it to the onboarding checklist so that new staff receive it on their first day.",
        ),
        partial_how_to=(
            "Check whether the existing policy is approved by management, and get that approval "
            "with a date if it is missing.",
            "Fill in the topics the policy does not cover yet, such as incident reporting or data "
            "handling.",
            "Communicate it to the staff who have not received it, and add it to onboarding.",
        ),
        dependency="Process",
        time_horizon="Short term",
        basis=(
            "A policy is a document and an approval, not a tool, and the other controls refer to "
            "it, so it should come first."
        ),
        evidence_to_close=(
            "Approved information security policy with its approval date",
            "Evidence that it was communicated (intranet page, onboarding checklist)",
        ),
    ),
    "GV.PO-02": RemediationTemplate(
        question_code="ISM-02",
        statement="Policy review",
        issue=(
            "A policy that is not reviewed falls behind new threats, technology and regulations, so "
            "staff keep following rules that no longer fit and nobody is responsible for updating "
            "them."
        ),
        requirement=(
            "The security policy is reviewed on a set schedule and after important changes, by a "
            "named owner, and each review is recorded."
        ),
        task="Set a review schedule for the security policy",
        task_description=(
            "Decide how often the policy is reviewed and what triggers an extra review, assign the "
            "owner, and keep a version history with the date and outcome of each review."
        ),
        how_to=(
            "Name the owner who is responsible for keeping the policy up to date.",
            "Set the review frequency, for example once a year.",
            "List the events that trigger an extra review: new regulations, a serious incident or "
            "a major change in technology.",
            "Run the first review, update the policy where needed and record the date and outcome.",
            "Keep a version history and schedule the next review.",
        ),
        partial_how_to=(
            "Set a fixed review frequency if reviews only happen occasionally.",
            "Add the events that should trigger an extra review.",
            "Record the date and outcome of each review in a version history.",
        ),
        dependency="Process",
        time_horizon="Short term",
        basis=(
            "A review cycle needs an owner and a calendar entry, not new tools, so it can be set up "
            "quickly once the policy exists."
        ),
        evidence_to_close=(
            "Policy version history with review dates",
            "Record or minutes of the last review",
        ),
    ),
    "ID.AM-01": RemediationTemplate(
        question_code="AST-01",
        statement="Hardware inventory",
        issue=(
            "Devices that are not in an inventory are not patched, protected or monitored, so a "
            "forgotten laptop or server can be the way an attacker gets in without anyone noticing."
        ),
        requirement=(
            "Every computer, server, network device and mobile device the organization manages is "
            "in an inventory with its owner, and the inventory is kept current."
        ),
        task="Build and maintain a hardware inventory",
        task_description=(
            "Collect every managed device into one inventory, ideally from the device management "
            "and network tools, with an owner and a last-seen date, and keep it current."
        ),
        how_to=(
            "Export the devices known to the device management tool (for example Intune) and the "
            "directory.",
            "Add servers, network devices and mobile devices that those tools do not show.",
            "Record an owner and the last-seen date for each device.",
            "Investigate devices that are not seen for a long time and remove or retire them.",
            "Keep the inventory current, preferably by updating it automatically from the tools.",
        ),
        partial_how_to=(
            "Find the device types the current inventory misses, such as servers, network devices "
            "or mobile devices, and add them.",
            "Add an owner and a last-seen date where they are missing.",
            "Update the inventory automatically or on a fixed schedule.",
        ),
        dependency="Technology",
        time_horizon="Mid term",
        basis=(
            "A complete inventory usually needs discovery tools and some manual work to cover every "
            "device, so it takes longer than a single setting."
        ),
        evidence_to_close=("Hardware inventory export with the owner and last-seen date of each device",),
    ),
    "ID.AM-02": RemediationTemplate(
        question_code="AST-02",
        statement="Software and service inventory",
        issue=(
            "Software, cloud and SaaS services that are not inventoried are not updated or "
            "overseen, so unsupported software or an unmanaged supplier can expose the "
            "organization's data without anyone being responsible."
        ),
        requirement=(
            "The software, cloud services and business systems the organization uses are in an "
            "inventory, each with an owner, and the inventory is kept current."
        ),
        task="Build and maintain a software and service inventory",
        task_description=(
            "List the software, cloud and SaaS services and business systems in use, assign an "
            "owner to each, and keep the list current from purchasing and the subscriptions."
        ),
        how_to=(
            "List the business systems and the software installed on managed devices.",
            "List the cloud and SaaS subscriptions, using purchasing records and the identity "
            "provider's enterprise applications.",
            "Assign an owner to each item, who is responsible for its updates and its supplier.",
            "Record which items are unsupported or no longer used, and plan their removal.",
            "Keep the inventory current when software or services are bought or cancelled.",
        ),
        partial_how_to=(
            "Add the cloud and SaaS services the current list misses, using purchasing records and "
            "the identity provider.",
            "Assign an owner to each item without one.",
            "Update the inventory whenever software or services are bought or cancelled.",
        ),
        dependency="Process",
        time_horizon="Mid term",
        basis=(
            "The inventory is assembled from several sources and needs owners to agree, so it takes "
            "some weeks, but it needs a procedure more than new tools."
        ),
        evidence_to_close=(
            "Software and service inventory with owners",
            "List of cloud and SaaS subscriptions",
        ),
    ),
    "ID.AM-05": RemediationTemplate(
        question_code="AST-04",
        statement="Asset criticality",
        issue=(
            "Without knowing which assets are most critical, protection and recovery effort is "
            "spread evenly, so the systems the business cannot do without may get no more "
            "attention than the rest."
        ),
        requirement=(
            "Assets are ranked by business criticality with agreed criteria, and the ranking "
            "decides the level of protection and the order of recovery."
        ),
        task="Rank assets by business criticality",
        task_description=(
            "Agree on simple criteria, such as the impact of losing a system or its data, rate the "
            "inventoried assets with the business owners, and use the rating to decide protection "
            "and recovery order."
        ),
        how_to=(
            "Agree on the criteria and a simple scale, for example the impact on operations, "
            "customers and finances if the asset is unavailable or its data is exposed.",
            "Rate the main systems and data with their business owners.",
            "Record the rating in the inventory.",
            "Use the rating to decide protection measures and the order of recovery.",
            "Review the ratings when assets change, at least once a year.",
        ),
        partial_how_to=(
            "Write down the criteria behind the existing ratings, if they are not documented.",
            "Rate the assets that are not rated yet.",
            "Make sure the ratings are used for protection and recovery decisions, and review them "
            "once a year.",
        ),
        dependency="Process",
        time_horizon="Mid term",
        basis=(
            "Rating needs the inventory first and the business owners' time, so it follows the "
            "inventory work."
        ),
        evidence_to_close=("Asset criticality ratings or business impact analysis",),
    ),
    "ID.AM-07": RemediationTemplate(
        question_code="DAT-01",
        statement="Inventory of sensitive data",
        issue=(
            "Without knowing what sensitive data the organization holds and where, it cannot be "
            "protected properly, and a leak may not even be recognised as one."
        ),
        requirement=(
            "The types of sensitive data the organization holds are listed with where each is "
            "stored and who owns it, and the list is kept current."
        ),
        task="Create an inventory of sensitive data",
        task_description=(
            "List the sensitive data types, such as customer, employee and financial data, with "
            "the systems where they are stored and an owner for each, and keep the list current."
        ),
        how_to=(
            "List the sensitive data types the organization handles, such as customer, employee, "
            "financial and health data.",
            "For each type, record the systems and locations where it is stored, cloud services "
            "included.",
            "Assign an owner to each data type.",
            "Note how each type is protected, to find data without protection.",
            "Review the inventory when systems or processes change, at least once a year.",
        ),
        partial_how_to=(
            "Add the data types or storage locations the current list misses, such as cloud "
            "services or file shares.",
            "Assign an owner where one is missing.",
            "Set a review date and keep the inventory current.",
        ),
        dependency="Process",
        time_horizon="Mid term",
        basis=(
            "The inventory needs input from several departments, so it takes some weeks, but it is "
            "a process task rather than a tool purchase."
        ),
        evidence_to_close=(
            "Data inventory or record of processing activities",
            "Data owner assignments",
        ),
    ),
    "PR.AA-02": RemediationTemplate(
        question_code="ACC-01",
        statement="Identity proofing and personal accounts",
        issue=(
            "When accounts are created without an approved request and a confirmed identity, or "
            "shared accounts are used, access can be given to the wrong person and actions cannot "
            "be traced back to anyone."
        ),
        requirement=(
            "Every account is created from an approved request for a confirmed person, each person "
            "has their own account, and any shared account that cannot be avoided has a named owner."
        ),
        task="Require approved requests and personal accounts",
        task_description=(
            "Make account creation follow an approved request with the person's identity confirmed "
            "against HR records, and replace shared or generic logins with personal accounts."
        ),
        how_to=(
            "Define the account request: who may request, who approves, and how the identity is "
            "confirmed (for example against the HR record).",
            "Create accounts only from approved requests, and keep the request with the account.",
            "List shared or generic accounts, such as a common admin or reception login.",
            "Replace them with personal accounts where possible, and give each remaining one a "
            "named owner and restricted use.",
            "Check new accounts each month against the approved requests.",
        ),
        partial_how_to=(
            "Find accounts created in the last months without an approved request, and confirm or "
            "remove them.",
            "Replace the shared accounts that are still in use with personal ones, or assign each a "
            "named owner.",
            "Make the approved request mandatory for every new account.",
        ),
        dependency="Process",
        time_horizon="Short term",
        basis=(
            "A request and approval step, and a list of shared accounts, need a procedure rather "
            "than new tools, and they close a direct path to unauthorized access."
        ),
        evidence_to_close=(
            "Approved access request or onboarding ticket for a recent hire",
            "Onboarding procedure describing how the identity is confirmed",
        ),
    ),
    "PR.DS-01": RemediationTemplate(
        question_code="END-01",
        statement="Encryption of devices",
        issue=(
            "A lost or stolen laptop or phone whose disk is not encrypted exposes all the data on "
            "it, including company and customer data, to whoever has the device."
        ),
        requirement=(
            "Full-disk encryption is enforced on every company laptop and mobile device, and its "
            "status is checked centrally."
        ),
        task="Enforce full-disk encryption on all devices",
        task_description=(
            "Enable full-disk encryption through device management on every laptop and mobile "
            "device, store the recovery keys centrally, and check the encryption status."
        ),
        how_to=(
            "Enable an encryption policy in the device management tool, for example BitLocker "
            "through Intune for Windows and the built-in encryption for mobile devices.",
            "Store the recovery keys centrally, not with the users.",
            "Apply the policy to every company device.",
            "Check the encryption report and fix the devices that are not encrypted.",
            "Make encryption part of the setup of every new device.",
        ),
        partial_how_to=(
            "Use the encryption report to find the devices that are not encrypted.",
            "Extend the encryption policy to the device types it does not cover yet, such as "
            "mobile devices.",
            "Make sure the recovery keys are stored centrally.",
        ),
        dependency="Technology",
        time_horizon="Short term",
        basis=(
            "Encryption is a setting in tools the organization usually already has, so it can be "
            "enforced quickly."
        ),
        evidence_to_close=(
            "Device management report showing the encryption status of all devices",
            "Encryption policy configuration (for example BitLocker through Intune)",
        ),
    ),
    "PR.DS-02": RemediationTemplate(
        question_code="WEB-01",
        statement="Encryption in transit",
        issue=(
            "Websites and systems that accept unencrypted connections let anyone on the network "
            "read or change the data, including passwords and sensitive information."
        ),
        requirement=(
            "Public websites, web applications and internal systems that handle sensitive data "
            "accept only encrypted connections with a current TLS version."
        ),
        task="Require encrypted connections everywhere",
        task_description=(
            "Find the websites and systems that still accept unencrypted or outdated connections, "
            "require HTTPS with a current TLS version, and check them regularly."
        ),
        how_to=(
            "List the public websites, web applications and internal systems that handle "
            "sensitive data.",
            "Scan them to find which accept unencrypted connections or old TLS versions.",
            "Require HTTPS, redirect plain HTTP to it, and disable old TLS versions.",
            "Renew certificates automatically or track their expiry dates.",
            "Repeat the scan regularly and after changes.",
        ),
        partial_how_to=(
            "Scan the systems that were not checked yet.",
            "Fix the ones that still accept unencrypted connections or old TLS versions.",
            "Track certificate expiry and repeat the scan regularly.",
        ),
        dependency="Technology",
        time_horizon="Short term",
        basis="It is mostly configuration of existing servers and services, so it can be done quickly.",
        evidence_to_close=(
            "TLS configuration or scan results of public websites and applications",
            "List of internal systems with their protocol settings",
        ),
    ),
    "PR.DS-11": RemediationTemplate(
        question_code="BCM-01",
        statement="Backups with a separate copy",
        issue=(
            "Without regular automatic backups and a copy that an attack cannot reach, ransomware "
            "or a destructive attack can make the organization's data permanently unrecoverable."
        ),
        requirement=(
            "Important data and systems are backed up automatically on a set schedule, and at "
            "least one copy is kept offline, immutable or offsite, out of reach of the main network."
        ),
        task="Automate backups and keep a separate copy",
        task_description=(
            "Decide what must be backed up and how often, automate the backups, and keep at least "
            "one copy offline, immutable or offsite, so that the same incident cannot destroy it."
        ),
        how_to=(
            "List the important data and systems, cloud services included, and decide how often "
            "each must be backed up.",
            "Set up automatic backup jobs on that schedule.",
            "Keep at least one copy offline, immutable or offsite, with separate credentials.",
            "Monitor the backup jobs and act on failures.",
            "Test a restore, so that the backups are known to work.",
        ),
        partial_how_to=(
            "Add the important systems or cloud services that are not backed up yet.",
            "Add an offline, immutable or offsite copy if all copies are on the main network.",
            "Monitor the backup jobs and act on failures.",
        ),
        dependency="Technology",
        time_horizon="Short term",
        basis=(
            "Backups are the last line of defence against ransomware and most recovery depends on "
            "them, so they come first, and they can usually be set up with existing tools."
        ),
        evidence_to_close=(
            "Backup job configuration and schedule",
            "Description or configuration of the offline, immutable or offsite copy",
        ),
    ),
    "DE.CM-01": RemediationTemplate(
        question_code="NET-01",
        statement="Network monitoring",
        issue=(
            "Without network monitoring, an attacker moving through the network or sending data "
            "out can go unnoticed for a long time, which increases the damage."
        ),
        requirement=(
            "Network traffic and network services are monitored for suspicious activity, and the "
            "alerts are reviewed by someone who can act on them."
        ),
        task="Monitor the network and review its alerts",
        task_description=(
            "Turn on alerting in the firewall or an intrusion detection system for suspicious "
            "network activity, and make sure someone reviews and acts on the alerts."
        ),
        how_to=(
            "Turn on logging and alerting on the firewall, or add an intrusion detection system.",
            "Define which events raise an alert, such as connections to known malicious addresses "
            "or unusual traffic volumes.",
            "Send the alerts to a person or a monitoring service that reviews them.",
            "Record each alert review and the action taken.",
            "Review and adjust the alert rules regularly to reduce noise.",
        ),
        partial_how_to=(
            "Find the network segments or devices whose traffic is not monitored and add them.",
            "Make sure the alerts are reviewed, not only collected.",
            "Record each alert review and the action taken.",
        ),
        dependency="Technology",
        time_horizon="Mid term",
        basis=(
            "Monitoring needs the right tools and someone to review the alerts, so it takes longer "
            "to set up than a single setting."
        ),
        evidence_to_close=(
            "Firewall or intrusion detection alert configuration",
            "A recent network alert review or report",
        ),
    ),
    "DE.CM-03": RemediationTemplate(
        question_code="LOG-01",
        statement="Monitoring of sign-ins and administrator actions",
        issue=(
            "If sign-ins and administrator actions are not logged and reviewed, a stolen account or "
            "misuse of administrator rights can go unnoticed."
        ),
        requirement=(
            "Sign-ins and administrator actions in the main systems are logged, and unusual "
            "activity raises an alert that someone reviews."
        ),
        task="Log and review sign-ins and administrator actions",
        task_description=(
            "Turn on audit logging in the main systems, such as the Microsoft 365 unified audit "
            "log and Active Directory, and set alerts for unusual sign-ins and administrator "
            "actions."
        ),
        how_to=(
            "Turn on audit logging in the main systems, for example the Microsoft 365 unified audit "
            "log and Active Directory auditing.",
            "Set alerts for unusual activity, such as repeated failed sign-ins, sign-ins from "
            "unusual locations and changes to administrator roles.",
            "Send the alerts to someone who reviews them.",
            "Keep the logs long enough to investigate an incident.",
            "Record each review and the action taken.",
        ),
        partial_how_to=(
            "Turn on logging in the systems where it is still off.",
            "Add alerts for administrator actions and unusual sign-ins if only some are covered.",
            "Make sure someone reviews the alerts and records what was done.",
        ),
        dependency="Technology",
        time_horizon="Short term",
        basis=(
            "Audit logs and sign-in alerts are settings in services the organization usually "
            "already uses, so they can be turned on quickly."
        ),
        evidence_to_close=(
            "Audit log settings (for example the Microsoft 365 unified audit log turned on)",
            "Sign-in alert rules or a recent log review",
        ),
    ),
    "DE.CM-09": RemediationTemplate(
        question_code="END-02",
        statement="Endpoint protection",
        issue=(
            "Computers and servers without endpoint protection, or whose alerts nobody reviews, "
            "let malware and ransomware run without being stopped or noticed."
        ),
        requirement=(
            "Every computer and server runs endpoint protection, and its alerts are reviewed and "
            "acted on."
        ),
        task="Cover every device with endpoint protection and review its alerts",
        task_description=(
            "Install endpoint protection on all computers and servers, check its coverage, and make "
            "sure someone reviews the alerts and records the action taken."
        ),
        how_to=(
            "Compare the device inventory with the endpoint protection console to find devices "
            "without protection.",
            "Install or enable protection on those devices, servers included.",
            "Send the alerts to someone who reviews them every working day.",
            "Record each alert and the action taken.",
            "Check coverage regularly as devices are added.",
        ),
        partial_how_to=(
            "Find the devices, often servers, that are not covered and add them.",
            "Make sure the alerts are reviewed, not only collected.",
            "Record each alert and the action taken.",
        ),
        dependency="Technology",
        time_horizon="Short term",
        basis=(
            "Most organizations already have an endpoint protection tool, so closing the gap is "
            "mostly about coverage and reviewing its alerts."
        ),
        evidence_to_close=(
            "Endpoint protection console report showing coverage of all devices",
            "A recent alert with the action that was taken",
        ),
    ),
    "RS.MA-02": RemediationTemplate(
        question_code="INC-01",
        statement="Triage of incident reports",
        issue=(
            "Without a defined first check, reports of possible incidents can be ignored or "
            "handled inconsistently, so a real attack can be missed or recognised too late."
        ),
        requirement=(
            "Every report of a possible incident gets a defined first check to confirm whether it "
            "is real, and the report and the outcome are recorded."
        ),
        task="Define how incident reports are triaged",
        task_description=(
            "Set up one way to report possible incidents, define the first checks that confirm "
            "whether an incident is real, and record every report and its outcome."
        ),
        how_to=(
            "Set up one channel for reporting possible incidents, such as a mailbox or a ticket "
            "category, and tell staff about it.",
            "Name who handles the reports, including outside office hours.",
            "Write the first checks that confirm whether a report is a real incident.",
            "Record every report, the checks done and the outcome.",
            "Review the records regularly to improve the checks.",
        ),
        partial_how_to=(
            "Write down the first checks if they depend on each person's judgement.",
            "Make sure every report is recorded with its outcome.",
            "Tell staff where and how to report.",
        ),
        dependency="Process",
        time_horizon="Short term",
        basis="A reporting channel and a short procedure need no new tools and can be set up quickly.",
        evidence_to_close=(
            "Incident reporting and triage procedure",
            "A recorded and validated report (for example a ticket)",
        ),
    ),
    "RS.MA-03": RemediationTemplate(
        question_code="INC-02",
        statement="Incident categories and severity",
        issue=(
            "Without categories and severity levels, every incident gets the same attention, so a "
            "serious incident can wait behind minor ones."
        ),
        requirement=(
            "Incidents are classified by type and severity with defined criteria, and the severity "
            "decides how quickly and by whom they are handled."
        ),
        task="Classify incidents by type and severity",
        task_description=(
            "Define a small set of incident categories and severity levels with their criteria, "
            "link each severity to response times, and apply them to every incident."
        ),
        how_to=(
            "Define the incident categories, such as malware, account compromise, data loss and "
            "phishing.",
            "Define three or four severity levels with clear criteria based on impact.",
            "Link each severity to a response time and the people involved.",
            "Classify every incident when it is recorded.",
            "Review the classification after incidents and adjust the criteria.",
        ),
        partial_how_to=(
            "Write down the criteria if severity is decided case by case.",
            "Link each severity to response times and the people involved.",
            "Make sure every recorded incident has a category and a severity.",
        ),
        dependency="Process",
        time_horizon="Short term",
        basis="A severity matrix is a short document that can be agreed and used right away.",
        evidence_to_close=(
            "Incident classification or severity matrix",
            "Incident records showing the category and severity",
        ),
    ),
    "RS.MA-04": RemediationTemplate(
        question_code="INC-03",
        statement="Incident escalation",
        issue=(
            "Without defined escalation, a serious incident may not reach management, the IT "
            "provider or a regulator in time, which delays the response and can breach legal "
            "deadlines."
        ),
        requirement=(
            "It is written down who must be informed of a serious incident and how quickly, "
            "including management, the IT provider and regulators, and escalations are recorded."
        ),
        task="Define incident escalation paths and time frames",
        task_description=(
            "Write an escalation matrix that says who is informed at each severity and within what "
            "time, with current contact details, and record every escalation."
        ),
        how_to=(
            "List who must be informed of serious incidents: management, the IT provider, the "
            "insurer, and regulators where the law requires it.",
            "Set the time frame for each, by severity, including legal notification deadlines.",
            "Keep the contact details current in the incident response plan.",
            "Record every escalation with its time.",
            "Test the escalation path in an exercise once a year.",
        ),
        partial_how_to=(
            "Add the parties missing from the current escalation list, such as regulators or the "
            "insurer.",
            "Add time frames where they are missing, including legal deadlines.",
            "Check that the contact details are current and record each escalation.",
        ),
        dependency="Process",
        time_horizon="Short term",
        basis="An escalation matrix is a short document that can be written and agreed quickly.",
        evidence_to_close=(
            "Escalation matrix or contact list in the incident response plan",
            "Record of a past escalation",
        ),
    ),
    "RS.MA-05": RemediationTemplate(
        question_code="INC-04",
        statement="Criteria to start recovery",
        issue=(
            "Without criteria for moving from containment to recovery, systems can be restored "
            "while the attacker still has access, so the incident starts again."
        ),
        requirement=(
            "The incident response plan defines when an incident is contained enough to start "
            "recovery, and who makes that decision, and the decision is recorded."
        ),
        task="Define when and by whom recovery is started",
        task_description=(
            "Add to the incident response plan the criteria that show an incident is contained, "
            "name who decides to start recovery, and record that decision for every incident."
        ),
        how_to=(
            "Write the criteria that show an incident is contained, such as the cause removed, "
            "compromised accounts reset and no further malicious activity.",
            "Name who decides to start recovery, with a deputy.",
            "Add the criteria and the decision maker to the incident response plan.",
            "Record the decision and its time for every incident.",
            "Practise the decision in an incident exercise.",
        ),
        partial_how_to=(
            "Write down the criteria if the decision is made case by case.",
            "Name the decision maker and a deputy.",
            "Record the decision for every incident.",
        ),
        dependency="Process",
        time_horizon="Mid term",
        basis=(
            "The criteria need agreement between IT, management and any provider, and are best "
            "tested in an exercise, so they take longer than a single document."
        ),
        evidence_to_close=(
            "Section of the incident response plan with the recovery criteria",
            "Incident record showing the decision to start recovery",
        ),
    ),
    "RC.RP-02": RemediationTemplate(
        question_code="BCM-03",
        statement="Recovery priorities",
        issue=(
            "Without an agreed order of recovery, systems are restored as people get to them, so "
            "the services the business depends on can stay down longer than necessary."
        ),
        requirement=(
            "There is an agreed order in which systems are restored, based on business "
            "criticality, and it is followed and practised."
        ),
        task="Agree the order in which systems are recovered",
        task_description=(
            "Rank the systems by business criticality, agree the recovery order and target times "
            "with the business, write them into the continuity plan, and practise them."
        ),
        how_to=(
            "List the systems the business depends on, using the asset criticality ratings where "
            "they exist.",
            "Agree with the business owners the order of recovery and a target time for each.",
            "Write the order and the target times into the business continuity or incident "
            "response plan.",
            "Practise the recovery in an exercise and record the result.",
            "Update the order when systems or business priorities change.",
        ),
        partial_how_to=(
            "Write the recovery order down if it is only known informally.",
            "Add target times and the systems the current order misses.",
            "Practise it in an exercise and record the result.",
        ),
        dependency="Process",
        time_horizon="Mid term",
        basis=(
            "The order needs the business owners' agreement and an exercise to confirm it, so it "
            "takes some weeks."
        ),
        evidence_to_close=(
            "Recovery priorities in the business continuity or incident response plan",
            "Record of a recovery exercise",
        ),
    ),
    "RC.RP-05": RemediationTemplate(
        question_code="BCM-04",
        statement="Verification of restored systems",
        issue=(
            "Bringing a restored system back into use without checking it can reintroduce the "
            "attacker or corrupted data, and nobody may confirm that normal operation has resumed."
        ),
        requirement=(
            "Restored systems are checked for signs of compromise and correct operation before "
            "they are used again, and someone confirms the return to normal operation."
        ),
        task="Check restored systems before returning them to use",
        task_description=(
            "Add a recovery checklist with the verification steps for restored systems, and record "
            "who confirms that normal operation has resumed."
        ),
        how_to=(
            "Write a recovery checklist: scan for malware, check accounts and configuration, and "
            "test the main functions and the data.",
            "Name who confirms that a restored system can be used again.",
            "Apply the checklist after every restore, in incidents and in exercises.",
            "Record the checks and the confirmation of the return to normal operation.",
            "Update the checklist after each incident or exercise.",
        ),
        partial_how_to=(
            "Write down the verification steps if they are done informally.",
            "Name who confirms the return to normal operation.",
            "Record the checks and the confirmation after every restore.",
        ),
        dependency="Process",
        time_horizon="Short term",
        basis="A checklist and a named approver need no new tools and can be agreed quickly.",
        evidence_to_close=(
            "Recovery checklist or runbook with the verification steps",
            "Record confirming the return to normal operation after an incident or exercise",
        ),
    ),
}


# AGRC-278: when only non-privileged users have the PR.AA-03 MFA gap (risk_classification,
# NON_PRIVILEGED_MFA), administrators already use MFA, so the recommendation answers the staff
# question (RAC-01) instead of the administrators' one.
CONDITION_TEMPLATES = {
    ("PR.AA-03", NON_PRIVILEGED_MFA): RemediationTemplate(
        question_code="RAC-01",
        statement="Multi-factor authentication for all staff",
        issue=(
            "Staff accounts that sign in to email, cloud services or the internal network from "
            "outside the office with a password alone can be taken over with a single phished or "
            "reused password, which gives an attacker the mail and data that account can reach."
        ),
        requirement=(
            "Every staff account must use a second authentication factor for remote and cloud "
            "access, and this is enforced by policy, not left to each user."
        ),
        task="Enforce multi-factor authentication for all staff on remote and cloud access",
        task_description=(
            "Extend the second factor administrators already use to every staff account, through "
            "a central policy such as a conditional access policy for all users that covers email, "
            "cloud applications, VPN and remote desktop, with a short, documented list of "
            "exceptions."
        ),
        how_to=(
            "List the services staff reach from outside the office (email, cloud applications, "
            "VPN, remote desktop) and the accounts that use them.",
            "Choose the second factor for staff (authenticator app, or a hardware key where a "
            "phone cannot be used) and register it for each user.",
            "Enforce it centrally, for example with a conditional access policy that requires MFA "
            "for all users, and require MFA at the VPN or remote desktop gateway.",
            "Keep exceptions to a documented minimum, such as service accounts that cannot use "
            "MFA, and restrict where those accounts can sign in from.",
            "Check the MFA registration report and confirm that every staff account is registered "
            "and covered by the policy.",
        ),
        partial_how_to=(
            "Compare the staff accounts and the services they reach from outside the office with "
            "what the MFA policy covers today.",
            "Register a second factor for the staff who do not have one.",
            "Extend the enforcing policy to every user and to the remaining services, so MFA does "
            "not depend on each user's own setting.",
            "Document the remaining exceptions and check coverage again in the MFA registration "
            "report.",
        ),
        dependency="Technology",
        time_horizon="Short term",
        basis=(
            "Administrators already use a second factor, so the same policy can be extended to "
            "all staff, and a second factor blocks most takeovers of accounts through a phished "
            "or reused password."
        ),
        evidence_to_close=(
            "Conditional access policy requiring MFA for all users",
            "VPN or remote desktop gateway configuration showing MFA",
            "MFA registration report for all users",
        ),
    ),
}


# Recommendation selection is independent of the Aligo priority condition. A password gap
# keeps High priority even when administrators already use MFA.
CONDITION_TEMPLATES[("PR.AA-03", "password_standard")] = RemediationTemplate(
    question_code="PWD-01",
    statement="Password standards",
    issue="Weak password standards leave accounts exposed to guessed or reused passwords.",
    requirement="Every account is covered by an enforced password standard.",
    task="Enforce password standards across all systems",
    task_description="Extend the password standard to systems and accounts not fully covered today.",
    how_to=(
        "List the password requirements enforced by each system.",
        "Apply the agreed minimum length and password reuse restrictions to uncovered systems.",
        "Test enforcement and record remaining exceptions.",
    ),
    partial_how_to=(
        "Identify systems with weaker password requirements than the agreed standard.",
        "Apply the agreed minimum length and password reuse restrictions to uncovered systems.",
        "Test enforcement and record remaining exceptions.",
    ),
    dependency="Technology",
    time_horizon="Short term",
    basis="An enforced password standard addresses the assessed password-policy gap.",
    evidence_to_close=("Password policy settings for the affected systems",),
)
_password = CONDITION_TEMPLATES[("PR.AA-03", "password_standard")]
_staff = CONDITION_TEMPLATES[("PR.AA-03", NON_PRIVILEGED_MFA)]
CONDITION_TEMPLATES[("PR.AA-03", "password_and_staff_mfa")] = replace(
    _password,
    statement="Password standards and staff authentication",
    issue=_password.issue + " " + _staff.issue,
    requirement=_password.requirement + " " + _staff.requirement,
    task="Enforce password standards and close staff MFA gaps",
    task_description=_password.task_description + " " + _staff.task_description,
    how_to=_password.how_to + _staff.how_to,
    partial_how_to=_password.partial_how_to + _staff.partial_how_to,
    evidence_to_close=_password.evidence_to_close + _staff.evidence_to_close,
)


def select_template(
    control_code: str,
    condition: str | None = None,
    question_statuses: dict[str, str] | None = None,
) -> RemediationTemplate | None:
    """Use structured answers to target remaining gaps, without changing classification."""
    answers = question_statuses or {}
    if control_code == "PR.AA-03" and answers.get("IAM-01") == "implemented":
        password_gap = answers.get("PWD-01") in GAP_STATUS_ORDER
        staff_gap = answers.get("RAC-01") in GAP_STATUS_ORDER
        if password_gap:
            key = "password_and_staff_mfa" if staff_gap else "password_standard"
            return CONDITION_TEMPLATES[(control_code, key)]
        if staff_gap:
            return CONDITION_TEMPLATES[(control_code, NON_PRIVILEGED_MFA)]
    return CONDITION_TEMPLATES.get(
        (control_code, condition)
    ) or REMEDIATION_TEMPLATES.get(control_code)


@dataclass(frozen=True)
class RemediationRecommendation:
    # Fields with the same name as a RemediationTemplate field are copied from the template;
    # how_to and task_description are then chosen for the gap's status.
    control_code: str
    control_status: str
    priority: str
    risks: tuple[tuple[str, str], ...]  # from HU-17, most severe first
    question_code: str
    statement: str
    issue: str
    requirement: str
    task: str
    task_description: str
    how_to: tuple[str, ...]
    dependency: str
    time_horizon: str
    evidence_to_close: tuple[str, ...]
    justification: str


def recommend_remediation(
    gap: GapClassification, question_statuses: dict[str, str] | None = None
) -> RemediationRecommendation:
    """The recommendation for one classified gap.

    Raises ValueError for a control without a template, so a gap never gets an invented
    recommendation. The caller shows such a gap without a recommendation.
    """
    if gap.control_status not in GAP_STATUS_ORDER:
        raise ValueError(f"Control status {gap.control_status} is not a gap.")
    template = select_template(gap.control_code, gap.condition, question_statuses)
    if template is None:
        raise ValueError(f"No remediation template for control {gap.control_code}.")

    partial = gap.control_status == "partially_implemented"
    how_to = template.partial_how_to if partial else template.how_to
    task_description = (
        "Part of this is already in place. " + template.task_description
        if partial
        else template.task_description
    )
    justification = (
        f"{gap.control_code} was assessed as {STATUS_LABELS[gap.control_status].lower()} "
        f"(question {template.question_code}). {template.issue} "
        f"Recommended: {template.task}. {template.basis} "
        f"Priority {gap.priority}: {gap.reason}"
    )
    from_template = {
        field.name: getattr(template, field.name)
        for field in fields(RemediationRecommendation)
        if hasattr(template, field.name)
    }
    from_template.update(how_to=how_to, task_description=task_description)
    return RemediationRecommendation(
        **from_template,
        control_code=gap.control_code,
        control_status=gap.control_status,
        priority=gap.priority,
        risks=gap.risks,
        justification=justification,
    )


def recommend_for_gaps(
    gaps: list[GapClassification],
    question_statuses: dict[str, dict[str, str]] | None = None,
) -> list[tuple[GapClassification, RemediationRecommendation | None]]:
    """Each gap with its recommendation, in the HU-17 order of the gaps (most critical first).

    A gap whose control has no template is kept with None, so one missing template does not
    fail the whole plan and the caller can show that gap without a recommendation.
    """
    plan = []
    for gap in order_gaps(gaps):
        try:
            plan.append(
                (
                    gap,
                    recommend_remediation(
                        gap, (question_statuses or {}).get(gap.control_code)
                    ),
                )
            )
        except ValueError:
            plan.append((gap, None))
    return plan


def group_by_time_horizon(
    recommendations: list[RemediationRecommendation],
) -> dict[str, list[RemediationRecommendation]]:
    """Short, mid and long term buckets, keeping the given order inside each bucket."""
    groups: dict[str, list[RemediationRecommendation]] = {horizon: [] for horizon in TIME_HORIZONS}
    for recommendation in recommendations:
        groups[recommendation.time_horizon].append(recommendation)
    return groups


def remediation_output(recommendation: RemediationRecommendation) -> dict:
    """The recommendation as stored in the trace output and shown in the remediation plan."""
    return {
        "kind": "remediation",
        "control_code": recommendation.control_code,
        "control_status": recommendation.control_status,
        "question_code": recommendation.question_code,
        "priority": recommendation.priority,
        "risks": [
            {"name": name, "severity": severity} for name, severity in recommendation.risks
        ],
        "statement": recommendation.statement,
        "issue": recommendation.issue,
        "requirement": recommendation.requirement,
        "task": recommendation.task,
        "task_description": recommendation.task_description,
        "how_to": list(recommendation.how_to),
        "dependency": recommendation.dependency,
        "time_horizon": recommendation.time_horizon,
        "evidence_to_close": list(recommendation.evidence_to_close),
        "is_preliminary": True,
        "rules_id": RULE_ID,
        "rules_version": RULE_VERSION,
        "rules_provisional": RULES_PROVISIONAL,
        # Priority and risks come from the HU-17 classification; this names the rule that set them.
        "classification_rules_id": CLASSIFICATION_RULE_ID,
        "classification_rules_version": CLASSIFICATION_RULE_VERSION,
    }


def build_remediation_trace(
    organization_id: UUID,
    assessment_id: UUID,
    recommendation: RemediationRecommendation,
    kb_version: str,
    sources: list[TraceSource],
) -> DecisionTrace:
    """The decision trace of one recommendation.

    sources are the sources of the control result's own decision (usually the participant's
    answers), so the recommendation is linked to what the gap is based on.

    This is the gap's finding: its output carries the HU-17 priority and risks, with the
    classification rule and version, next to the recommendation. A gap with a recommendation is
    recorded with this one finding_generated trace, not also with the classification trace, so
    each gap is counted once. The classification trace is the finding only for a gap without a
    recommendation.

    Every recommendation is preliminary and requires a consultant's review (HU-19), whether or
    not the templates are still provisional.
    """
    return DecisionTrace(
        organization_id=organization_id,
        assessment_id=assessment_id,
        decision_type="finding_generated",
        control_ids=[recommendation.control_code],
        sources=sources,
        actor_type="agent",
        prompt_id=RULE_ID,
        prompt_version=RULE_VERSION,
        kb_version=kb_version,
        output=remediation_output(recommendation),
        rationale=recommendation.justification,
        requires_human_review=True,
    )
