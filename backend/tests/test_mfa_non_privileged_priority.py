"""AGRC-278: a PR.AA-03 MFA gap that only regular, non-privileged users have is Medium priority.

Aligo's answer to Q3 (7 December 2026) approves High for PR.AA-03, with one condition: "If the MFA
gap affects only regular, non-privileged users, priority is Medium." The signal is the interview:
IAM-01 asks about MFA for administrator accounts and RAC-01 about MFA for all staff on remote and
cloud access. When it is unclear who the gap affects, the priority stays High.
"""

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.schemas.decision_trace import TraceSource
from app.services.gaps import build_gap_list
from app.services.knowledge_bases import load_knowledge_base
from app.services.remediation import RULE_VERSION as REMEDIATION_RULE_VERSION
from app.services.remediation import (
    CONDITION_TEMPLATES,
    DEPENDENCIES,
    REMEDIATION_TEMPLATES,
    TIME_HORIZONS,
    recommend_remediation,
    remediation_output,
)
from app.services.reports.source import DbReportSource, _answers_in_trace
from app.services.risk_classification import (
    CONTROL_RULES,
    NON_PRIVILEGED_MFA,
    RULE_VERSION,
    apply_aligo_conditions,
    build_classification_trace,
    order_gaps,
)
from app.services.risk_classification import classify_gap as classify_by_rule
from tests.test_gaps import agent_version, consultant_version, report_input
from tests.test_report_db_source import (  # noqa: F401 (db is a fixture)
    db,
    make_assessment,
    make_control,
    make_organization,
    make_result,
    make_review,
    make_trace,
    make_user,
)

ONLY_STAFF = {"IAM-01": "implemented", "PWD-01": "implemented", "RAC-01": "not_implemented"}


def classify_gap(code, status, question_statuses=None):
    """The classification the gap list gives: the rule, then Aligo's conditions (AGRC-278)."""
    return apply_aligo_conditions(classify_by_rule(code, status), question_statuses)


def priority(question_statuses, status="not_implemented", code="PR.AA-03"):
    return classify_gap(code, status, question_statuses).priority


# --- The rule ---------------------------------------------------------------------------------


def test_administrators_without_mfa_keep_high():
    assert priority({"IAM-01": "not_implemented", "RAC-01": "not_implemented"}) == "High"
    assert priority({"IAM-01": "not_implemented", "RAC-01": "implemented"}) == "High"
    assert priority({"IAM-01": "partially_implemented", "RAC-01": "not_implemented"}) == "High"


def test_only_regular_users_without_mfa_is_medium_with_aligo_as_the_source():
    gap = classify_gap("PR.AA-03", "partially_implemented", ONLY_STAFF)

    assert gap.priority == "Medium"
    assert gap.condition == NON_PRIVILEGED_MFA
    assert gap.reason == (
        "The MFA gap affects only regular, non-privileged users: administrator accounts use MFA "
        "(IAM-01: implemented) and other staff are not fully covered (RAC-01: not implemented). "
        "Aligo, 7 December 2026 (decisions form, Q3): if the MFA gap affects only regular, "
        "non-privileged users, priority is Medium."
    )


def test_the_severity_of_the_risks_does_not_change():
    high = classify_gap("PR.AA-03", "not_implemented")
    medium = classify_gap("PR.AA-03", "not_implemented", ONLY_STAFF)

    assert medium.risks == high.risks == (("Unauthorized access", "Extreme"), ("System compromise", "Extreme"))


@pytest.mark.parametrize("staff", ["not_implemented", "partially_implemented"])
def test_staff_answer_not_or_partially_implemented_is_medium(staff):
    gap = classify_gap("PR.AA-03", "partially_implemented", {"IAM-01": "implemented", "RAC-01": staff})

    assert gap.priority == "Medium"
    assert f"(RAC-01: {staff.replace('_', ' ')})" in gap.reason


@pytest.mark.parametrize(
    "answers",
    [
        {},  # no answers known: a consultant's version, or a result without a trace
        {"RAC-01": "not_implemented"},  # administrators not asked
        {"IAM-01": "not_assessed", "RAC-01": "not_implemented"},  # administrators unanswered
        {"IAM-01": "not_applicable", "RAC-01": "not_implemented"},
    ],
)
def test_unknown_administrator_coverage_keeps_high(answers):
    assert priority(answers) == "High"


def test_no_answers_at_all_keeps_the_rule():
    gap = classify_gap("PR.AA-03", "not_implemented", None)

    assert (gap.priority, gap.reason, gap.condition) == ("High", CONTROL_RULES["PR.AA-03"].reason, None)


@pytest.mark.parametrize("password", [None, "not_implemented"])
@pytest.mark.parametrize("staff", [None, "implemented", "not_applicable", "not_assessed"])
def test_a_gap_that_is_not_in_the_staff_answer_keeps_high(staff, password):
    answers = {"IAM-01": "implemented"}
    for code, status in (("PWD-01", password), ("RAC-01", staff)):
        if status is not None:
            answers[code] = status

    assert priority(answers) == "High"


@pytest.mark.parametrize("password", ["not_implemented", "partially_implemented"])
def test_a_password_gap_as_well_keeps_high(password):
    # Aligo's condition is about MFA: a gap in the password standard (PWD-01) is not covered by it.
    assert priority({"IAM-01": "implemented", "PWD-01": password, "RAC-01": "not_implemented"}) == "High"


@pytest.mark.parametrize("password", ["implemented", "not_applicable", "not_assessed", None])
def test_no_password_gap_still_gives_medium(password):
    answers = {"IAM-01": "implemented", "RAC-01": "not_implemented"}
    if password is not None:
        answers["PWD-01"] = password

    assert priority(answers) == "Medium"


def test_a_result_that_is_not_a_gap_stays_unclassified():
    assert classify_gap("PR.AA-03", "implemented", ONLY_STAFF) is None


def test_other_controls_are_not_changed_by_the_mfa_answers():
    assert priority(ONLY_STAFF, code="PR.AA-01") == CONTROL_RULES["PR.AA-01"].priority
    assert classify_gap("PR.AA-01", "not_implemented", ONLY_STAFF).condition is None


def test_a_medium_mfa_gap_comes_after_the_high_gaps():
    gaps = [
        classify_gap("PR.AA-03", "not_implemented", ONLY_STAFF),
        classify_gap("PR.AA-05", "partially_implemented"),
        classify_gap("PR.AA-01", "partially_implemented"),
    ]

    ordered = order_gaps(gaps)

    assert [(gap.control_code, gap.priority) for gap in ordered] == [
        ("PR.AA-01", "High"),
        ("PR.AA-05", "High"),
        ("PR.AA-03", "Medium"),
    ]


def test_the_trace_records_medium_with_the_new_rule_version():
    gap = classify_gap("PR.AA-03", "not_implemented", ONLY_STAFF)
    trace = build_classification_trace(
        uuid4(), uuid4(), gap, "csf-0.3", [TraceSource(type="interview_turn", ref="turn:3")]
    )

    assert RULE_VERSION == "0.3"
    assert (trace.prompt_version, trace.output["priority"], trace.output["rules_version"]) == ("0.3", "Medium", "0.3")
    assert "Aligo, 7 December 2026" in trace.rationale


# --- The recommendation follows the condition ---------------------------------------------------


def test_the_staff_template_uses_aligo_values_and_answers_rac_01():
    template = CONDITION_TEMPLATES[("PR.AA-03", NON_PRIVILEGED_MFA)]
    question = next(
        question for question in load_knowledge_base("csf-0.3").questions if question.code == template.question_code
    )

    assert template.question_code == "RAC-01"
    assert "PR.AA-03" in [mapping.node_code for mapping in question.mappings]
    assert list(template.evidence_to_close) == question.evidence_examples
    assert template.dependency in DEPENDENCIES and template.time_horizon in TIME_HORIZONS
    assert len(template.how_to) >= 3 and len(template.partial_how_to) >= 3
    assert template.how_to != template.partial_how_to


def test_a_medium_mfa_gap_gets_the_staff_recommendation():
    recommendation = recommend_remediation(classify_gap("PR.AA-03", "not_implemented", ONLY_STAFF))
    template = CONDITION_TEMPLATES[("PR.AA-03", NON_PRIVILEGED_MFA)]

    assert recommendation.task == "Enforce multi-factor authentication for all staff on remote and cloud access"
    assert recommendation.how_to == template.how_to
    assert recommendation.priority == "Medium"
    assert recommendation.justification.startswith("PR.AA-03 was assessed as not implemented (question RAC-01).")
    assert "Priority Medium: The MFA gap affects only regular, non-privileged users" in recommendation.justification
    output = remediation_output(recommendation)
    assert REMEDIATION_RULE_VERSION == "0.3"
    assert (output["rules_version"], output["classification_rules_version"]) == ("0.3", "0.3")


def test_a_partial_medium_mfa_gap_starts_from_what_exists():
    recommendation = recommend_remediation(classify_gap("PR.AA-03", "partially_implemented", ONLY_STAFF))

    assert recommendation.how_to == CONDITION_TEMPLATES[("PR.AA-03", NON_PRIVILEGED_MFA)].partial_how_to


def test_a_high_mfa_gap_keeps_the_administrator_recommendation():
    answers = {"IAM-01": "not_implemented", "RAC-01": "not_implemented"}
    recommendation = recommend_remediation(classify_gap("PR.AA-03", "not_implemented", answers))

    assert recommendation.task == REMEDIATION_TEMPLATES["PR.AA-03"].task
    assert recommendation.justification.startswith("PR.AA-03 was assessed as not implemented (question IAM-01).")


# --- The gap list --------------------------------------------------------------------------------

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def test_the_gap_list_uses_the_answers_behind_an_accepted_agent_result():
    data = report_input(**{"PR.AA-03": [agent_version("not_implemented", review_outcome="accepted")]})
    data.question_statuses = {"PR.AA-03": ONLY_STAFF}

    gap = build_gap_list(data, NOW).gaps[0]

    assert (gap.control_code, gap.priority) == ("PR.AA-03", "Medium")
    assert gap.reason.startswith("The MFA gap affects only regular, non-privileged users")
    assert gap.remediation.task == "Enforce multi-factor authentication for all staff on remote and cloud access"


def test_a_consultant_version_keeps_high_whatever_the_interview_said():
    data = report_input(**{"PR.AA-03": [consultant_version("not_implemented")]})
    data.question_statuses = {"PR.AA-03": ONLY_STAFF}

    gap = build_gap_list(data, NOW).gaps[0]

    assert (gap.priority, gap.reason) == ("High", CONTROL_RULES["PR.AA-03"].reason)


def test_without_answers_the_gap_list_keeps_high():
    data = report_input(**{"PR.AA-03": [agent_version("not_implemented", review_outcome="accepted")]})

    assert build_gap_list(data, NOW).gaps[0].priority == "High"


# --- Reading the answers from the result's own trace (PostgreSQL) -------------------------------


def _csf_assessment(db):
    organization = make_organization(db)
    assessment = make_assessment(db, organization, kb_version="csf-0.3")
    control = make_control(db, organization, assessment)
    return organization, assessment, control


def _combined_trace(db, organization, assessment, answers):
    return make_trace(
        db,
        organization,
        assessment,
        kb_version="csf-0.3",
        prompt_id="rule:combined_answers",
        output={
            "question_code": list(answers)[-1],
            "status": "partially_implemented",
            "combined_from": [
                {"question_code": code, "status": status, "reason": "Answer."} for code, status in answers.items()
            ],
        },
    )


def test_a_combined_result_gives_every_question_it_combined(db):
    organization, assessment, control = _csf_assessment(db)
    trace = _combined_trace(db, organization, assessment, ONLY_STAFF)
    make_result(db, organization, control, control_status="partially_implemented", trace_id=trace.id)

    data = DbReportSource().load(db, organization.id, assessment.id)

    assert data.question_statuses == {"PR.AA-03": ONLY_STAFF}


def test_a_single_answer_gives_its_own_question(db):
    organization, assessment, control = _csf_assessment(db)
    trace = make_trace(
        db, organization, assessment, output={"question_code": "IAM-01", "status": "not_implemented"}
    )
    make_result(db, organization, control, control_status="not_implemented", trace_id=trace.id)

    data = DbReportSource().load(db, organization.id, assessment.id)

    assert data.question_statuses == {"PR.AA-03": {"IAM-01": "not_implemented"}}


def test_only_the_latest_agent_version_is_read(db):
    organization, assessment, control = _csf_assessment(db)
    first = make_trace(db, organization, assessment, output={"question_code": "IAM-01", "status": "implemented"})
    older = make_result(db, organization, control, control_status="implemented", trace_id=first.id)
    latest_trace = _combined_trace(db, organization, assessment, ONLY_STAFF)
    make_result(
        db,
        organization,
        control,
        version_no=2,
        based_on_result_id=older.id,
        control_status="partially_implemented",
        trace_id=latest_trace.id,
    )

    data = DbReportSource().load(db, organization.id, assessment.id)

    assert data.question_statuses == {"PR.AA-03": ONLY_STAFF}


def test_a_consultant_version_on_top_gives_no_answers(db):
    organization, assessment, control = _csf_assessment(db)
    user = make_user(db)
    trace = _combined_trace(db, organization, assessment, ONLY_STAFF)
    agent = make_result(db, organization, control, control_status="partially_implemented", trace_id=trace.id)
    # As in expert review: the consultant's version cites its human_review trace.
    review_trace = make_trace(
        db,
        organization,
        assessment,
        decision_type="human_review",
        actor_type="aligo_consultant",
        actor_user_id=user.id,
        prompt_id=None,
        prompt_version=None,
        reviews_trace_id=trace.id,
        review_outcome="modified",
        output={"outcome": "modified", "modified_result": {"control_status": "not_implemented"}},
    )
    make_result(
        db,
        organization,
        control,
        trace_id=review_trace.id,
        version_no=2,
        based_on_result_id=agent.id,
        author_actor="aligo_consultant",
        author_user_id=user.id,
        control_status="not_implemented",
    )

    data = DbReportSource().load(db, organization.id, assessment.id)

    assert data.question_statuses == {}


def test_a_result_without_a_trace_or_with_an_unreadable_one_gives_no_answers(db):
    organization, assessment, control = _csf_assessment(db)
    make_result(db, organization, control, control_status="not_implemented")
    other = make_control(db, organization, assessment, control_code="PR.AA-01", control_title="Identities")
    trace = make_trace(
        db,
        organization,
        assessment,
        control_ids=["PR.AA-01"],
        output={"status": "not_implemented", "combined_from": [1, {"status": "x"}]},
    )
    make_result(db, organization, other, control_status="not_implemented", trace_id=trace.id)

    data = DbReportSource().load(db, organization.id, assessment.id)

    assert data.question_statuses == {}


@pytest.mark.parametrize("output", [None, [], "implemented", {"combined_from": "IAM-01"}, {"status": "implemented"}])
def test_a_trace_output_that_names_no_question_gives_no_answers(output):
    assert _answers_in_trace(output) == {}


def test_end_to_end_an_accepted_combined_result_is_a_medium_gap(db):
    organization, assessment, control = _csf_assessment(db)
    user = make_user(db)
    trace = _combined_trace(db, organization, assessment, ONLY_STAFF)
    result = make_result(db, organization, control, control_status="partially_implemented", trace_id=trace.id)
    make_review(db, organization, result, user, outcome="accepted")

    gap_list = build_gap_list(DbReportSource().load(db, organization.id, assessment.id), NOW)

    assert [(gap.control_code, gap.priority) for gap in gap_list.gaps] == [("PR.AA-03", "Medium")]
    assert gap_list.rules_version == "0.3"
