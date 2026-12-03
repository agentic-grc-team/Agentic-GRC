"""AGRC-190 to AGRC-193: current and target maturity, gaps, and the report."""

from datetime import datetime, timezone

import pytest

from app.core.config import Settings
from app.schemas.maturity import DEFAULT_TARGET_LEVEL, MaturityEvidence
from app.schemas.report import (
    STATUS_LABELS,
    Exclusion,
    FinalResult,
    PendingItem,
    ReportExport,
    ScopeItem,
)
from app.services.evidence_links import link_evidence_to_control
from app.services.m365.snapshots import collect_snapshot
from app.services.maturity import assess_maturity, maturity_evidence
from app.services.reports.builder import build_report_view
from app.services.reports.pdf import render_report_pdf
from app.services.reports.source import DbReportSource
from tests.test_answer_proposals import (  # noqa: F401 (PostgreSQL fixture)
    MFA_POLICY,
    db,
    document,
)
from tests.test_contradictions import NEGATED_POLICY, answer
from tests.test_evidence_items import make_setup, proposal
from tests.test_report_db_source import make_result, make_review
from tests.test_reports import extract_pdf_text

REVIEWED_AT = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
DOCUMENTED = MaturityEvidence(documented=True, document_references=["document_span:doc-1#page=2"])
VERIFIED = MaturityEvidence(
    documented=True,
    document_references=["document_span:doc-1#page=2"],
    verified_practice=True,
    verification_references=["tenant_configuration:snap-1/"],
)


def final(code, status, **changes):
    fields = dict(
        code=code,
        title=f"Subcategory {code}",
        control_status=status,
        status_label=STATUS_LABELS[status],
        basis="accepted_agent_result",
        reviewed_by="Aligo consultant",
        reviewed_at=REVIEWED_AT,
        explanation="Reviewed.",
    )
    fields.update(changes)
    return FinalResult(**fields)


def one(result, evidence=None):
    scope = [ScopeItem(code=result.code, title=result.title)]
    [control] = assess_maturity(scope, [result], [], [], {result.code: evidence} if evidence else {}).controls
    return control


# --- Derivation rules (pure) ------------------------------------------------------------------


def test_not_implemented_is_level_zero_with_the_full_gap_to_the_default_target():
    control = one(final("PR.AA-03", "not_implemented"), VERIFIED)

    assert control.state == "assessed"
    assert (control.current, control.current_label, control.current_basis) == (0, "Not performed", "rule")
    assert (control.target, control.target_basis) == (DEFAULT_TARGET_LEVEL, "provisional_default")
    assert control.gap == 3


def test_partially_implemented_never_goes_above_performed():
    assert one(final("PR.AA-03", "partially_implemented"), VERIFIED).current == 1


def test_implemented_without_a_document_is_performed():
    control = one(final("PR.AA-03", "implemented"))

    assert control.current == 1
    assert any("No confirmed document answer" in reason for reason in control.reasons)


def test_implemented_with_a_document_is_documented_but_not_managed_without_verification():
    control = one(final("PR.AA-03", "implemented"), DOCUMENTED)

    assert (control.current, control.current_label) == (2, "Documented")
    assert control.references == ["document_span:doc-1#page=2"]
    assert any("no independent verification" in reason for reason in control.reasons)


def test_a_verified_documented_practice_is_managed():
    control = one(final("PR.AA-03", "implemented"), VERIFIED)

    assert (control.current, control.current_label) == (3, "Managed")
    assert control.gap == 0
    assert control.references == ["document_span:doc-1#page=2", "tenant_configuration:snap-1/"]
    assert control.requires_review is False


def test_a_contradiction_caps_the_level_and_asks_for_review():
    evidence = VERIFIED.model_copy(update={"contradiction": True, "contradiction_ids": ["answer_vs_document:a|b"]})

    control = one(final("PR.AA-03", "implemented"), evidence)

    assert control.current == 2
    assert control.requires_review is True
    assert "contradiction:answer_vs_document:a|b" in control.references


def test_pending_evidence_caps_the_level_and_asks_for_review():
    control = one(final("PR.AA-03", "implemented", evidence_pending=True), VERIFIED)

    assert control.current == 2
    assert control.requires_review is True


def test_a_consultant_level_and_target_always_win():
    control = one(final("PR.AA-03", "not_implemented", maturity_current=4, maturity_target=5), VERIFIED)

    assert (control.current, control.current_basis) == (4, "consultant")
    assert (control.target, control.target_basis) == (5, "consultant")
    assert control.gap == 1


def test_the_gap_is_never_negative():
    control = one(final("PR.AA-03", "implemented", maturity_target=1), VERIFIED)

    assert (control.current, control.target, control.gap) == (3, 1, 0)


def test_not_assessed_not_applicable_and_pending_get_no_level():
    scope = [ScopeItem(code=code, title=code) for code in ("GV.OC-01", "PR.AA-03", "PR.AA-05", "ID.AM-01")]
    summary = assess_maturity(
        scope,
        [final("PR.AA-03", "not_assessed", not_assessed_reason="The owner was absent."), final("ID.AM-01", "implemented")],
        [Exclusion(code="GV.OC-01", title="GV.OC-01", justification="Out of scope.", reviewed_by="A", reviewed_at=REVIEWED_AT)],
        [PendingItem(code="PR.AA-05", title="PR.AA-05", reason="awaiting_review", reason_label="Awaiting consultant review")],
    )

    states = {control.code: control for control in summary.controls}
    assert states["GV.OC-01"].state == "not_applicable"
    assert states["PR.AA-03"].state == "insufficient_information"
    assert "The owner was absent." in states["PR.AA-03"].reasons[0]
    assert states["PR.AA-05"].state == "pending_review"
    for code in ("GV.OC-01", "PR.AA-03", "PR.AA-05"):
        assert states[code].current is None and states[code].target is None and states[code].gap is None
    assert [control.code for control in summary.controls] == ["GV.OC-01", "ID.AM-01", "PR.AA-03", "PR.AA-05"]
    assert (summary.assessed, summary.not_applicable, summary.insufficient_information, summary.pending_review) == (
        1,
        1,
        1,
        1,
    )
    # Only the assessed subcategory counts in the averages.
    assert (summary.average_current, summary.average_target, summary.average_gap) == (1, 3, 2)


def test_averages_and_functions_over_assessed_subcategories():
    results = [
        final("PR.AA-03", "implemented"),
        final("PR.AA-05", "not_implemented"),
        final("GV.OC-01", "implemented", maturity_current=4, maturity_target=4),
    ]
    scope = [ScopeItem(code=result.code, title=result.title) for result in results]

    summary = assess_maturity(scope, results, [], [], {"PR.AA-03": VERIFIED})

    assert summary.average_current == pytest.approx((3 + 0 + 4) / 3, abs=0.01)
    assert summary.below_target == 1
    assert [(row.function, row.assessed, row.average_current) for row in summary.by_function] == [
        ("GV", 1, 4),
        ("PR", 2, 1.5),
    ]
    assert summary.provisional is True
    assert "NIST does not define maturity levels" in summary.disclaimer


def test_the_model_works_for_any_number_of_subcategories():
    empty = assess_maturity([], [], [], [])
    assert empty.controls == [] and empty.average_current is None and empty.by_function == []

    many = [final(f"PR.PS-{n:02d}", "implemented") for n in range(1, 7)]
    summary = assess_maturity([ScopeItem(code=r.code, title=r.title) for r in many], many, [], [])
    assert summary.assessed == 6 and summary.average_current == 1


# --- Evidence signals from the database --------------------------------------------------------


@pytest.fixture
def setup(db):
    return make_setup(db)


def sample_snapshot(db, setup):
    """The sample tenant: the MFA check (PR.AA-03) fails and the Global Administrator count (PR.AA-05) passes."""
    return collect_snapshot(
        db, Settings(_env_file=None, ms365_data_mode="sample"), setup.organization.id, setup.assessment.id, None
    )


def attach(db, setup, evidence, user=None):
    link_evidence_to_control(db, setup.organization.id, evidence.id, setup.mfa.id, (user or setup.representative).id)
    db.commit()


def test_an_attached_document_documents_and_a_passing_check_verifies(db, setup):
    policy = document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)
    attach(db, setup, policy)
    snapshot = sample_snapshot(db, setup)

    evidence = maturity_evidence(db, setup.organization.id, setup.assessment.id)

    assert evidence["PR.AA-03"].documented is True
    assert f"document_span:{policy.id}#page=2" in evidence["PR.AA-03"].document_references
    assert evidence["PR.AA-03"].verified_practice is False  # the MFA check fails
    assert evidence["PR.AA-05"].verified_practice is True
    assert evidence["PR.AA-05"].verification_references == [f"tenant_configuration:{snapshot.id}/"]
    # The policy requires MFA but the tenant does not enforce it: an HU-14 contradiction.
    assert evidence["PR.AA-03"].contradiction is True
    assert evidence["PR.AA-03"].contradiction_ids[0].startswith("document_vs_configuration:")


@pytest.mark.parametrize("linker", ["consultant", "representative"])
def test_a_linked_file_is_never_verification(db, setup, linker):
    screenshot = document(db, setup.organization, "Admin console export.", name="console-export.pdf")
    link_evidence_to_control(db, setup.organization.id, screenshot.id, setup.mfa.id, getattr(setup, linker).id)
    db.commit()

    evidence = maturity_evidence(db, setup.organization.id, setup.assessment.id).get("PR.AA-03", MaturityEvidence())

    assert evidence.verified_practice is False
    assert evidence.documented is False


def test_an_unconfirmed_match_from_an_unattached_file_does_not_document_the_practice(db, setup):
    document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)
    # A file attached to another control does not count either.
    other = document(db, setup.organization, MFA_POLICY, name="other.pdf", assessment_id=setup.assessment.id)
    link_evidence_to_control(db, setup.organization.id, other.id, setup.review.id, setup.consultant.id)
    db.commit()

    evidence = maturity_evidence(db, setup.organization.id, setup.assessment.id)["PR.AA-03"]

    assert evidence.documented is False
    assert evidence.document_references == []


@pytest.mark.parametrize("state, documented", [("confirmed", True), ("corrected", True), ("proposed", False)])
def test_only_a_confirmed_document_answer_documents_the_practice(db, setup, state, documented):
    evidence_file = document(db, setup.organization, "Unrelated text.", assessment_id=setup.assessment.id)
    row = proposal(db, setup, evidence_file, state, user=setup.representative if state != "proposed" else None)

    evidence = maturity_evidence(db, setup.organization.id, setup.assessment.id).get("PR.AA-03", MaturityEvidence())

    assert evidence.documented is documented
    if documented:
        assert evidence.document_references == [f"document_span:{evidence_file.id}#page=2"]
    assert row.state == state


def test_a_negated_passage_does_not_document_the_practice(db, setup):
    negated = document(db, setup.organization, NEGATED_POLICY, assessment_id=setup.assessment.id)
    attach(db, setup, negated)

    evidence = maturity_evidence(db, setup.organization.id, setup.assessment.id).get("PR.AA-03", MaturityEvidence())

    assert evidence.documented is False


def test_a_contradiction_between_sources_is_carried_to_maturity(db, setup):
    answer(db, setup, "We don't use MFA.", "not_implemented")
    document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id)

    evidence = maturity_evidence(db, setup.organization.id, setup.assessment.id)["PR.AA-03"]

    assert evidence.contradiction is True
    assert evidence.contradiction_ids[0].startswith("answer_vs_document:")


# --- Reporting (AGRC-193) ----------------------------------------------------------------------


def test_the_report_carries_maturity_from_final_results_and_evidence(db, setup):
    attach(db, setup, document(db, setup.organization, MFA_POLICY, assessment_id=setup.assessment.id))
    sample_snapshot(db, setup)
    accepted = make_result(db, setup.organization, setup.mfa, control_status="implemented")
    make_review(db, setup.organization, accepted, setup.consultant)
    make_result(db, setup.organization, setup.review, control_status="implemented")  # not reviewed yet

    view = build_report_view(DbReportSource().load(db, setup.organization.id, setup.assessment.id), REVIEWED_AT)

    controls = {control.code: control for control in view.maturity.controls}
    mfa = controls["PR.AA-03"]
    # Documented by the policy; the failing MFA check means it is not verified, so not Managed.
    assert (mfa.current, mfa.current_label, mfa.target, mfa.gap) == (2, "Documented", 3, 1)
    assert mfa.current_basis == "rule" and mfa.target_basis == "provisional_default"
    assert any("no independent verification" in reason for reason in mfa.reasons)
    # PR.AA-05 has a passing check but no final result yet, so it gets no level.
    assert controls["PR.AA-05"].state == "pending_review"
    assert controls["PR.AA-05"].current is None
    assert view.maturity.average_current == 2

    exported = ReportExport(report=view).model_dump(mode="json")
    assert exported["export_version"] == "1.4"
    assert exported["report"]["maturity"]["model_version"] == "rule:maturity-0.1"
    assert exported["report"]["maturity"]["controls"][0]["code"] == "PR.AA-03"

    text = extract_pdf_text(render_report_pdf(view))
    assert "8. Maturity (provisional)" in text
    assert "2 Documented" in text
    assert "Pending review" in text


def test_a_consultant_level_on_the_final_version_reaches_the_report(db, setup):
    agent = make_result(db, setup.organization, setup.mfa, control_status="implemented")
    make_result(
        db,
        setup.organization,
        setup.mfa,
        version_no=2,
        based_on_result_id=agent.id,
        author_actor="aligo_consultant",
        author_user_id=setup.consultant.id,
        control_status="implemented",
        explanation="Consultant version.",
        maturity_current=4,
        maturity_target=5,
    )

    view = build_report_view(DbReportSource().load(db, setup.organization.id, setup.assessment.id), REVIEWED_AT)

    mfa = next(control for control in view.maturity.controls if control.code == "PR.AA-03")
    assert (mfa.current, mfa.current_basis, mfa.target, mfa.target_basis, mfa.gap) == (4, "consultant", 5, "consultant", 1)


def test_the_existing_compliance_figure_is_unchanged(db, setup):
    accepted = make_result(db, setup.organization, setup.mfa, control_status="implemented")
    make_review(db, setup.organization, accepted, setup.consultant)

    view = build_report_view(DbReportSource().load(db, setup.organization.id, setup.assessment.id), REVIEWED_AT)

    assert view.summary.compliance.value_pct == 100.0
    assert view.maturity.controls[0].current == 1
