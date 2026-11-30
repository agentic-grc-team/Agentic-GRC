"""HU-16 run history and AGRC-121 acceptance checks against PostgreSQL."""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.models import GapAnalysisRun
from app.schemas.expert_review import ReviewDecision
from app.services.assessment_status import refresh_assessment_status
from app.services.expert_reviews import save_review_decision
from app.services.gap_analysis_runs import list_gap_analysis_runs, record_gap_analysis_run, run_gap_list
from tests.test_agent_results_db import agent_output, save, setup_assessment
from tests.test_assessments_db import make_user
from tests.test_expert_review_db import db  # noqa: F401


def _stored_run(db):
    organization, user, assessment, _ = setup_assessment(db, codes=("PR.AA-03",))
    run = record_gap_analysis_run(
        db, organization.id, assessment.id, trigger="regeneration", requested_by_user_id=user.id
    )
    db.commit()
    return run


def test_requester_of_a_stored_run_cannot_be_deleted(db):
    organization, _, assessment, _ = setup_assessment(db, codes=("PR.AA-03",))
    requester = make_user(db)
    record_gap_analysis_run(
        db,
        organization.id,
        assessment.id,
        trigger="regeneration",
        requested_by_user_id=requester.id,
    )
    db.commit()

    with pytest.raises(
        IntegrityError,
        match="fk_gap_analysis_runs_requested_by_user_id_users",
    ):
        db.execute(text("DELETE FROM users WHERE id = :id"), {"id": requester.id})


def test_completion_and_regeneration_record_distinct_runs_without_duplicate_findings(db):
    organization, user, assessment, _ = setup_assessment(db, codes=("PR.AA-01", "PR.AA-03", "PR.AA-05"))
    outcomes = (
        ("PR.AA-01", "partially_implemented"),
        ("PR.AA-03", "not_implemented"),
        ("PR.AA-05", "not_applicable"),
    )
    for code, status in outcomes:
        (row,) = save(
            db,
            organization,
            assessment,
            agent_output(
                control_ids=[code],
                status=status,
                evidence_pending=False,
                summary=f"The {code} interview answer.",
            ),
        )
        save_review_decision(db, row.id, ReviewDecision(outcome="accepted", comment="Checked."), user)
    db.commit()

    runs = list_gap_analysis_runs(db, organization.id, assessment.id)
    assert len(runs) == 1
    assert runs[0].trigger == "completion"
    first_gaps = run_gap_list(runs[0]).gaps
    assert {gap.control_code for gap in first_gaps} == {"PR.AA-01", "PR.AA-03"}
    assert {gap.control_status for gap in first_gaps} == {"partially_implemented", "not_implemented"}
    assert all(gap.evidence or gap.evidence_absent for gap in first_gaps)
    assert len({gap.control_code for gap in first_gaps}) == len(first_gaps)

    refresh_assessment_status(db, organization.id, assessment.id)
    db.commit()
    assert len(list_gap_analysis_runs(db, organization.id, assessment.id)) == 1

    regenerated = record_gap_analysis_run(
        db, organization.id, assessment.id, trigger="regeneration", requested_by_user_id=user.id
    )
    db.commit()
    assert regenerated.requested_by_user_id == user.id
    assert regenerated.gap_count == 2
    assert len({gap.control_code for gap in run_gap_list(regenerated).gaps}) == 2
    assert len(list_gap_analysis_runs(db, organization.id, assessment.id)) == 2


def test_aborted_regeneration_leaves_no_partial_run(db):
    organization, user, assessment, _ = setup_assessment(db, codes=("PR.AA-03",))
    record_gap_analysis_run(db, organization.id, assessment.id, trigger="regeneration", requested_by_user_id=user.id)
    db.rollback()
    assert db.scalars(select(GapAnalysisRun).where(GapAnalysisRun.assessment_id == assessment.id)).all() == []


def test_gap_analysis_runs_have_row_level_security_enabled(db):
    enabled = db.scalar(
        text(
            """
            SELECT relrowsecurity
            FROM pg_class
            WHERE oid = 'public.gap_analysis_runs'::regclass
            """
        )
    )
    assert enabled is True


def test_gap_analysis_runs_reject_updates(db):
    run = _stored_run(db)

    with pytest.raises(DBAPIError, match="gap_analysis_runs is append-only"):
        db.execute(text("UPDATE gap_analysis_runs SET gap_count = gap_count + 1 WHERE id = :id"), {"id": run.id})
        db.flush()


def test_gap_analysis_runs_reject_deletes(db):
    run = _stored_run(db)

    with pytest.raises(DBAPIError, match="gap_analysis_runs is append-only"):
        db.execute(text("DELETE FROM gap_analysis_runs WHERE id = :id"), {"id": run.id})
        db.flush()


def test_gap_analysis_runs_reject_truncate(db):
    _stored_run(db)

    with pytest.raises(DBAPIError, match="gap_analysis_runs is append-only"):
        db.execute(text("TRUNCATE TABLE gap_analysis_runs"))
        db.flush()
