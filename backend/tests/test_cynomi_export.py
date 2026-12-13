"""Assessment export in the structure of Aligo's Cynomi findings (HU-22, AGRC-205), against PostgreSQL.

Every export is validated against Aligo's draft schema (backend/schemas/cynomi), and against this
module's own rules, because the schema alone accepts an export with no findings.
"""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1.dependencies import get_db_session
from app.db.models import ControlResult, OrganizationMembership
from app.main import app
from app.schemas.decision_trace import DecisionTrace
from app.schemas.expert_review import ReviewDecision
from app.security.auth import get_current_user
from app.services import remediation
from app.services.decision_traces import record_trace
from app.services.evidence_links import document_reference, link_evidence_to_control
from app.services.evidence_verification import verify_linked_evidence, withdraw_evidence_verification
from app.services.expert_reviews import save_review_decision
from app.services.assessment_scope import KB_SCOPES
from app.services.knowledge_bases import load_knowledge_base
from app.services.risk_classification import CONTROL_RULES, RISK_SEVERITIES
from scripts.validate_cynomi_export import validate_payload
from tests.test_agent_results_db import agent_output, save
from tests.test_evidence_db import store
from tests.test_expert_review_db import (  # noqa: F401
    db,
    make_assessment,
    make_control,
    make_organization,
    make_user,
)

DEMO_QUESTIONS = {"PR.AA-01": "IAM-03", "PR.AA-03": "IAM-01", "PR.AA-05": "IAM-02"}


def member(db, organization, role):  # noqa: F811
    user = make_user(db)
    db.add(OrganizationMembership(organization_id=organization.id, user_id=user.id, role=role, status="active"))
    db.commit()
    return user


@pytest.fixture
def api(db, monkeypatch):  # noqa: F811
    monkeypatch.setitem(app.dependency_overrides, get_db_session, lambda: db)
    client = TestClient(app)

    def as_user(user):
        signed_in = SimpleNamespace(id=user.id, email=user.email, is_platform_admin=False)
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: signed_in)

    client.as_user = as_user
    return client


def url(organization_id, assessment_id):
    return f"/api/v1/organizations/{organization_id}/assessments/{assessment_id}/export/cynomi.json"


def agent_result(db, organization, assessment, code, status, **changes):  # noqa: F811
    fields = {
        "question_code": DEMO_QUESTIONS.get(code, "Q"),
        "control_ids": [code],
        "status": status,
        "evidence_pending": status in ("implemented", "partially_implemented"),
    }
    fields.update(changes)
    output = agent_output(**fields)
    (row,) = save(db, organization, assessment, output)
    db.commit()
    return row


def review(db, row, user, outcome="accepted", comment="Checked.", **modified):  # noqa: F811
    decision = ReviewDecision(
        outcome=outcome,
        comment=comment,
        modified_result=modified or None,
    )
    save_review_decision(db, row.id, decision, user)
    db.commit()


def request_evidence(db, organization, assessment, code):  # noqa: F811
    record_trace(
        db,
        DecisionTrace(
            organization_id=organization.id,
            assessment_id=assessment.id,
            decision_type="evidence_requested",
            control_ids=[code],
            sources=[{"type": "interview_turn", "ref": "interview_turn:3"}],
            actor_type="agent",
            prompt_id="rule:yes_detailed_ask_evidence",
            prompt_version="0.1.0",
            kb_version=assessment.kb_version,
            output={"request": "What could we look at?"},
            rationale="Evidence requested.",
        ),
    )
    db.commit()


def own_rule_problems(export):
    """This module's rules, which the schema cannot express."""
    problems = []
    for finding in export["findings"]:
        if not finding["sources"]:
            problems.append(f"{finding['id']} has no source")
        for source in finding["sources"]:
            if source["type"] == "interview_turn" and "excerpt" in source:
                problems.append(f"{finding['id']} quotes an interview answer")
        for risk in finding["risks"]:
            if risk.get("severity", "set") is None:
                problems.append(f"{finding['id']} has a null severity")
    return problems


@pytest.fixture
def demo(db, api):  # noqa: F811
    """A demo assessment with three reviewed results:

    PR.AA-03 implemented (accepted, evidence requested and a file linked before the review),
    PR.AA-05 partially implemented (accepted, no evidence requested),
    PR.AA-01 not implemented, corrected by a consultant.
    """
    organization = make_organization(db)
    consultant = member(db, organization, "consultant")
    assessment = make_assessment(db, organization)
    controls = {
        code: make_control(db, organization, assessment, control_code=code)
        for code in ("PR.AA-01", "PR.AA-03", "PR.AA-05")
    }

    mfa = agent_result(db, organization, assessment, "PR.AA-03", "implemented")
    request_evidence(db, organization, assessment, "PR.AA-03")
    policy = store(db, organization, original_filename="mfa-policy.txt", assessment_id=assessment.id)
    link_evidence_to_control(db, organization.id, policy.id, controls["PR.AA-03"].id, consultant.id)
    review(db, mfa, consultant, comment="Accepted; the policy still has to be verified.")

    reviews = agent_result(db, organization, assessment, "PR.AA-05", "partially_implemented")
    review(db, reviews, consultant)

    offboarding = agent_result(
        db, organization, assessment, "PR.AA-01", "not_implemented",
        confidence=0.7, requires_human_review=True,
    )
    review(
        db,
        offboarding,
        consultant,
        outcome="modified",
        comment="Reworded after the interview.",
        control_status="not_implemented",
        explanation="Leavers keep their accounts; there is no offboarding procedure.",
    )

    api.as_user(consultant)
    return SimpleNamespace(
        organization=organization, assessment=assessment, consultant=consultant, policy=policy, controls=controls
    )


def test_the_export_matches_aligo_schema_and_has_one_finding_per_final_result(api, demo):
    response = api.get(url(demo.organization.id, demo.assessment.id))

    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"].endswith(f'agentic-grc-cynomi-{demo.assessment.id}.json"')
    export = response.json()
    assert validate_payload(export) == []
    assert own_rule_problems(export) == []
    assert export["schema_version"] == "0.1.0"
    assert "x_agentic_grc" not in export
    assert "x_agentic_grc" in export["extensions"]
    assert export["assessment"]["scope_subcategories"] == ["PR.AA-01", "PR.AA-03", "PR.AA-05"]
    findings = {finding["framework_mapping"][0]["subcategory"]: finding for finding in export["findings"]}
    assert sorted(findings) == ["PR.AA-01", "PR.AA-03", "PR.AA-05"]
    assert {code: finding["status"] for code, finding in findings.items()} == {
        "PR.AA-01": "Not started",
        "PR.AA-03": "Fulfilled",
        "PR.AA-05": "Not started",
    }
    assert export["extensions"]["x_agentic_grc"]["not_exported"] == []
    assert export["extensions"]["x_agentic_grc"]["pending"] == []


def test_a_finding_carries_the_template_rule_and_kb_mapping_of_its_control(api, demo):
    export = api.get(url(demo.organization.id, demo.assessment.id)).json()
    mfa = next(f for f in export["findings"] if f["id"].endswith("/PR.AA-03"))
    assert mfa["requires_human_review"] is False
    assert export["extensions"]["x_agentic_grc"]["evidence_pending_by_finding"][mfa["id"]] is True
    template = remediation.REMEDIATION_TEMPLATES["PR.AA-03"]
    question = next(q for q in load_knowledge_base("demo-0.2").questions if q.code == "IAM-01")

    assert mfa["id"] == f"{demo.assessment.id}/PR.AA-03"
    assert mfa["module"] == question.module
    assert (mfa["statement"], mfa["issue"], mfa["requirement"]) == (
        template.statement,
        template.issue,
        template.requirement,
    )
    assert mfa["remediation"] == {
        "task": template.task,
        "description": template.task_description,
        "how_to": list(template.how_to),
        "dependency": template.dependency,
    }
    assert mfa["priority"] == "High"
    assert mfa["risks"] == [
        {"name": "Unauthorized access", "severity": "Extreme"},
        {"name": "System compromise", "severity": "Extreme"},
    ]
    (mapping,) = question.mappings
    assert mfa["framework_mapping"] == [
        {"subcategory": "PR.AA-03", "justification": mapping.justification, "confidence": mapping.confidence}
    ]
    # Nothing without a source is invented.
    assert "estimated_effort_hours" not in mfa["remediation"]
    assert "improvement_score_pct" not in mfa
    assert "findings[].improvement_score_pct" in export["extensions"]["x_agentic_grc"]["omitted_fields"]


def test_a_partial_gap_starts_from_what_exists_and_nothing_is_said_about_unrequested_evidence(api, demo):
    export = api.get(url(demo.organization.id, demo.assessment.id)).json()
    partial = next(f for f in export["findings"] if f["id"].endswith("/PR.AA-05"))
    template = remediation.REMEDIATION_TEMPLATES["PR.AA-05"]

    assert partial["status"] == "Not started"
    assert partial["remediation"]["how_to"] == list(template.partial_how_to)
    assert partial["remediation"]["description"].startswith("Part of this is already in place.")
    assert [(e["requirement"], e["state"]) for e in partial["evidence"]] == [
        (requirement, "not_requested") for requirement in template.evidence_to_close
    ]
    assert partial["requires_human_review"] is False  # the original agent flag, not evidence pending
    assert export["extensions"]["x_agentic_grc"]["evidence_pending_by_finding"][partial["id"]] is True


def test_sources_cite_interview_answers_by_reference_and_files_linked_before_the_review(api, demo):
    export = api.get(url(demo.organization.id, demo.assessment.id)).json()
    mfa = next(f for f in export["findings"] if f["id"].endswith("/PR.AA-03"))

    # The agent's trace quotes the answer, but the export cites it by reference only (ADR 0003).
    assert {"type": "interview_turn", "ref": "interview_turn:2"} in mfa["sources"]
    assert {"type": "document_span", "ref": document_reference(demo.policy.id)} in mfa["sources"]
    # The file is never given a verdict: no evidence[] state, and it is listed as unverified.
    assert mfa["evidence"] == []
    (unverified,) = export["extensions"]["x_agentic_grc"]["unverified_evidence"]
    assert (unverified["control_code"], unverified["file_id"], unverified["verification"]) == (
        "PR.AA-03",
        str(demo.policy.id),
        "not_verified",
    )
    assert mfa["review"] == {
        "reviewed_by_role": "aligo_consultant",
        "outcome": "accepted",
        "note": "Accepted; the policy still has to be verified.",
    }
    assert mfa["confidence"] == pytest.approx(0.9)



def test_a_file_a_consultant_verified_is_sufficient_evidence_and_withdrawing_undoes_it(db, api, demo):  # noqa: F811
    # AGRC-269: verifying a linked file in expert review is the only way a file gets a verdict.
    result = db.scalar(
        select(ControlResult).where(ControlResult.assessment_control_id == demo.controls["PR.AA-03"].id)
    )
    demo.assessment.status = "in_progress"  # a completed assessment's evidence can no longer be verified
    db.commit()
    verify_linked_evidence(db, result.id, demo.policy.id, "Policy read, MFA required.", demo.consultant)

    export = api.get(url(demo.organization.id, demo.assessment.id)).json()
    assert validate_payload(export) == []
    mfa = next(f for f in export["findings"] if f["id"].endswith("/PR.AA-03"))
    (evidence,) = mfa["evidence"]
    assert evidence["state"] == "provided_sufficient"
    assert evidence["validated_by"] == "aligo_consultant"
    assert evidence["artifact_ref"] == document_reference(demo.policy.id)
    assert evidence["validation_note"].startswith("mfa-policy.txt was verified by an Aligo consultant")
    assert export["extensions"]["x_agentic_grc"]["unverified_evidence"] == []

    withdraw_evidence_verification(db, result.id, demo.policy.id, demo.consultant)
    export = api.get(url(demo.organization.id, demo.assessment.id)).json()
    mfa = next(f for f in export["findings"] if f["id"].endswith("/PR.AA-03"))
    assert mfa["evidence"] == []
    assert [item["file_id"] for item in export["extensions"]["x_agentic_grc"]["unverified_evidence"]] == [str(demo.policy.id)]


def test_a_verified_file_of_a_not_implemented_control_is_not_called_sufficient(db, api):  # noqa: F811
    organization = make_organization(db)
    consultant = member(db, organization, "consultant")
    assessment = make_assessment(db, organization)
    control = make_control(db, organization, assessment, control_code="PR.AA-03")
    row = agent_result(db, organization, assessment, "PR.AA-03", "not_implemented")
    review(db, row, consultant)
    document = store(db, organization, original_filename="old-policy.txt", assessment_id=assessment.id)
    link_evidence_to_control(db, organization.id, document.id, control.id, consultant.id)
    assessment.status = "in_progress"  # a completed assessment's evidence can no longer be verified
    db.commit()
    verify_linked_evidence(db, row.id, document.id, None, consultant)
    api.as_user(consultant)

    export = api.get(url(organization.id, assessment.id)).json()

    assert validate_payload(export) == []
    (finding,) = export["findings"]
    assert all(item["state"] != "provided_sufficient" for item in finding["evidence"])
    (listed,) = export["extensions"]["x_agentic_grc"]["unverified_evidence"]
    assert (listed["file_id"], listed["verification"]) == (str(document.id), "verified")

def test_a_consultant_version_is_modified_with_confidence_one_and_a_stated_absence(api, demo):
    export = api.get(url(demo.organization.id, demo.assessment.id)).json()
    corrected = next(f for f in export["findings"] if f["id"].endswith("/PR.AA-01"))

    assert corrected["review"] == {
        "reviewed_by_role": "aligo_consultant",
        "outcome": "modified",
        "note": "Reworded after the interview.",
    }
    assert corrected["confidence"] == 1.0
    # Its sources are those of the agent decision the consultant reviewed.
    assert corrected["sources"] == [{"type": "interview_turn", "ref": "interview_turn:2"}]
    assert {e["state"] for e in corrected["evidence"]} == {"documented_absence"}
    assert [e["requirement"] for e in corrected["evidence"]] == list(
        remediation.REMEDIATION_TEMPLATES["PR.AA-01"].evidence_to_close
    )
    assert all(e["artifact_ref"] == "interview_turn:2" for e in corrected["evidence"])
    assert corrected["requires_human_review"] is True  # the agent's flag survives a consultant version
    assert export["extensions"]["x_agentic_grc"]["evidence_pending_by_finding"][corrected["id"]] is False


def test_the_original_control_status_of_every_finding_is_kept(api, demo):
    export = api.get(url(demo.organization.id, demo.assessment.id)).json()

    # Partially and not implemented are both "Not started" in Cynomi; the extension tells them apart.
    assert export["extensions"]["x_agentic_grc"]["control_status_by_finding"] == {
        f"{demo.assessment.id}/PR.AA-01": "not_implemented",
        f"{demo.assessment.id}/PR.AA-03": "implemented",
        f"{demo.assessment.id}/PR.AA-05": "partially_implemented",
    }


def test_a_consultant_judgment_of_not_implemented_is_not_recorded_as_a_stated_absence(db, api):  # noqa: F811
    # The participant said MFA is in place; the consultant set not implemented, for example after a
    # failed tenant check. Nobody stated an absence, so no evidence state is invented.
    organization = make_organization(db)
    consultant = member(db, organization, "consultant")
    assessment = make_assessment(db, organization)
    make_control(db, organization, assessment, control_code="PR.AA-03")
    mfa = agent_result(db, organization, assessment, "PR.AA-03", "implemented")
    review(
        db,
        mfa,
        consultant,
        outcome="modified",
        comment="The tenant check shows MFA is not enforced.",
        control_status="not_implemented",
        explanation="MFA is not enforced for administrators.",
    )
    api.as_user(consultant)

    export = api.get(url(organization.id, assessment.id)).json()

    assert validate_payload(export) == []
    (finding,) = export["findings"]
    assert finding["status"] == "Not started"
    assert finding["evidence"] == []


def test_an_accepted_agent_absence_cites_the_answer_that_stated_it(api, demo, db):  # noqa: F811
    organization, assessment = demo.organization, demo.assessment
    export = api.get(url(organization.id, assessment.id)).json()
    corrected = next(f for f in export["findings"] if f["id"].endswith("/PR.AA-01"))

    # PR.AA-01: the agent read "not implemented" from the answer and the consultant kept it.
    assert {e["validation_note"] for e in corrected["evidence"]} == {
        "The organization stated in the interview that the practice is not in place, and a "
        "consultant kept not implemented in a corrected result."
    }


def test_a_reviewed_not_applicable_result_is_a_finding_with_its_linked_files(db, api):  # noqa: F811
    organization = make_organization(db)
    consultant = member(db, organization, "consultant")
    assessment = make_assessment(db, organization)
    control = make_control(db, organization, assessment, control_code="PR.AA-05")
    note = store(db, organization, original_filename="scope-note.txt", assessment_id=assessment.id)
    link_evidence_to_control(db, organization.id, note.id, control.id, consultant.id)
    excluded = agent_result(
        db,
        organization,
        assessment,
        "PR.AA-05",
        "not_applicable",
        evidence_pending=False,
        summary="The organization has no systems with shared access rights.",
    )
    review(db, excluded, consultant)
    later = store(db, organization, original_filename="added-later.txt", assessment_id=assessment.id)
    late_link, _ = link_evidence_to_control(db, organization.id, later.id, control.id, consultant.id)
    # The test runs in one transaction, so now() is the same for the review and the link: date the
    # second link after the review, as it would be in practice.
    late_link.created_at = late_link.created_at + timedelta(hours=1)
    db.commit()
    api.as_user(consultant)

    export = api.get(url(organization.id, assessment.id)).json()

    assert validate_payload(export) == []
    assert own_rule_problems(export) == []
    (finding,) = export["findings"]
    assert finding["status"] == "Not applicable"
    assert export["extensions"]["x_agentic_grc"]["control_status_by_finding"] == {finding["id"]: "not_applicable"}
    assert finding["review"]["outcome"] == "accepted"
    # The file linked before the review is a source; both are listed as unverified, marked by time.
    assert {"type": "document_span", "ref": document_reference(note.id)} in finding["sources"]
    assert {"type": "document_span", "ref": document_reference(later.id)} not in finding["sources"]
    assert {
        (item["file_id"], item["added_after_review"]) for item in export["extensions"]["x_agentic_grc"]["unverified_evidence"]
    } == {(str(note.id), False), (str(later.id), True)}


CSF_0_3_QUESTIONS = {
    code: template.question_code
    for code, template in remediation.REMEDIATION_TEMPLATES.items()
}


@pytest.mark.parametrize("code", sorted(KB_SCOPES["csf-0.3"]))
@pytest.mark.parametrize("status", ["not_implemented", "partially_implemented", "implemented"])
def test_every_csf_0_3_subcategory_gives_a_schema_valid_finding(db, api, code, status):  # noqa: F811
    organization = make_organization(db)
    consultant = member(db, organization, "consultant")
    assessment = make_assessment(db, organization, kb_version="csf-0.3")
    make_control(db, organization, assessment, control_code=code)
    row = agent_result(db, organization, assessment, code, status, question_code=CSF_0_3_QUESTIONS[code])
    review(db, row, consultant)
    api.as_user(consultant)

    export = api.get(url(organization.id, assessment.id)).json()

    assert validate_payload(export) == []
    assert own_rule_problems(export) == []
    assert export["extensions"]["x_agentic_grc"]["not_exported"] == []
    (finding,) = export["findings"]
    template = remediation.REMEDIATION_TEMPLATES[code]
    question = next(q for q in load_knowledge_base("csf-0.3").questions if q.code == template.question_code)
    mapping = next(m for m in question.mappings if m.node_code == code)
    rule = CONTROL_RULES[code]
    assert finding["module"] == question.module
    assert finding["statement"] == template.statement
    assert finding["priority"] == rule.priority
    assert [risk["name"] for risk in finding["risks"]] == [
        name for name in rule.risks if name in RISK_SEVERITIES
    ] + [name for name in rule.risks if name not in RISK_SEVERITIES] or not rule.risks
    assert finding["framework_mapping"] == [
        {"subcategory": code, "justification": mapping.justification, "confidence": mapping.confidence}
    ]
    expected_steps = template.partial_how_to if status == "partially_implemented" else template.how_to
    assert finding["remediation"]["how_to"] == list(expected_steps)



def mfa_export(db, api, admin_mfa, staff_mfa, status="partially_implemented", outcome="accepted", password="implemented"):  # noqa: F811
    """A csf-0.3 assessment whose PR.AA-03 result combines the administrators' and the staff MFA answers."""
    organization = make_organization(db)
    consultant = member(db, organization, "consultant")
    assessment = make_assessment(db, organization, kb_version="csf-0.3")
    make_control(db, organization, assessment, control_code="PR.AA-03")
    row = agent_result(
        db,
        organization,
        assessment,
        "PR.AA-03",
        status,
        question_code="RAC-01",
        combined_from=[
            {"question_code": "IAM-01", "status": admin_mfa, "reason": "Administrators."},
            {"question_code": "PWD-01", "status": password, "reason": "Passwords."},
            {"question_code": "RAC-01", "status": staff_mfa, "reason": "Staff."},
        ],
    )
    if outcome == "accepted":
        review(db, row, consultant)
    else:
        review(db, row, consultant, outcome="modified", comment="Checked.", control_status=status,
               explanation="Staff sign in remotely with a password only.")
    api.as_user(consultant)
    export = api.get(url(organization.id, assessment.id)).json()
    assert validate_payload(export) == []
    (finding,) = export["findings"]
    return export, finding


def test_an_mfa_gap_only_regular_users_have_is_medium_with_the_staff_recommendation(db, api):  # noqa: F811
    # AGRC-278: the same Aligo condition as the gap list, so the export and the report agree.
    export, finding = mfa_export(db, api, admin_mfa="implemented", staff_mfa="not_implemented")

    staff = remediation.CONDITION_TEMPLATES[("PR.AA-03", "non_privileged_mfa")]
    assert finding["priority"] == "Medium"
    assert finding["statement"] == staff.statement
    assert finding["remediation"]["task"] == staff.task
    assert finding["remediation"]["how_to"] == list(staff.partial_how_to)
    # The risks and their severities do not change.
    assert [risk["name"] for risk in finding["risks"]] == list(CONTROL_RULES["PR.AA-03"].risks)
    (condition,) = export["extensions"]["x_agentic_grc"]["aligo_conditions"]
    assert condition["control_code"] == "PR.AA-03"
    assert condition["condition"] == "non_privileged_mfa"
    assert condition["priority"] == "Medium"
    assert "Aligo, 7 December 2026" in condition["reason"]


@pytest.mark.parametrize(
    "admin_mfa, staff_mfa, status, outcome",
    [
        ("not_implemented", "not_implemented", "not_implemented", "accepted"),  # administrators too
        ("implemented", "not_implemented", "partially_implemented", "modified"),  # a consultant's version
        ("implemented", "implemented", "implemented", "accepted"),  # no gap
    ],
)
def test_otherwise_the_mfa_finding_keeps_the_rule(db, api, admin_mfa, staff_mfa, status, outcome):  # noqa: F811
    export, finding = mfa_export(db, api, admin_mfa, staff_mfa, status=status, outcome=outcome)

    assert finding["priority"] == CONTROL_RULES["PR.AA-03"].priority == "High"
    assert finding["statement"] == remediation.REMEDIATION_TEMPLATES["PR.AA-03"].statement
    assert export["extensions"]["x_agentic_grc"]["aligo_conditions"] == []

def test_unreviewed_and_not_assessed_controls_are_not_findings_but_are_listed(db, api):  # noqa: F811
    organization = make_organization(db)
    consultant = member(db, organization, "consultant")
    assessment = make_assessment(db, organization)
    for code in ("PR.AA-01", "PR.AA-03", "PR.AA-05"):
        make_control(db, organization, assessment, control_code=code)
    agent_result(db, organization, assessment, "PR.AA-03", "implemented")  # not reviewed yet
    unknown = agent_result(
        db, organization, assessment, "PR.AA-05", "not_assessed", evidence_pending=False
    )
    review(db, unknown, consultant)
    api.as_user(consultant)

    export = api.get(url(organization.id, assessment.id)).json()

    assert validate_payload(export) == []
    assert export["findings"] == []
    extension = export["extensions"]["x_agentic_grc"]
    assert [item["control_code"] for item in extension["pending"]] == ["PR.AA-01", "PR.AA-03"]
    assert [item["control_code"] for item in extension["not_assessed"]] == ["PR.AA-05"]


def test_a_control_that_cannot_become_a_finding_is_listed_with_the_reason(api, demo, monkeypatch):
    monkeypatch.delitem(remediation.REMEDIATION_TEMPLATES, "PR.AA-05")

    export = api.get(url(demo.organization.id, demo.assessment.id)).json()

    assert validate_payload(export) == []
    assert not any(f["id"].endswith("/PR.AA-05") for f in export["findings"])
    assert export["extensions"]["x_agentic_grc"]["not_exported"] == [
        {"control_code": "PR.AA-05", "reason": "The control has no remediation template."}
    ]


def test_a_risk_without_a_severity_from_aligo_is_exported_without_severity(db, api):  # noqa: F811
    organization = make_organization(db)
    consultant = member(db, organization, "consultant")
    assessment = make_assessment(db, organization, kb_version="csf-0.3")
    make_control(db, organization, assessment, control_code="GV.PO-01")
    policy = agent_result(db, organization, assessment, "GV.PO-01", "not_implemented", question_code="ISM-01")
    review(db, policy, consultant)
    api.as_user(consultant)

    export = api.get(url(organization.id, assessment.id)).json()

    assert validate_payload(export) == []
    assert own_rule_problems(export) == []
    (finding,) = export["findings"]
    assert finding["module"] == "Information Security Management"
    assert finding["risks"] == [{"name": "Lack of individual accountability"}]


@pytest.mark.parametrize("role, expected", [("representative", 403), ("administrator", 200)])
def test_only_administrators_and_consultants_can_export(db, api, demo, role, expected):  # noqa: F811
    api.as_user(member(db, demo.organization, role))

    assert api.get(url(demo.organization.id, demo.assessment.id)).status_code == expected


def test_non_members_get_404_and_no_data(db, api, demo):  # noqa: F811
    outsider_organization = make_organization(db)
    api.as_user(member(db, outsider_organization, "consultant"))

    for organization_id in (demo.organization.id, outsider_organization.id):
        response = api.get(url(organization_id, demo.assessment.id))
        assert response.status_code == 404
        assert "findings" not in response.text


def test_a_draft_assessment_is_not_exported(db, api):  # noqa: F811
    organization = make_organization(db)
    consultant = member(db, organization, "consultant")
    assessment = make_assessment(db, organization, status="draft", started_at=None)
    api.as_user(consultant)

    response = api.get(url(organization.id, assessment.id))

    assert response.status_code == 409
    assert response.json()["detail"] == "A draft assessment cannot be exported."


def test_a_partially_assessed_subcategory_is_listed_with_what_was_left_out(db, api):  # noqa: F811
    # AGRC-277, Aligo's Q1 condition: the finding stays, and the extension block says what it rests on.
    organization = make_organization(db)
    consultant = member(db, organization, "consultant")
    assessment = make_assessment(db, organization, kb_version="csf-0.3")
    make_control(db, organization, assessment, control_code="RS.MA-03")
    row = agent_result(db, organization, assessment, "RS.MA-03", "implemented", question_code="INC-02")
    review(db, row, consultant)
    api.as_user(consultant)

    export = api.get(url(organization.id, assessment.id)).json()

    assert validate_payload(export) == []
    (finding,) = export["findings"]
    (partial,) = export["extensions"]["x_agentic_grc"]["partially_assessed"]
    assert partial["control_code"] == "RS.MA-03"
    assert partial["finding_id"] == finding["id"]
    assert partial["questions"] == ["INC-02"]
    assert partial["left_out"]


def test_a_priority_the_consultant_changed_is_the_finding_priority(api, demo):
    # AGRC-276: as in the gap list, with the reason in the review note and the risks unchanged.
    before = {
        finding["framework_mapping"][0]["subcategory"]: finding
        for finding in api.get(url(demo.organization.id, demo.assessment.id)).json()["findings"]
    }["PR.AA-05"]
    new_priority = "Low" if before["priority"] != "Low" else "Critical"
    response = api.put(
        f"/api/v1/organizations/{demo.organization.id}/assessments/{demo.assessment.id}/gaps/PR.AA-05/priority",
        json={"priority": new_priority, "reason": "Only the test tenant is affected."},
    )
    assert response.status_code == 200, response.text

    export = api.get(url(demo.organization.id, demo.assessment.id)).json()
    assert validate_payload(export) == []
    finding = {f["framework_mapping"][0]["subcategory"]: f for f in export["findings"]}["PR.AA-05"]
    assert finding["priority"] == new_priority
    assert finding["risks"] == before["risks"]
    assert finding["review"]["outcome"] == "modified"
    assert finding["review"]["note"].endswith(
        f"Priority changed by the consultant from {before['priority']} to {new_priority}: "
        "Only the test tenant is affected."
    )


def test_mixed_password_and_staff_mfa_gaps_keep_high_and_target_both(db, api):  # noqa: F811
    export, finding = mfa_export(
        db, api, admin_mfa="implemented", staff_mfa="partially_implemented",
        password="partially_implemented",
    )
    assert finding["priority"] == "High"
    assert finding["remediation"]["task"] == "Enforce password standards and close staff MFA gaps"
    assert export["extensions"]["x_agentic_grc"]["aligo_conditions"] == []
