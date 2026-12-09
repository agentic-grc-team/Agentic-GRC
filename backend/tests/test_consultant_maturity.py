"""AGRC-192: a consultant sets current and target maturity when modifying a result in expert review."""

from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.db.models import ControlResult, ControlResultReview, DecisionTraceRecord
from app.schemas.expert_review import ModifiedResult, ReviewDecision
from app.services.expert_reviews import list_pending_reviews, save_review_decision
from app.services.reports.builder import build_report_view
from app.services.reports.source import DbReportSource
from tests.test_answer_proposals import db  # noqa: F401 (PostgreSQL fixture)
from tests.test_expert_review_db import make_assessment_context, make_result, make_trace

GENERATED_AT = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def modify(db, user, result, **modified):
    review = save_review_decision(
        db,
        result.id,
        ReviewDecision(
            outcome="modified",
            comment="Maturity set after the evidence review.",
            modified_result={"control_status": "implemented", "explanation": "MFA is enforced.", **modified},
        ),
        user,
    )
    db.commit()
    db.expire_all()
    return db.get(ControlResult, db.get(ControlResultReview, review.id).resulting_result_id)


@pytest.fixture
def context(db):
    organization, user, assessment, control = make_assessment_context(db)
    trace = make_trace(db, organization, assessment, output={"status": "partially_implemented"})
    result = make_result(db, organization, control, trace_id=trace.id)
    return organization, user, assessment, control, result


# --- Validation -------------------------------------------------------------------------------


@pytest.mark.parametrize("field", ["maturity_current", "maturity_target"])
@pytest.mark.parametrize("value", [0, 6])
def test_levels_stay_on_aligos_one_to_five_scale(field, value):
    with pytest.raises(ValidationError):
        ModifiedResult(control_status="implemented", explanation="Checked.", **{field: value})


def test_a_not_applicable_result_has_no_maturity():
    with pytest.raises(ValidationError, match="no maturity"):
        ModifiedResult(
            control_status="not_applicable", explanation="Out of scope.", justification="No cloud.", maturity_current=2
        )


def test_maturity_is_optional():
    modified = ModifiedResult(control_status="implemented", explanation="Checked.")
    assert modified.maturity_current is None and modified.maturity_target is None


# --- Saving and reporting -----------------------------------------------------------------------


def test_the_consultant_levels_are_saved_on_the_new_version_and_traced(db, context):
    organization, user, assessment, control, result = context

    new_result = modify(db, user, result, maturity_current=4, maturity_target=5)

    assert (new_result.maturity_current, new_result.maturity_target) == (4, 5)
    assert new_result.author_actor == "aligo_consultant"
    original = db.get(ControlResult, result.id)
    assert (original.maturity_current, original.maturity_target) == (None, None)  # versions are immutable
    review = db.query(ControlResultReview).filter_by(control_result_id=result.id).one()
    trace = db.get(DecisionTraceRecord, review.review_trace_id)
    assert trace.output["modified_result"]["maturity_current"] == 4
    assert trace.output["modified_result"]["maturity_target"] == 5


def test_the_report_uses_the_consultant_levels(db, context):
    organization, user, assessment, control, result = context
    modify(db, user, result, maturity_current=4, maturity_target=5)

    view = build_report_view(DbReportSource().load(db, organization.id, assessment.id), GENERATED_AT)

    [maturity] = [item for item in view.maturity.controls if item.code == control.control_code]
    assert (maturity.current, maturity.current_basis) == (4, "consultant")
    assert (maturity.target, maturity.target_basis) == (5, "consultant")
    assert maturity.gap == 1


def test_leaving_the_levels_empty_lets_the_rule_derive_them(db, context):
    organization, user, assessment, control, result = context
    modify(db, user, result)

    view = build_report_view(DbReportSource().load(db, organization.id, assessment.id), GENERATED_AT)

    [maturity] = [item for item in view.maturity.controls if item.code == control.control_code]
    assert (maturity.current, maturity.current_basis) == (1, "rule")
    assert maturity.target_basis == "provisional_default"


def test_a_level_left_empty_keeps_the_reviewed_versions_value(db):
    organization, user, assessment, control = make_assessment_context(db)
    trace = make_trace(db, organization, assessment, output={"status": "partially_implemented"})
    result = make_result(db, organization, control, trace_id=trace.id, maturity_current=2, maturity_target=4)

    new_result = modify(db, user, result, maturity_target=3)

    assert (new_result.maturity_current, new_result.maturity_target) == (2, 3)


def test_an_explicit_null_clears_a_level(db):
    organization, user, assessment, control = make_assessment_context(db)
    trace = make_trace(db, organization, assessment, output={"status": "partially_implemented"})
    result = make_result(db, organization, control, trace_id=trace.id, maturity_current=2, maturity_target=4)

    new_result = modify(db, user, result, maturity_current=None)

    assert (new_result.maturity_current, new_result.maturity_target) == (None, 4)


def test_changing_to_not_applicable_clears_the_maturity(db):
    organization, user, assessment, control = make_assessment_context(db)
    trace = make_trace(db, organization, assessment, output={"status": "partially_implemented"})
    result = make_result(db, organization, control, trace_id=trace.id, maturity_current=2, maturity_target=4)

    new_result = modify(
        db, user, result, control_status="not_applicable", justification="The organization has no cloud services."
    )

    assert (new_result.maturity_current, new_result.maturity_target) == (None, None)


def test_the_review_queue_shows_the_target(db):
    organization, user, assessment, control = make_assessment_context(db)
    trace = make_trace(db, organization, assessment, output={"status": "partially_implemented"})
    make_result(db, organization, control, trace_id=trace.id, maturity_current=2, maturity_target=4)

    [item] = list_pending_reviews(db, user)

    assert (item.maturity_current, item.maturity_target) == (2, 4)


# --- Levels set while accepting (AGRC-270) -------------------------------------------------------


def accept(db, user, result, **levels):
    review = save_review_decision(
        db, result.id, ReviewDecision(outcome="accepted", comment="", **levels), user
    )
    db.commit()
    db.expire_all()
    return db.get(ControlResultReview, review.id)


@pytest.mark.parametrize("outcome", ["modified", "rejected"])
def test_only_an_accepting_decision_carries_levels_directly(outcome):
    with pytest.raises(ValidationError, match="Maturity levels"):
        ReviewDecision(
            outcome=outcome,
            comment="Checked.",
            modified_result={"control_status": "implemented", "explanation": "MFA."} if outcome == "modified" else None,
            maturity_current=3,
        )


@pytest.mark.parametrize("value", [0, 6])
def test_accepted_levels_stay_on_aligos_scale(value):
    with pytest.raises(ValidationError):
        ReviewDecision(outcome="accepted", maturity_target=value)


def test_accepting_with_levels_keeps_the_agent_version_and_stores_them_on_the_review(db, context):
    organization, user, assessment, control, result = context

    review = accept(db, user, result, maturity_current=2, maturity_target=4)

    assert (review.maturity_current, review.maturity_target) == (2, 4)
    assert review.resulting_result_id is None
    unchanged = db.get(ControlResult, result.id)
    assert (unchanged.maturity_current, unchanged.maturity_target) == (None, None)
    trace = db.get(DecisionTraceRecord, review.review_trace_id)
    assert trace.output["maturity"] == {"maturity_current": 2, "maturity_target": 4}


def test_the_report_uses_the_levels_set_while_accepting(db, context):
    organization, user, assessment, control, result = context
    accept(db, user, result, maturity_current=2, maturity_target=4)

    view = build_report_view(DbReportSource().load(db, organization.id, assessment.id), GENERATED_AT)

    [maturity] = [item for item in view.maturity.controls if item.code == control.control_code]
    assert (maturity.current, maturity.current_basis) == (2, "consultant")
    assert (maturity.target, maturity.target_basis) == (4, "consultant")
    [final] = [item for item in view.results if item.code == control.control_code]
    assert (final.maturity_current, final.maturity_target) == (2, 4)


def test_accepting_with_only_a_target_lets_the_rule_derive_the_current_level(db, context):
    organization, user, assessment, control, result = context
    accept(db, user, result, maturity_target=4)

    view = build_report_view(DbReportSource().load(db, organization.id, assessment.id), GENERATED_AT)

    [maturity] = [item for item in view.maturity.controls if item.code == control.control_code]
    assert maturity.current_basis == "rule"
    assert (maturity.target, maturity.target_basis) == (4, "consultant")


def test_accepting_without_levels_is_unchanged(db, context):
    organization, user, assessment, control, result = context

    review = accept(db, user, result)

    assert (review.maturity_current, review.maturity_target) == (None, None)
    trace = db.get(DecisionTraceRecord, review.review_trace_id)
    assert "maturity" not in trace.output


def test_a_not_applicable_result_cannot_be_accepted_with_levels(db):
    organization, user, assessment, control = make_assessment_context(db)
    trace = make_trace(db, organization, assessment, output={"status": "not_applicable"})
    result = make_result(
        db, organization, control, trace_id=trace.id, control_status="not_applicable", justification="No cloud."
    )

    with pytest.raises(HTTPException) as raised:
        accept(db, user, result, maturity_current=2)

    assert raised.value.status_code == 422
