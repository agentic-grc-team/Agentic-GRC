"""Risk classification and ordering of gaps (HU-17). Pure unit tests, no database."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.decision_trace import TraceSource
from app.services.assessment_scope import CONTROLS_AWAITING_RULES, KB_SCOPES
from app.services.risk_classification import (
    CONTROL_RULES,
    PRIORITY_ORDER,
    RISK_SEVERITIES,
    RISKS_WITHOUT_SEVERITY,
    RULE_ID,
    RULE_VERSION,
    SEVERITY_ORDER,
    ControlRule,
    GapClassification,
    build_classification_trace,
    classify_gap,
    order_gaps,
)


def make_gap(code, status="not_implemented", priority="High", risks=(("Unauthorized access", "Extreme"),)):
    return GapClassification(
        control_code=code,
        control_status=status,
        priority=priority,
        risks=risks,
        reason="Test rule.",
    )


# --- The rules themselves -------------------------------------------------------------------


def test_every_control_in_the_kb_scope_has_a_rule_or_is_awaiting_one():
    in_scope = {code for codes in KB_SCOPES.values() for code in codes}

    assert set(CONTROL_RULES) | CONTROLS_AWAITING_RULES == in_scope
    # A control that gets a rule must leave the awaiting list (AGRC-202).
    assert not set(CONTROL_RULES) & CONTROLS_AWAITING_RULES


def test_risk_severities_are_the_ones_from_aligo_materials():
    assert RISK_SEVERITIES == {
        "Unauthorized access": "Extreme",
        "System compromise": "Extreme",
        "Privilege escalation": "High",
        "Improper assignment of privileged functions": "High",
    }
    assert not set(RISK_SEVERITIES) & set(RISKS_WITHOUT_SEVERITY)


def test_every_rule_uses_aligo_values_and_only_risks_from_aligo_list():
    for code, rule in CONTROL_RULES.items():
        assert rule.priority in PRIORITY_ORDER, code
        assert len(rule.risks) == len(set(rule.risks)), code
        assert set(rule.risks) <= set(RISK_SEVERITIES) | set(RISKS_WITHOUT_SEVERITY), code
        # The guide does not say what "Use of product / service" covers, so no rule uses it.
        assert "Use of product / service" not in rule.risks, code
        assert rule.reason.strip(), code
        if not rule.risks:
            # A rule without a risk says why, so the empty list is never an oversight.
            assert "no risk name in aligo's list" in rule.reason.lower(), code
    assert set(RISK_SEVERITIES.values()) <= set(SEVERITY_ORDER)


def test_the_demo_rules_keep_the_priorities_the_po_confirmed():
    assert {code: CONTROL_RULES[code].priority for code in KB_SCOPES["demo-0.2"]} == {
        "PR.AA-01": "High",
        "PR.AA-03": "High",
        "PR.AA-05": "High",
    }


def test_csf_0_3_rules_are_the_ones_the_po_approved():
    # AGRC-202: provisional until Aligo confirms them (decisions form, Q3).
    added = {
        code: (rule.priority, rule.risks)
        for code, rule in CONTROL_RULES.items()
        if code not in KB_SCOPES["demo-0.2"]
    }

    assert added == {
        "GV.PO-01": ("High", ("Lack of individual accountability",)),
        "GV.PO-02": ("Medium", ("Lack of individual accountability",)),
        "ID.AM-01": ("High", ("System compromise", "Unaddressed vulnerabilities")),
        "ID.AM-02": (
            "High",
            ("Unaddressed vulnerabilities", "Lack of third-party controls oversight"),
        ),
        "ID.AM-05": ("Medium", ("Unaddressed vulnerabilities",)),
        "ID.AM-07": ("Medium", ("Unauthorized access",)),
        "PR.AA-02": ("High", ("Unauthorized access", "Lack of individual accountability")),
        "PR.DS-01": ("Medium", ("Unauthorized access",)),
        "PR.DS-02": ("Medium", ("Unauthorized access",)),
        "PR.DS-11": ("Critical", ("System compromise",)),
        "DE.CM-01": ("Medium", ("System compromise",)),
        "DE.CM-03": ("Medium", ("Unauthorized access", "Privilege escalation")),
        "DE.CM-09": ("Medium", ("System compromise",)),
        "RS.MA-02": ("Medium", ("System compromise",)),
        "RS.MA-03": ("Medium", ("System compromise",)),
        "RS.MA-04": ("Medium", ("System compromise", "Lack of individual accountability")),
        "RS.MA-05": ("Medium", ("System compromise",)),
        "RC.RP-02": ("Medium", ()),
        "RC.RP-05": ("Medium", ("System compromise",)),
    }


# --- classify_gap ---------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["implemented", "not_applicable", "not_assessed"])
def test_a_control_that_is_not_a_gap_gets_no_classification(status):
    assert classify_gap("PR.AA-05", status) is None


def test_a_gap_gets_the_control_priority_and_its_risks_most_severe_first():
    gap = classify_gap("PR.AA-05", "partially_implemented")

    assert gap.priority == "High"
    assert gap.risks == (
        ("Unauthorized access", "Extreme"),
        ("Privilege escalation", "High"),
        ("Improper assignment of privileged functions", "High"),
    )
    assert gap.worst_severity == "Extreme"


def test_risks_are_sorted_by_severity_whatever_order_the_rule_lists_them(monkeypatch):
    monkeypatch.setitem(
        CONTROL_RULES,
        "PR.AA-05",
        ControlRule(priority="High", risks=("Privilege escalation", "Unauthorized access"), reason="Test rule."),
    )

    gap = classify_gap("PR.AA-05", "not_implemented")

    assert gap.risks == (("Unauthorized access", "Extreme"), ("Privilege escalation", "High"))


def test_priority_does_not_depend_on_the_status():
    partial = classify_gap("PR.AA-03", "partially_implemented")
    missing = classify_gap("PR.AA-03", "not_implemented")

    assert partial.priority == missing.priority
    assert partial.risks == missing.risks


def test_a_control_without_a_rule_is_refused_instead_of_given_a_priority():
    # GV.OC-01 is a CSF 2.0 subcategory outside every knowledge-base scope.
    with pytest.raises(ValueError, match="No risk classification rule for control GV.OC-01"):
        classify_gap("GV.OC-01", "not_implemented")


def test_a_risk_without_a_severity_is_kept_after_the_rated_ones_with_no_severity():
    gap = classify_gap("PR.AA-02", "not_implemented")

    assert gap.risks == (
        ("Unauthorized access", "Extreme"),
        ("Lack of individual accountability", None),
    )
    assert gap.worst_severity == "Extreme"


def test_a_gap_with_only_unrated_risks_or_none_has_no_worst_severity():
    assert classify_gap("GV.PO-01", "not_implemented").worst_severity is None
    assert classify_gap("RC.RP-02", "not_implemented").risks == ()
    assert classify_gap("RC.RP-02", "not_implemented").worst_severity is None


def test_a_rule_naming_a_risk_outside_aligo_list_is_refused(monkeypatch):
    monkeypatch.setitem(
        CONTROL_RULES,
        "PR.AA-05",
        ControlRule(priority="High", risks=("Data loss",), reason="Test rule."),
    )

    with pytest.raises(ValueError, match="outside Aligo's list: Data loss"):
        classify_gap("PR.AA-05", "not_implemented")


# --- order_gaps -----------------------------------------------------------------------------


def test_gaps_are_ordered_by_priority_first():
    low = make_gap("PR.AA-01", priority="Low")
    critical = make_gap("PR.AA-03", priority="Critical")
    medium = make_gap("PR.AA-05", priority="Medium")

    assert order_gaps([low, medium, critical]) == [critical, medium, low]


def test_equal_priority_is_ordered_by_the_most_severe_risk():
    high_risk = make_gap("PR.AA-01", risks=(("Privilege escalation", "High"),))
    extreme_risk = make_gap("PR.AA-05", risks=(("Unauthorized access", "Extreme"),))

    assert order_gaps([high_risk, extreme_risk]) == [extreme_risk, high_risk]


def test_at_equal_priority_a_gap_without_a_rated_risk_comes_after_rated_ones():
    unrated = make_gap("GV.PO-01", risks=(("Lack of individual accountability", None),))
    no_risk = make_gap("RC.RP-02", risks=())
    rated = make_gap("PR.AA-05", risks=(("Privilege escalation", "High"),))
    lower_priority = make_gap("PR.DS-01", priority="Medium")

    assert order_gaps([lower_priority, no_risk, unrated, rated]) == [
        rated,
        unrated,
        no_risk,
        lower_priority,
    ]


def test_equal_priority_and_risk_puts_not_implemented_first_then_control_code():
    partial = make_gap("PR.AA-01", status="partially_implemented")
    missing_b = make_gap("PR.AA-05")
    missing_a = make_gap("PR.AA-03")

    assert order_gaps([partial, missing_b, missing_a]) == [missing_a, missing_b, partial]


def test_demo_controls_are_ordered_with_the_current_rules():
    gaps = [
        classify_gap("PR.AA-05", "partially_implemented"),
        classify_gap("PR.AA-03", "not_implemented"),
        classify_gap("PR.AA-01", "not_implemented"),
    ]

    ordered = order_gaps(gaps)

    assert [gap.control_code for gap in ordered] == ["PR.AA-01", "PR.AA-03", "PR.AA-05"]


def test_no_gaps_give_an_empty_list():
    assert order_gaps([]) == []


# --- Decision trace -------------------------------------------------------------------------


def test_classification_trace_is_a_valid_rule_decision():
    gap = classify_gap("PR.AA-03", "not_implemented")
    source = TraceSource(type="interview_turn", ref=f"interview_turn:{uuid4()}")

    trace = build_classification_trace(uuid4(), uuid4(), gap, "demo-0.2", [source])

    assert trace.decision_type == "finding_generated"
    assert trace.prompt_id == RULE_ID
    assert trace.prompt_version == RULE_VERSION
    assert trace.model_name is None
    assert trace.control_ids == ["PR.AA-03"]
    assert trace.sources == [source]
    assert trace.output["priority"] == "High"
    assert trace.output["risks"] == [
        {"name": "Unauthorized access", "severity": "Extreme"},
        {"name": "System compromise", "severity": "Extreme"},
    ]
    assert trace.output["rules_provisional"] is True
    assert trace.rationale.startswith("PR.AA-03 is High:")


def test_the_trace_says_which_risks_have_no_severity_yet():
    source = TraceSource(type="interview_turn", ref=f"interview_turn:{uuid4()}")
    unrated_gap = classify_gap("GV.PO-01", "not_implemented")
    no_risk_gap = classify_gap("RC.RP-02", "not_implemented")

    unrated = build_classification_trace(uuid4(), uuid4(), unrated_gap, "csf-0.3", [source])
    no_risk = build_classification_trace(uuid4(), uuid4(), no_risk_gap, "csf-0.3", [source])

    assert unrated.output["risks"] == [
        {"name": "Lack of individual accountability", "severity": None}
    ]
    assert "Lack of individual accountability (severity pending Aligo)" in unrated.rationale
    assert no_risk.output["risks"] == []
    assert no_risk.rationale.endswith("Risks: none of Aligo's risk names fits this control yet.")


def test_classification_trace_without_a_source_is_rejected():
    gap = classify_gap("PR.AA-03", "not_implemented")

    with pytest.raises(ValidationError, match="must cite at least one source"):
        build_classification_trace(uuid4(), uuid4(), gap, "demo-0.2", [])
