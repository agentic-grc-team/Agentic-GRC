"""Microsoft 365 configuration evidence in the report, PDF and JSON export (AGRC-163)."""

from datetime import datetime, timezone
from uuid import uuid4

from app.core.config import Settings
from app.schemas.report import ReportExport, TenantCheckEvidence, TenantEvidence, TenantSettingReference
from app.services.reports.builder import build_report_view
from app.services.reports.pdf import render_report_pdf
from app.services.m365.snapshots import collect_snapshot
from app.services.reports.source import DbReportSource
from tests.test_assessments_db import make_assessment, make_control, make_organization
from tests.test_reports import extract_pdf_text, make_test_report_input
from tests.test_tenant_snapshots_api import db  # noqa: F401 (PostgreSQL fixture)

GENERATED_AT = datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)
COLLECTED_AT = datetime(2026, 11, 29, 9, 30, tzinfo=timezone.utc)
SNAPSHOT_ID = uuid4()


def tenant_evidence() -> TenantEvidence:
    return TenantEvidence(
        snapshot_id=SNAPSHOT_ID,
        collected_at=COLLECTED_AT,
        source="sample",
        source_label="Sample data (not a real tenant)",
        tenant_name="Halverston Community Bank (sample)",
        checks=[
            TenantCheckEvidence(
                check_id="inactive_accounts",
                title="Accounts inactive for 90+ days",
                control_code="PR.AA-01",
                outcome="not_available",
                outcome_label="Not available",
                summary="Sign-in activity is not available.",
            ),
            TenantCheckEvidence(
                check_id="mfa_required",
                title="MFA is required for all users",
                control_code="PR.AA-03",
                outcome="fail",
                outcome_label="Fail",
                summary="No setting requires MFA for all users.",
                settings=[
                    TenantSettingReference(
                        reference=f"tenant_configuration:{SNAPSHOT_ID}/securityDefaults/isEnabled",
                        excerpt="isEnabled: false",
                    )
                ],
            ),
        ],
    )


def view_with_tenant():
    data = make_test_report_input().model_copy(update={"tenant_evidence": tenant_evidence()})
    return build_report_view(data, GENERATED_AT)


def test_the_report_view_carries_the_tenant_evidence():
    view = view_with_tenant()

    assert view.tenant_evidence is not None
    assert view.tenant_evidence.collected_at == COLLECTED_AT
    assert [check.control_code for check in view.tenant_evidence.checks] == ["PR.AA-01", "PR.AA-03"]


def test_a_report_without_a_snapshot_has_no_tenant_evidence():
    assert build_report_view(make_test_report_input(), GENERATED_AT).tenant_evidence is None


def test_the_json_export_includes_the_tenant_evidence_with_its_date_and_settings():
    exported = ReportExport(report=view_with_tenant()).model_dump(mode="json")

    assert exported["export_version"] == "1.7"
    tenant = exported["report"]["tenant_evidence"]
    assert tenant["collected_at"] == "2026-11-29T09:30:00Z"
    assert tenant["source"] == "sample"
    [mfa] = [check for check in tenant["checks"] if check["check_id"] == "mfa_required"]
    assert mfa["settings"][0]["reference"].endswith("/securityDefaults/isEnabled")


def test_the_pdf_shows_each_tenant_result_with_its_date_and_setting():
    text = extract_pdf_text(render_report_pdf(view_with_tenant()))

    assert "7. Microsoft 365 configuration evidence" in text
    assert "Sample data (not a real tenant)" in text
    assert "2026-11-29" in text
    assert "Fail" in text
    assert "Not available" in text
    assert "securityDefaults/isEnabled" in text


def test_the_pdf_says_when_no_tenant_configuration_was_collected():
    text = extract_pdf_text(render_report_pdf(build_report_view(make_test_report_input(), GENERATED_AT)))

    assert "No Microsoft 365 configuration has been collected." in text


# Against PostgreSQL: the report reads the newest snapshot's check results.


def test_the_database_report_uses_the_newest_snapshot(db):
    organization = make_organization(db)
    assessment = make_assessment(db, organization)
    make_control(db, organization, assessment, control_code="PR.AA-03")
    settings = Settings(_env_file=None, ms365_data_mode="sample")
    collect_snapshot(db, settings, organization.id, assessment.id, None)
    newest = collect_snapshot(db, settings, organization.id, assessment.id, None)

    data = DbReportSource().load(db, organization.id, assessment.id)

    assert data.tenant_evidence is not None
    assert data.tenant_evidence.snapshot_id == newest.id
    assert {check.check_id for check in data.tenant_evidence.checks} == {
        "mfa_required",
        "global_admin_count",
        "inactive_accounts",
        "mfa_registration",
    }
    assert data.tenant_evidence.tenant_name == "Halverston Community Bank (sample)"
