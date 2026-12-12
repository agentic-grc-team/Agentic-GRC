"""AGRC-276: a consultant changes a gap's priority with a written reason, or confirms it.

Aligo, Q3 (7 December 2026): the change is kept in the trace, and severity cannot be edited.
"""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1.dependencies import get_db_session
from app.db.models import DecisionTraceRecord, OrganizationMembership
from app.main import app
from app.schemas.gaps import PRIORITY_VALUES
from app.schemas.report import GapPriorityReview
from app.security.auth import get_current_user
from app.services.gaps import applicable_priority_review, build_gap_list
from app.services.reports.source import DbReportSource, get_report_source
from app.services.risk_classification import PRIORITY_ORDER, classify_gap
from tests.test_gaps import NOW, consultant_version, report_input
from tests.test_report_db_source import db as db
from tests.test_report_db_source import (
    make_assessment,
    make_control,
    make_organization,
    make_result,
    make_user,
)
from tests.test_reports import extract_pdf_text


@pytest.fixture
def priority_context(db):
    org = make_organization(db)
    consultant = make_user(db)
    representative = make_user(db)
    outsider = make_user(db)
    assessment = make_assessment(db, org)
    assessment.completed_at = datetime.now(timezone.utc)
    assessment.status = "completed"
    db.commit()
    control = make_control(db, org, assessment)  # PR.AA-03: rule priority High
    make_result(
        db,
        org,
        control,
        author_actor="aligo_consultant",
        author_user_id=consultant.id,
        control_status="not_implemented",
        explanation="Administrators sign in without a second factor.",
    )
    db.add_all(
        [
            OrganizationMembership(organization_id=org.id, user_id=consultant.id, role="consultant"),
            OrganizationMembership(
                organization_id=org.id, user_id=representative.id, role="representative"
            ),
        ]
    )
    db.commit()
    actor = [consultant]
    saved = dict(app.dependency_overrides)
    app.dependency_overrides.update(
        {
            get_db_session: lambda: db,
            get_current_user: lambda: actor[0],
            get_report_source: lambda: DbReportSource(),
        }
    )
    base = f"/api/v1/organizations/{org.id}/assessments/{assessment.id}"
    try:
        yield {
            "client": TestClient(app),
            "base": base,
            "org": org,
            "assessment": assessment,
            "control": control,
            "consultant": consultant,
            "representative": representative,
            "outsider": outsider,
            "actor": actor,
        }
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved)


def _review(context, priority, reason=None, code="PR.AA-03", **extra):
    body = {"priority": priority, **extra}
    if reason is not None:
        body["reason"] = reason
    return context["client"].put(f"{context['base']}/gaps/{code}/priority", json=body)


def _priority_traces(db, context):
    return db.scalars(
        select(DecisionTraceRecord).where(
            DecisionTraceRecord.assessment_id == context["assessment"].id,
            DecisionTraceRecord.decision_type == "finding_generated",
            DecisionTraceRecord.actor_type == "aligo_consultant",
        )
    ).all()


def test_the_request_priorities_are_the_rule_priorities():
    assert PRIORITY_VALUES == PRIORITY_ORDER


def test_a_consultant_changes_the_priority_with_a_reason_kept_in_the_trace(db, priority_context):
    context = priority_context
    response = _review(context, "Medium", "  Only the test tenant's two admin accounts are affected.  ")

    assert response.status_code == 200, response.text
    gap = response.json()
    assert gap["priority"] == "Medium"
    # Severity is fixed: the risks are the rule's.
    rule = classify_gap("PR.AA-03", "not_implemented")
    assert gap["risks"] == [{"name": name, "severity": severity} for name, severity in rule.risks]
    review = gap["priority_review"]
    assert review["action"] == "changed"
    assert review["rule_priority"] == "High"
    assert review["priority"] == "Medium"
    assert review["reason"] == "Only the test tenant's two admin accounts are affected."
    assert review["reviewed_by"] == "Aligo consultant"
    assert review["result_version"] == 1

    [trace] = _priority_traces(db, context)
    assert trace.control_ids == ["PR.AA-03"]
    assert trace.actor_user_id == context["consultant"].id
    assert trace.output["kind"] == "priority_review"
    assert trace.output["action"] == "changed"
    assert trace.output["rule_priority"] == "High"
    assert trace.output["previous_priority"] == "High"
    assert trace.output["priority"] == "Medium"
    assert trace.rationale == "Only the test tenant's two admin accounts are affected."

    # The gap list, the JSON export and the PDF use the consultant's priority.
    listed = context["client"].get(context["base"] + "/gaps").json()["gaps"][0]
    assert listed["priority"] == "Medium"
    exported = context["client"].get(context["base"] + "/report.json").json()
    assert exported["gap_list"]["gaps"][0]["priority_review"]["action"] == "changed"
    pdf_text = extract_pdf_text(context["client"].get(context["base"] + "/report.pdf").content)
    assert "Changed by a consultant from High to Medium" in pdf_text
    # The rationale and the recommendation's justification carry the consultant's reason, so the
    # new priority is never paired with the rule's own reason alone (review of #168).
    assert listed["reason"].startswith(
        "Changed by a consultant from High to Medium: Only the test tenant's two admin accounts are affected."
    )
    assert "Rule: " in listed["reason"]
    assert "Priority Medium: Changed by a consultant from High to Medium" in listed["remediation"]["justification"]
    assert "the other priorities are still provisional" in pdf_text


def test_a_confirmation_keeps_the_rule_reason(db, priority_context):
    rule_reason = _review(priority_context, "High").json()["reason"]

    assert not rule_reason.startswith("Changed by a consultant")


def test_the_demo_report_priorities_cannot_be_changed():
    from types import SimpleNamespace
    from unittest.mock import Mock
    from uuid import uuid4

    from fastapi import HTTPException

    from app.schemas.gaps import GapPriorityReviewRequest
    from app.services.gap_priority import review_gap_priority

    data = report_input(**{"PR.AA-03": [consultant_version("not_implemented")]})
    data.is_demo_data = True
    source = SimpleNamespace(load=lambda *args: data)
    admin = SimpleNamespace(id=uuid4(), is_platform_admin=True)
    db = Mock()

    with pytest.raises(HTTPException) as raised:
        review_gap_priority(
            db, source, data.organization.id, data.assessment.id, "PR.AA-03",
            GapPriorityReviewRequest(priority="Low", reason="Demo."), admin,
        )

    assert raised.value.status_code == 409
    db.commit.assert_not_called()


def test_only_consultant_priority_review_traces_count(db, priority_context):
    from app.schemas.decision_trace import DecisionTrace
    from app.services.decision_traces import record_trace

    context = priority_context
    common = {
        "organization_id": context["org"].id,
        "assessment_id": context["assessment"].id,
        "decision_type": "finding_generated",
        "control_ids": ["PR.AA-03"],
        "kb_version": context["assessment"].kb_version,
        "rationale": "Not a priority review.",
    }
    review_output = {
        "kind": "priority_review", "action": "changed", "rule_priority": "High",
        "priority": "Low", "reason": "Fake.", "result_version": 1,
    }
    # An agent trace shaped like a review, and a consultant trace of another kind.
    record_trace(db, DecisionTrace(
        **common, actor_type="agent", prompt_id="rule:risk-classification", prompt_version="0.3",
        sources=[{"type": "interview_turn", "ref": "interview_turn:1"}], output=review_output,
    ))
    record_trace(db, DecisionTrace(
        **common, actor_type="aligo_consultant", actor_user_id=context["consultant"].id,
        output={**review_output, "kind": "other"},
    ))
    db.commit()

    gap = context["client"].get(context["base"] + "/gaps").json()["gaps"][0]

    assert gap["priority"] == "High"
    assert "priority_review" not in gap


def test_changing_a_priority_needs_a_reason(db, priority_context):
    for reason in (None, "   "):
        response = _review(priority_context, "Low", reason)
        assert response.status_code == 422
        assert response.json()["detail"] == "A written reason is required to change a priority."
    assert _priority_traces(db, priority_context) == []


def test_the_rule_priority_is_confirmed_without_a_reason(db, priority_context):
    response = _review(priority_context, "High")

    assert response.status_code == 200, response.text
    review = response.json()["priority_review"]
    assert review["action"] == "confirmed"
    assert review["priority"] == review["rule_priority"] == "High"
    assert review["reason"] is None
    pdf_text = extract_pdf_text(
        priority_context["client"].get(priority_context["base"] + "/report.pdf").content
    )
    assert "Priority confirmed by a consultant for this assessment." in pdf_text


def test_a_later_review_replaces_the_earlier_one_and_both_stay_in_the_trace(db, priority_context):
    assert _review(priority_context, "Medium", "First look.").status_code == 200
    response = _review(priority_context, "High")

    assert response.json()["priority"] == "High"
    assert response.json()["priority_review"]["action"] == "confirmed"
    traces = _priority_traces(db, priority_context)
    assert [trace.output["action"] for trace in traces] == ["changed", "confirmed"]
    assert traces[1].output["previous_priority"] == "Medium"


@pytest.mark.parametrize(
    "extra",
    [
        {"severity": "Low"},
        {"risks": [{"name": "Unauthorized access", "severity": "Low"}]},
    ],
)
def test_severity_cannot_be_changed(db, priority_context, extra):
    response = _review(priority_context, "Medium", "Trying to edit severity.", **extra)

    assert response.status_code == 422
    assert _priority_traces(db, priority_context) == []


def test_an_unknown_priority_is_rejected(db, priority_context):
    assert _review(priority_context, "Urgent", "Not a priority.").status_code == 422


def test_only_consultants_and_administrators_of_the_organization_can_review(db, priority_context):
    context = priority_context
    context["actor"][0] = context["representative"]
    assert _review(context, "Low", "Representative.").status_code == 403
    context["actor"][0] = context["outsider"]
    assert _review(context, "Low", "Other organization.").status_code == 404
    assert _priority_traces(db, context) == []


def test_another_organizations_assessment_is_not_found(db, priority_context):
    context = priority_context
    other_org = make_organization(db)
    db.add(
        OrganizationMembership(
            organization_id=other_org.id, user_id=context["consultant"].id, role="consultant"
        )
    )
    db.commit()
    response = context["client"].put(
        f"/api/v1/organizations/{other_org.id}/assessments/{context['assessment'].id}/gaps/PR.AA-03/priority",
        json={"priority": "Low", "reason": "Wrong organization."},
    )

    assert response.status_code == 404
    assert _priority_traces(db, context) == []


def test_a_control_without_a_gap_is_not_found(db, priority_context):
    response = _review(priority_context, "Low", "No such gap.", code="DE.CM-01")

    assert response.status_code == 404


def test_a_review_stops_applying_when_the_result_changes(db, priority_context):
    context = priority_context
    assert _review(context, "Low", "Only a test account.").status_code == 200
    make_result(
        db,
        context["org"],
        context["control"],
        version_no=2,
        author_actor="aligo_consultant",
        author_user_id=context["consultant"].id,
        control_status="partially_implemented",
        explanation="MFA now covers part of the administrators.",
    )

    gap = context["client"].get(context["base"] + "/gaps").json()["gaps"][0]
    # The consultant reviewed version 1; version 2 is back on the rule's priority, provisional.
    assert gap["result_version"] == 2
    assert gap["priority"] == "High"
    assert "priority_review" not in gap


def _review_of(code, priority, rule_priority, *, version=1, action="changed"):
    return GapPriorityReview(
        action=action,
        rule_priority=rule_priority,
        priority=priority,
        reason="Reason." if action == "changed" else None,
        result_version=version,
        reviewed_by="Aligo consultant",
        reviewed_at=NOW,
    )


def test_the_gaps_are_ordered_by_the_consultant_priority():
    data = report_input(
        **{
            "PR.AA-03": [consultant_version("not_implemented")],  # rule: High
            "RS.MA-03": [consultant_version("not_implemented")],
        }
    )
    before = [gap.control_code for gap in build_gap_list(data, NOW).gaps]
    last = before[-1]
    rule_priority = build_gap_list(data, NOW).gaps[-1].priority
    data.priority_reviews = {last: _review_of(last, "Critical", rule_priority)}

    gaps = build_gap_list(data, NOW).gaps

    assert gaps[0].control_code == last
    assert gaps[0].priority == "Critical"
    rule_reason = build_gap_list(report_input(**{last: [consultant_version("not_implemented")]}), NOW).gaps[0].reason
    assert gaps[0].reason == f"Changed by a consultant from {rule_priority} to Critical: Reason. Rule: {rule_reason}"


def test_a_review_of_another_rule_priority_does_not_apply():
    review = _review_of("PR.AA-03", "Low", "Medium")

    assert applicable_priority_review(review, result_version=1, rule_priority="High") is None
    assert applicable_priority_review(review, result_version=2, rule_priority="Medium") is None
    assert applicable_priority_review(review, result_version=1, rule_priority="Medium") is review
    assert applicable_priority_review(None, result_version=1, rule_priority="High") is None


def test_a_gap_without_a_review_keeps_the_signed_json_unchanged():
    data = report_input(**{"PR.AA-03": [consultant_version("not_implemented")]})

    gap = build_gap_list(data, NOW).gaps[0].model_dump(mode="json")

    # Reports signed before AGRC-276 keep their digest: no new key appears without a review.
    assert "priority_review" not in gap
