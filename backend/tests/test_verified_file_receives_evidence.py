"""AGRC-269 follow-up: a file a consultant verified is the requested evidence received.

The agent sets evidence_pending on an implemented or partial result when evidence is requested.
Accepting keeps that version, so without this the request never closed and an accepted result
could not reach 3 Managed even with a verified file.
"""

from uuid import uuid4

from app.schemas.maturity import MaturityEvidence
from app.schemas.report import LINKED_EVIDENCE_VERIFICATION_LABELS, LinkedEvidenceFile
from app.services.reports.builder import build_report_view
from tests.test_report_compliance import _final
from tests.test_reports import FIXED_DT, make_test_report_input


def linked_file(verified: bool) -> LinkedEvidenceFile:
    verification = "verified" if verified else "not_verified"
    return LinkedEvidenceFile(
        id=uuid4(),
        file_name="mfa-policy.pdf",
        file_type="PDF",
        size_bytes=1024,
        sha256="a" * 64,
        uploaded_at=FIXED_DT,
        linked_at=FIXED_DT,
        verification=verification,
        verification_label=LINKED_EVIDENCE_VERIFICATION_LABELS[verification],
        verified_at=FIXED_DT if verified else None,
    )


def accepted_with_pending_evidence(*files: LinkedEvidenceFile):
    control = _final("PR.AA-03", "implemented")
    control.versions[0].evidence_pending = True
    control.linked_evidence = list(files)
    return control


def view_for(control, evidence: MaturityEvidence | None = None):
    data = make_test_report_input(controls=[control])
    if evidence is not None:
        data.maturity_evidence = {control.code: evidence}
    return build_report_view(data, FIXED_DT)


def test_a_verified_linked_file_closes_the_evidence_request():
    view = view_for(accepted_with_pending_evidence(linked_file(verified=True)))

    [result] = view.results
    assert result.evidence_pending is False
    assert view.summary.final_with_evidence_pending == 0


def test_a_linked_file_nobody_verified_leaves_it_pending():
    view = view_for(accepted_with_pending_evidence(linked_file(verified=False)))

    [result] = view.results
    assert result.evidence_pending is True
    assert view.summary.final_with_evidence_pending == 1


def test_no_file_leaves_it_pending():
    [result] = view_for(accepted_with_pending_evidence()).results
    assert result.evidence_pending is True


def test_an_accepted_result_with_a_verified_file_reaches_managed():
    evidence = MaturityEvidence(
        documented=True,
        verified_practice=True,
        consultant_verified=True,
        document_references=["document_span:x"],
        verification_references=["document_span:x"],
    )

    verified = view_for(accepted_with_pending_evidence(linked_file(verified=True)), evidence)
    [row] = verified.maturity.controls
    assert row.current == 3
    assert row.requires_review is False
    assert not any("still pending" in reason for reason in row.reasons)

    unverified = view_for(accepted_with_pending_evidence(linked_file(verified=False)), evidence)
    [row] = unverified.maturity.controls
    assert row.current == 2
    assert any("requested evidence is still pending" in reason for reason in row.reasons)
