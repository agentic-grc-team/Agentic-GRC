"""AGRC-281: recommendations linked to the risks they mitigate, cross-cutting ones marked, grouped
by risk level (Aligo's UAT change request, 11 December 2026)."""

from app.services import remediation, risk_classification
from app.services.gaps import build_gap_list
from app.services.risk_plan import LEVEL_ORDER, build_remediation_by_risk
from tests.test_gaps import NOW, consultant_version, report_input
from tests.test_reports import extract_pdf_text


def gap_list_of(kb_version="csf-0.3", **statuses):
    data = report_input(**{code: [consultant_version(status)] for code, status in statuses.items()})
    data.assessment = data.assessment.model_copy(update={"kb_version": kb_version})
    return data, build_gap_list(data, NOW)


def items(plan):
    return {item.control_code: (group.level, item) for group in plan.levels for item in group.recommendations}


def test_each_recommendation_names_the_risks_of_its_gap_and_sits_under_the_worst_one():
    _, gap_list = gap_list_of(
        **{
            "PR.AA-03": "not_implemented",  # Unauthorized access (Extreme), System compromise
            "RS.MA-02": "partially_implemented",  # System compromise only
            "GV.PO-02": "not_implemented",  # Lack of individual accountability: not rated by Aligo
            "RC.RP-02": "not_implemented",  # no risk in Aligo's list fits an outage
        }
    )

    plan = build_remediation_by_risk(gap_list, "csf-0.3")
    found = items(plan)

    rule = risk_classification.classify_gap("PR.AA-03", "not_implemented")
    level, mfa = found["PR.AA-03"]
    assert level == rule.worst_severity == "Extreme"
    assert [(risk.name, risk.severity) for risk in mfa.mitigates] == list(rule.risks)
    assert mfa.task == remediation.REMEDIATION_TEMPLATES["PR.AA-03"].task
    assert found["RS.MA-02"][0] == risk_classification.classify_gap("RS.MA-02", "partially_implemented").worst_severity
    assert found["GV.PO-02"][0] == "pending"
    assert found["RC.RP-02"][0] == "none"
    assert found["RC.RP-02"][1].mitigates == []

    # Levels come in a fixed order, only the ones with recommendations, each listed once.
    levels = [group.level for group in plan.levels]
    assert levels == sorted(levels, key=LEVEL_ORDER.index)
    assert sum(len(group.recommendations) for group in plan.levels) == len(gap_list.gaps)
    assert [group.label for group in plan.levels][-2:] == ["Risk severity pending Aligo", "No risk named"]


def test_each_recommendation_names_the_specific_risk_of_its_gap():
    # Review of #169: PR.AA-01 and PR.AA-05 share the category "Unauthorized access", but each
    # recommendation mitigates a different, specific risk.
    _, gap_list = gap_list_of(**{"PR.AA-01": "not_implemented", "PR.AA-05": "not_implemented"})

    found = items(build_remediation_by_risk(gap_list, "csf-0.3"))

    offboarding, review = found["PR.AA-01"][1], found["PR.AA-05"][1]
    assert offboarding.specific_risk == remediation.REMEDIATION_TEMPLATES["PR.AA-01"].issue
    assert review.specific_risk == remediation.REMEDIATION_TEMPLATES["PR.AA-05"].issue
    assert offboarding.specific_risk != review.specific_risk
    shared = {risk.name for risk in offboarding.mitigates} & {risk.name for risk in review.mitigates}
    assert "Unauthorized access" in shared


def test_a_gap_with_risks_of_different_severity_goes_under_the_most_severe():
    # DE.CM-03: Unauthorized access (Extreme) and Privilege escalation (High).
    rule = risk_classification.classify_gap("DE.CM-03", "not_implemented")
    assert {severity for _, severity in rule.risks} == {"Extreme", "High"}
    _, gap_list = gap_list_of(**{"DE.CM-03": "not_implemented"})

    assert items(build_remediation_by_risk(gap_list, "csf-0.3"))["DE.CM-03"][0] == "Extreme"


def test_inside_a_level_the_gap_list_order_is_kept():
    _, gap_list = gap_list_of(**{"RS.MA-02": "partially_implemented", "RS.MA-03": "not_implemented", "DE.CM-01": "not_implemented"})

    plan = build_remediation_by_risk(gap_list, "csf-0.3")

    order = [gap.control_code for gap in gap_list.gaps]
    for group in plan.levels:
        codes = [item.control_code for item in group.recommendations]
        assert codes == [code for code in order if code in codes]


def test_a_recommendation_whose_question_also_maps_to_another_gap_is_cross_cutting():
    # csf-0.3: IAM-03 (offboarding) maps to PR.AA-01 and PR.AA-05; IAM-02 (access review) only to PR.AA-05.
    _, gap_list = gap_list_of(**{"PR.AA-01": "not_implemented", "PR.AA-05": "partially_implemented"})

    plan = build_remediation_by_risk(gap_list, "csf-0.3")
    found = items(plan)

    assert found["PR.AA-01"][1].also_relevant_to == ["PR.AA-05"]
    assert found["PR.AA-05"][1].also_relevant_to == []
    assert plan.cross_cutting == 1


def test_a_mapped_subcategory_that_is_not_a_gap_is_not_named():
    _, gap_list = gap_list_of(**{"PR.AA-01": "not_implemented", "PR.AA-05": "implemented"})

    plan = build_remediation_by_risk(gap_list, "csf-0.3")

    assert items(plan)["PR.AA-01"][1].also_relevant_to == []
    assert plan.cross_cutting == 0


def test_without_the_knowledge_base_nothing_is_marked_cross_cutting():
    _, gap_list = gap_list_of(**{"PR.AA-01": "not_implemented", "PR.AA-05": "partially_implemented"})

    for kb_version in (None, "no-such-kb"):
        plan = build_remediation_by_risk(gap_list, kb_version)
        assert plan.cross_cutting == 0
        assert len(items(plan)) == 2


def test_a_gap_without_a_recommendation_is_listed_apart():
    _, gap_list = gap_list_of(**{"PR.AA-03": "not_implemented", "GV.OC-01": "not_implemented"})

    plan = build_remediation_by_risk(gap_list, "csf-0.3")

    assert plan.without_recommendation == ["GV.OC-01"]
    assert "GV.OC-01" not in items(plan)


def test_an_empty_gap_list_has_no_levels():
    _, gap_list = gap_list_of(**{"PR.AA-03": "implemented"})

    plan = build_remediation_by_risk(gap_list, "csf-0.3")

    assert plan.levels == [] and plan.without_recommendation == [] and plan.cross_cutting == 0


def test_the_pdf_groups_the_recommendations_by_risk_level():
    from app.services.reports.builder import build_report_view
    from app.services.reports.pdf import render_report_pdf

    data, gap_list = gap_list_of(**{"PR.AA-01": "not_implemented", "PR.AA-05": "partially_implemented"})
    view = build_report_view(data, NOW)

    text = extract_pdf_text(render_report_pdf(view, gap_list=gap_list))

    assert "Recommendations by risk level" in text
    assert "Cross-cutting: also relevant to PR.AA-05" in text
    # The specific risk comes first in the "Mitigates" column, then the category that sets the level.
    plan_text = text[text.index("Recommendations by risk level"):]
    assert " ".join(remediation.REMEDIATION_TEMPLATES["PR.AA-01"].issue.split()[:3]) in plan_text
    assert "Extreme risk" in text


def test_the_report_preview_carries_the_plan(monkeypatch):
    from fastapi.testclient import TestClient

    from app.api.v1.endpoints import reports as endpoints
    from app.main import app
    from app.security.auth import get_current_user

    data, _ = gap_list_of(**{"PR.AA-01": "not_implemented", "PR.AA-05": "partially_implemented"})
    monkeypatch.setattr(endpoints, "load_report_input", lambda *args: data)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: object())

    response = TestClient(app).get(
        f"/api/v1/organizations/{data.organization.id}/assessments/{data.assessment.id}/report"
    )

    assert response.status_code == 200, response.text
    plan = response.json()["remediation_by_risk"]
    assert plan["cross_cutting"] == 1
    assert plan["levels"][0]["recommendations"][0]["control_code"] == "PR.AA-01"
    assert "remediation_by_risk" not in response.json()["gap_list"]
