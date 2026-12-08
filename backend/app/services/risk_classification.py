"""Risk classification and ordering of assessment gaps (HU-17).

HU-17: as a security officer at the assessed organization, I want to see the gaps
ordered by criticality, so that I know where to start when I cannot tackle them all.

The rules follow Aligo's classification guide (handover 06_classification):

- Priority (Critical, High, Medium, Low) is a property of the control and its risk
  exposure. It does not depend on the control status or on the remediation effort.
- Each gap carries named risks. The severity (Extreme, High, Medium, Low) belongs to the
  risk and is fixed: the rule only selects which risks apply.

Aligo's materials give a severity for only four of the eight risk names in the guide. A rule
may still name one of the other four when it is the risk that fits the control, but its
severity stays empty ("pending Aligo") instead of being invented, and it does not count when
the gaps are ordered (AGRC-202). A rule may also name no risk when none of Aligo's names fits.

The classification is a deterministic rule, not a model call. Its decision trace uses
prompt_id "rule:risk-classification" (docs/design/trace-schema.md), so every priority
and risk can be traced back to this rule and its version.

The per-control priorities and risk selections are provisional until Aligo or the
Product Owner confirms them (decisions form, Q3). A test checks that every control in a
knowledge-base scope has a rule or is listed in CONTROLS_AWAITING_RULES
(app/services/assessment_scope.py), so a new control cannot be left unclassified by mistake.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from uuid import UUID

from app.schemas.decision_trace import DecisionTrace, TraceSource

RULE_ID = "rule:risk-classification"
# 0.2 (AGRC-202): rules for the 19 subcategories csf-0.3 adds, and risks without a severity.
# 0.3 (AGRC-278): a PR.AA-03 gap that only non-privileged users have is Medium (Aligo, Q3).
RULE_VERSION = "0.3"
RULES_PROVISIONAL = True

# Aligo's value sets, most important first.
PRIORITY_ORDER = ("Critical", "High", "Medium", "Low")
SEVERITY_ORDER = ("Extreme", "High", "Medium", "Low")

# Control statuses that make a control a gap. A not_implemented gap comes before a
# partially_implemented gap when everything else is equal.
GAP_STATUS_ORDER = ("not_implemented", "partially_implemented")

# Risk vocabulary with fixed severities, taken only from Aligo's handover materials:
# - Unauthorized access: classification guide, section 2, and the finding data model
# - System compromise: Risk Remediation Plan (Aligo Demo), Key Risks
# - Privilege escalation: finding data model, example of the risks field
# - Improper assignment of privileged functions: Risk Remediation Plan (Aligo Demo), Key Risks
RISK_SEVERITIES = {
    "Unauthorized access": "Extreme",
    "System compromise": "Extreme",
    "Privilege escalation": "High",
    "Improper assignment of privileged functions": "High",
}

# Named in the classification guide, but no Aligo material gives their severity. A rule may
# name them, and they are shown with no severity until Aligo confirms one. "Use of product /
# service" is not assigned to any control, because the guide does not say what it covers.
RISKS_WITHOUT_SEVERITY = (
    "Unaddressed vulnerabilities",
    "Lack of individual accountability",
    "Lack of third-party controls oversight",
    "Use of product / service",
)


@dataclass(frozen=True)
class ControlRule:
    priority: str
    risks: tuple[str, ...]  # may be empty when no risk name in Aligo's list fits the control
    reason: str


# Provisional rules. Each reason points to the pattern in section 1 of the classification guide:
# Critical for foundational controls whose absence enables broad compromise, High for privileged
# access, periodic review and controls that others depend on, Medium for controls that extend or
# monitor an existing capability. "Priority rises with blast radius and with how many other
# controls depend on this one holding."
CONTROL_RULES = {
    # --- demo-0.2 (confirmed by the PO for the Alpha and the Beta) --------------------------------
    "PR.AA-01": ControlRule(
        priority="High",
        risks=("Unauthorized access",),
        reason=(
            "Identity and credential lifecycle, including disabling accounts of people who leave, "
            "is access management (guide, section 1: High)."
        ),
    ),
    # High, or Medium when only non-privileged users have the MFA gap (AGRC-278, see below).
    "PR.AA-03": ControlRule(
        priority="High",
        risks=("Unauthorized access", "System compromise"),
        reason=(
            "Authentication of administrator accounts governs privileged access "
            "(guide, section 1: High)."
        ),
    ),
    "PR.AA-05": ControlRule(
        priority="High",
        risks=(
            "Unauthorized access",
            "Privilege escalation",
            "Improper assignment of privileged functions",
        ),
        reason=(
            "Least privilege and periodic access review are privileged account restriction and "
            "account audit (guide, section 1: High)."
        ),
    ),
    # --- csf-0.3: the 19 subcategories it adds (AGRC-202, approved by the PO) ---------------------
    "GV.PO-01": ControlRule(
        priority="High",
        risks=("Lack of individual accountability",),
        reason=(
            "An approved and communicated security policy is the basis that the other controls "
            "depend on (guide, section 1: priority rises with how many controls depend on it)."
        ),
    ),
    "GV.PO-02": ControlRule(
        priority="Medium",
        risks=("Lack of individual accountability",),
        reason=(
            "Reviewing the policy keeps an existing control current "
            "(guide, section 1: Medium, it extends an existing capability)."
        ),
    ),
    "ID.AM-01": ControlRule(
        priority="High",
        risks=("System compromise", "Unaddressed vulnerabilities"),
        reason=(
            "Devices that are not inventoried cannot be patched, protected or monitored, so most "
            "other controls depend on the hardware inventory (guide, section 1)."
        ),
    ),
    "ID.AM-02": ControlRule(
        priority="High",
        risks=("Unaddressed vulnerabilities", "Lack of third-party controls oversight"),
        reason=(
            "Software and services that are not inventoried, cloud and SaaS included, escape "
            "patching and supplier oversight, and other controls depend on the inventory "
            "(guide, section 1)."
        ),
    ),
    "ID.AM-05": ControlRule(
        priority="Medium",
        risks=("Unaddressed vulnerabilities",),
        reason=(
            "Ranking assets by criticality directs protection to where it matters most; it "
            "refines an existing inventory (guide, section 1: Medium)."
        ),
    ),
    "ID.AM-07": ControlRule(
        priority="Medium",
        risks=("Unauthorized access",),
        reason=(
            "Knowing which sensitive data the organization holds, where and who owns it, decides "
            "what has to be protected; it extends the asset inventory (guide, section 1: Medium)."
        ),
    ),
    "PR.AA-02": ControlRule(
        priority="High",
        risks=("Unauthorized access", "Lack of individual accountability"),
        reason=(
            "Confirming identities before issuing accounts, and avoiding shared logins, is access "
            "management (guide, section 1: High)."
        ),
    ),
    "PR.DS-01": ControlRule(
        priority="Medium",
        risks=("Unauthorized access",),
        reason=(
            "Encryption at rest limits what a lost device or copied storage exposes; it extends "
            "existing protection (guide, section 1: Medium)."
        ),
    ),
    "PR.DS-02": ControlRule(
        priority="Medium",
        risks=("Unauthorized access",),
        reason=(
            "Encryption in transit keeps data from being read on the network; it extends existing "
            "protection (guide, section 1: Medium)."
        ),
    ),
    "PR.DS-11": ControlRule(
        priority="Critical",
        risks=("System compromise",),
        reason=(
            "Without separate, working backups, a ransomware or destructive attack can make data "
            "permanently unrecoverable, and every recovery depends on them "
            "(guide, section 1: Critical, a foundational control)."
        ),
    ),
    "DE.CM-01": ControlRule(
        priority="Medium",
        risks=("System compromise",),
        reason="Network monitoring and alerting (guide, section 1: log monitoring and alerting is Medium).",
    ),
    "DE.CM-03": ControlRule(
        priority="Medium",
        risks=("Unauthorized access", "Privilege escalation"),
        reason=(
            "Monitoring sign-ins and administrator actions is log monitoring and alerting "
            "(guide, section 1: Medium)."
        ),
    ),
    "DE.CM-09": ControlRule(
        priority="Medium",
        risks=("System compromise",),
        reason=(
            "Monitoring endpoints and email for malicious activity is monitoring and alerting "
            "(guide, section 1: Medium)."
        ),
    ),
    "RS.MA-02": ControlRule(
        priority="Medium",
        risks=("System compromise",),
        reason=(
            "Triaging incident reports decides whether a compromise is caught early; it acts on "
            "what monitoring finds (guide, section 1: Medium)."
        ),
    ),
    "RS.MA-03": ControlRule(
        priority="Medium",
        risks=("System compromise",),
        reason=(
            "Categorizing and prioritizing incidents makes the most serious ones handled first; it "
            "refines an existing response (guide, section 1: Medium)."
        ),
    ),
    "RS.MA-04": ControlRule(
        priority="Medium",
        risks=("System compromise", "Lack of individual accountability"),
        reason=(
            "Defined escalation makes sure serious incidents reach the people who must act; it "
            "refines an existing response (guide, section 1: Medium)."
        ),
    ),
    "RS.MA-05": ControlRule(
        priority="Medium",
        risks=("System compromise",),
        reason=(
            "Starting recovery before an incident is contained can bring a compromised system back; "
            "the criteria refine an existing response (guide, section 1: Medium)."
        ),
    ),
    "RC.RP-02": ControlRule(
        priority="Medium",
        risks=(),
        reason=(
            "Restoring systems in order of business criticality limits how long critical services "
            "stay down (guide, section 1: Medium). No risk name in Aligo's list describes an "
            "outage, so no risk is assigned until Aligo confirms one (decisions form, Q3)."
        ),
    ),
    "RC.RP-05": ControlRule(
        priority="Medium",
        risks=("System compromise",),
        reason=(
            "Checking restored systems before they are used again prevents bringing back a "
            "compromised system (guide, section 1: Medium)."
        ),
    ),
}


# AGRC-278. Aligo's answer to Q3 of the decisions form (7 December 2026) approves High for
# PR.AA-03, with one condition: "If the MFA gap affects only regular, non-privileged users,
# priority is Medium." The severity of its risks does not change.
#
# The signal is the interview: the question on MFA for administrator accounts and the one on MFA
# for all staff signing in remotely or to cloud services. The rule only lowers the priority when
# the administrators' answer is implemented, the staff answer shows the gap, and no other question
# behind the result (the password standard, PWD-01) shows a gap, since Aligo's condition is about
# MFA only. Anything else, an unanswered administrators' question included, keeps High: when it
# is unclear who the gap affects, the consultant decides. The Microsoft 365 checks give no signal
# here: "MFA is required for all users" does not say whether administrators are covered.
PRIVILEGED_MFA_QUESTION = "IAM-01"  # "Do accounts with administrator privileges use a second factor ...?"
STAFF_MFA_QUESTION = "RAC-01"  # "When staff sign in ... from outside the office, ... a second factor ...?"
NON_PRIVILEGED_MFA = "non_privileged_mfa"  # GapClassification.condition when it applies
NON_PRIVILEGED_MFA_PRIORITY = "Medium"
NON_PRIVILEGED_MFA_REASON = (
    "The MFA gap affects only regular, non-privileged users: administrator accounts use MFA "
    "({privileged}: implemented) and other staff are not fully covered ({staff}: {staff_status}). "
    "Aligo, 7 December 2026 (decisions form, Q3): if the MFA gap affects only regular, "
    "non-privileged users, priority is Medium."
)


def mfa_gap_only_for_non_privileged(question_statuses: Mapping[str, str]) -> bool:
    """Whether the answers behind a PR.AA-03 result show an MFA gap for non-privileged users only."""
    if question_statuses.get(PRIVILEGED_MFA_QUESTION) != "implemented":
        return False
    if question_statuses.get(STAFF_MFA_QUESTION) not in GAP_STATUS_ORDER:
        return False
    return not any(
        status in GAP_STATUS_ORDER
        for code, status in question_statuses.items()
        if code not in (PRIVILEGED_MFA_QUESTION, STAFF_MFA_QUESTION)
    )


@dataclass(frozen=True)
class GapClassification:
    control_code: str
    control_status: str
    priority: str
    # (risk name, severity), most severe first. The severity is None for a risk Aligo has not
    # rated yet; those come after the rated ones, in the order of the rule.
    risks: tuple[tuple[str, str | None], ...]
    reason: str
    # The Aligo condition that changed the rule's priority, if one applies (AGRC-278:
    # NON_PRIVILEGED_MFA). The remediation follows it, so it does not recommend fixing what is in place.
    condition: str | None = None

    @property
    def worst_severity(self) -> str | None:
        """The most severe rated risk, or None when no risk of the gap has a severity yet."""
        rated = [severity for _, severity in self.risks if severity is not None]
        return rated[0] if rated else None


def classify_gap(control_code: str, control_status: str) -> GapClassification | None:
    """Priority and risks of one control result.

    Returns None when the status is not a gap (implemented, not_applicable, not_assessed).
    Raises ValueError for a control without a rule, or whose rule names a risk that is not in
    Aligo's vocabulary, so a gap is never given an invented priority or risk.
    """
    if control_status not in GAP_STATUS_ORDER:
        return None
    rule, risks = control_classification(control_code)
    return GapClassification(
        control_code=control_code,
        control_status=control_status,
        priority=rule.priority,
        risks=risks,
        reason=rule.reason,
    )


def control_classification(
    control_code: str,
) -> tuple[ControlRule, tuple[tuple[str, str | None], ...]]:
    """The rule of a control and its risks, most severe first, whatever the control's status.

    Priority belongs to the control, not to its status, so a control that is fulfilled keeps the
    same priority and risks (the Cynomi export, AGRC-205, needs them for every finding). Raises
    ValueError for a control without a rule or with a risk outside Aligo's vocabulary.
    """
    rule = CONTROL_RULES.get(control_code)
    if rule is None:
        raise ValueError(f"No risk classification rule for control {control_code}.")
    unknown = [
        name for name in rule.risks if name not in RISK_SEVERITIES and name not in RISKS_WITHOUT_SEVERITY
    ]
    if unknown:
        raise ValueError(
            f"Rule for control {control_code} names risks outside Aligo's list: {', '.join(unknown)}."
        )

    rated = sorted(
        ((name, RISK_SEVERITIES[name]) for name in rule.risks if name in RISK_SEVERITIES),
        key=lambda risk: SEVERITY_ORDER.index(risk[1]),
    )
    unrated = [(name, None) for name in rule.risks if name not in RISK_SEVERITIES]
    return rule, tuple(rated + unrated)


def _severity_rank(severity: str | None) -> int:
    # A gap with no rated risk comes after every gap with one, at the same priority.
    return SEVERITY_ORDER.index(severity) if severity is not None else len(SEVERITY_ORDER)


def order_gaps(gaps: list[GapClassification]) -> list[GapClassification]:
    """Gaps ordered by criticality, where to start first.

    1. Priority: Critical, High, Medium, Low.
    2. Most severe rated risk: Extreme, High, Medium, Low, then gaps without a rated risk.
    3. Status: not_implemented before partially_implemented.
    4. Control code, so the order is always the same.
    """
    return sorted(
        gaps,
        key=lambda gap: (
            PRIORITY_ORDER.index(gap.priority),
            _severity_rank(gap.worst_severity),
            GAP_STATUS_ORDER.index(gap.control_status),
            gap.control_code,
        ),
    )


def apply_aligo_conditions(
    gap: GapClassification | None, question_statuses: Mapping[str, str] | None
) -> GapClassification | None:
    """The gap with Aligo's conditions on the rules applied (AGRC-278).

    question_statuses is the status each interview question behind the result closed with
    (question code -> status). Only the PR.AA-03 MFA condition reads it: when it applies, the gap
    gets Medium and a reason that cites Aligo's answer, and its risks stay the same. Without
    answers, or when the condition does not apply, the gap keeps the rule's priority.
    """
    if gap is None or not question_statuses:
        return gap
    if gap.control_code == "PR.AA-03" and mfa_gap_only_for_non_privileged(question_statuses):
        return replace(
            gap,
            priority=NON_PRIVILEGED_MFA_PRIORITY,
            reason=NON_PRIVILEGED_MFA_REASON.format(
                privileged=PRIVILEGED_MFA_QUESTION,
                staff=STAFF_MFA_QUESTION,
                staff_status=question_statuses[STAFF_MFA_QUESTION].replace("_", " "),
            ),
            condition=NON_PRIVILEGED_MFA,
        )
    return gap


def classification_output(gap: GapClassification) -> dict:
    """The classification as stored in the trace output and shown in the gap list."""
    return {
        "control_code": gap.control_code,
        "control_status": gap.control_status,
        "priority": gap.priority,
        "risks": [{"name": name, "severity": severity} for name, severity in gap.risks],
        "rules_version": RULE_VERSION,
        "rules_provisional": RULES_PROVISIONAL,
    }


def risks_text(risks: tuple[tuple[str, str | None], ...]) -> str:
    """The risks in a sentence, saying which have no severity from Aligo yet."""
    if not risks:
        return "none of Aligo's risk names fits this control yet"
    return ", ".join(
        f"{name} ({severity})" if severity is not None else f"{name} (severity pending Aligo)"
        for name, severity in risks
    )


def build_classification_trace(
    organization_id: UUID,
    assessment_id: UUID,
    gap: GapClassification,
    kb_version: str,
    sources: list[TraceSource],
) -> DecisionTrace:
    """The decision trace of one classified gap.

    sources are the sources of the control result's own decision (usually the
    participant's answers), so the classification is linked to what the gap is based on.
    """
    return DecisionTrace(
        organization_id=organization_id,
        assessment_id=assessment_id,
        decision_type="finding_generated",
        control_ids=[gap.control_code],
        sources=sources,
        actor_type="agent",
        prompt_id=RULE_ID,
        prompt_version=RULE_VERSION,
        kb_version=kb_version,
        output=classification_output(gap),
        rationale=f"{gap.control_code} is {gap.priority}: {gap.reason} Risks: {risks_text(gap.risks)}.",
    )
