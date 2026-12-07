"""Gap list of an assessment (HU-17). Pure unit tests on the service, no database."""

from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4

import pdfplumber
import pytest

from app.schemas.report import (
    AssessmentInfo,
    ControlInScope,
    LinkedEvidenceFile,
    OrganizationInfo,
    ReportInput,
    ResultReview,
    ResultVersion,
)
from app.services.assessment_scope import CONTROLS_AWAITING_RULES, KB_SCOPES
from app.services.gaps import build_gap_list
from app.services.report_signing import canonical_snapshot
from app.services.remediation import REMEDIATION_TEMPLATES
from app.services.remediation import RULE_ID as REMEDIATION_RULE_ID
from app.services.reports.builder import build_report_view
from app.services.reports.pdf import render_report_pdf
from app.services.risk_classification import (
    CONTROL_RULES,
    RULE_ID,
    RULE_VERSION,
    ControlRule,
)

NOW = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)
TITLES = {
    "PR.AA-01": "Identities managed",
    "PR.AA-03": "Users authenticated",
    "PR.AA-05": "Access permissions managed",
}


def consultant_version(status, version_no=1, **changes):
    fields = {
        "version_no": version_no,
        "author_actor": "aligo_consultant",
        "author_name": "Aligo consultant",
        "control_status": status,
        "explanation": f"Consultant set {status}.",
        "created_at": NOW,
    }
    if status == "not_assessed":
        fields["not_assessed_reason"] = "Nobody could answer."
    if status == "not_applicable":
        fields["justification"] = "Out of scope."
    fields.update(changes)
    return ResultVersion(**fields)


def agent_version(status, review_outcome=None, version_no=1):
    review = None
    if review_outcome:
        review = ResultReview(
            outcome=review_outcome, reviewer_name="Aligo consultant", reviewed_at=NOW
        )
    return ResultVersion(
        version_no=version_no,
        author_actor="agent",
        control_status=status,
        explanation=f"Agent assessed {status}.",
        created_at=NOW,
        review=review,
    )


def report_input(**versions_by_code):
    return ReportInput(
        organization=OrganizationInfo(
            id=uuid4(), name="Org", sector="Other", size="Unknown"
        ),
        assessment=AssessmentInfo(
            id=uuid4(), title="Q4", kb_version="demo-0.2", status="in_progress"
        ),
        controls=[
            ControlInScope(code=code, title=TITLES.get(code, code), versions=versions)
            for code, versions in versions_by_code.items()
        ],
    )


def codes(gap_list):
    return [gap.control_code for gap in gap_list.gaps]


def test_only_final_partially_or_not_implemented_results_are_gaps():
    data = report_input(
        **{
            "PR.AA-01": [consultant_version("implemented")],
            "PR.AA-03": [consultant_version("not_assessed")],
            "PR.AA-05": [consultant_version("partially_implemented")],
        }
    )

    gap_list = build_gap_list(data, NOW)

    assert codes(gap_list) == ["PR.AA-05"]


def test_report_pdf_and_signed_snapshot_use_reviewed_gap_details():
    data = report_input(**{"PR.AA-03": [consultant_version("not_implemented")]})
    view = build_report_view(data, NOW)
    gaps = build_gap_list(data, NOW, view=view)
    snapshot, canonical, digest = canonical_snapshot(view, gaps)

    assert snapshot["gap_list"]["gaps"][0]["control_code"] == "PR.AA-03"
    assert snapshot["gap_list"]["gaps"][0]["remediation"] is not None
    later = NOW.replace(minute=NOW.minute + 1)
    _, later_canonical, later_digest = canonical_snapshot(
        build_report_view(data, later), build_gap_list(data, later)
    )
    assert (canonical, digest) == (later_canonical, later_digest)

    with pdfplumber.open(BytesIO(render_report_pdf(view, gap_list=gaps))) as pdf:
        text = " ".join(page.extract_text() or "" for page in pdf.pages)
    assert "Gaps, risks and remediation" in text
    assert "PR.AA-03" in text
    assert gaps.gaps[0].remediation.task in text


def test_an_unreviewed_agent_draft_is_not_a_gap_but_counts_as_pending():
    data = report_input(
        **{
            "PR.AA-01": [agent_version("not_implemented")],
            "PR.AA-03": [agent_version("not_implemented", review_outcome="accepted")],
        }
    )

    gap_list = build_gap_list(data, NOW)

    assert codes(gap_list) == ["PR.AA-03"]
    assert gap_list.gaps[0].basis == "accepted_agent_result"
    assert gap_list.pending_controls == 1


def test_the_latest_version_decides_and_is_cited():
    # The agent said not implemented, the consultant's version 2 says implemented: no gap.
    fixed = report_input(
        **{
            "PR.AA-03": [
                agent_version("not_implemented", "modified"),
                consultant_version("implemented", 2),
            ]
        }
    )
    assert build_gap_list(fixed, NOW).gaps == []

    # The other way round: the gap cites version 2, the one it is based on.
    found = report_input(
        **{
            "PR.AA-03": [
                agent_version("implemented", "modified"),
                consultant_version("not_implemented", 2),
            ]
        }
    )
    (gap,) = build_gap_list(found, NOW).gaps
    assert gap.result_version == 2
    assert gap.basis == "consultant_version"


def test_gaps_are_ordered_by_criticality_and_carry_the_classification():
    data = report_input(
        **{
            "PR.AA-05": [consultant_version("partially_implemented")],
            "PR.AA-03": [consultant_version("not_implemented")],
            "PR.AA-01": [consultant_version("partially_implemented")],
        }
    )

    gap_list = build_gap_list(data, NOW)

    # Same priority and worst risk for all three, so not implemented first, then by control code.
    assert codes(gap_list) == ["PR.AA-03", "PR.AA-01", "PR.AA-05"]
    first = gap_list.gaps[0]
    assert first.classified is True
    assert first.priority == "High"
    assert [(risk.name, risk.severity) for risk in first.risks] == [
        ("Unauthorized access", "Extreme"),
        ("System compromise", "Extreme"),
    ]
    assert first.reason == CONTROL_RULES["PR.AA-03"].reason
    assert (gap_list.rules_id, gap_list.rules_version, gap_list.rules_provisional) == (
        RULE_ID,
        RULE_VERSION,
        True,
    )


def test_priority_comes_before_status_in_the_order(monkeypatch):
    monkeypatch.setitem(
        CONTROL_RULES,
        "PR.AA-05",
        ControlRule(
            priority="Critical", risks=("Unauthorized access",), reason="Test rule."
        ),
    )
    data = report_input(
        **{
            "PR.AA-03": [consultant_version("not_implemented")],
            "PR.AA-05": [consultant_version("partially_implemented")],
        }
    )

    assert codes(build_gap_list(data, NOW)) == ["PR.AA-05", "PR.AA-03"]


def test_a_control_without_a_rule_is_listed_as_not_classified_after_the_others(
    monkeypatch,
):
    monkeypatch.delitem(CONTROL_RULES, "PR.AA-01")
    data = report_input(
        **{
            "PR.AA-01": [consultant_version("not_implemented")],
            "PR.AA-05": [consultant_version("partially_implemented")],
        }
    )

    gap_list = build_gap_list(data, NOW)

    assert codes(gap_list) == ["PR.AA-05", "PR.AA-01"]
    unclassified = gap_list.gaps[1]
    assert unclassified.classified is False
    assert unclassified.priority is None
    assert unclassified.risks == []
    assert unclassified.reason is None


def test_no_results_give_no_gaps():
    gap_list = build_gap_list(report_input(**{"PR.AA-01": [], "PR.AA-03": []}), NOW)

    assert gap_list.gaps == []
    assert gap_list.pending_controls == 2


def test_a_risk_without_a_severity_from_aligo_is_shown_as_pending_and_ranked_after_rated_ones(
    monkeypatch,
):
    # AGRC-202: a risk named in Aligo's guide without a severity is shown with severity None,
    # never an invented one, and a gap with no rated risk comes after the rated ones.
    monkeypatch.setitem(
        CONTROL_RULES,
        "PR.AA-01",
        ControlRule(
            priority="High", risks=("Unaddressed vulnerabilities",), reason="Test rule."
        ),
    )
    data = report_input(
        **{
            "PR.AA-01": [consultant_version("not_implemented")],
            "PR.AA-03": [consultant_version("not_implemented")],
        }
    )

    gap_list = build_gap_list(data, NOW)

    assert codes(gap_list) == ["PR.AA-03", "PR.AA-01"]
    pending = gap_list.gaps[1]
    assert pending.classified is True
    assert pending.priority == "High"
    assert [(risk.name, risk.severity) for risk in pending.risks] == [
        ("Unaddressed vulnerabilities", None)
    ]
    assert pending.remediation is not None


def test_a_rule_naming_a_risk_outside_aligo_list_is_not_classified_instead_of_failing(
    monkeypatch,
):
    monkeypatch.setitem(
        CONTROL_RULES,
        "PR.AA-01",
        ControlRule(priority="High", risks=("Data loss",), reason="Test rule."),
    )
    data = report_input(
        **{
            "PR.AA-01": [consultant_version("not_implemented")],
            "PR.AA-03": [consultant_version("not_implemented")],
        }
    )

    gap_list = build_gap_list(data, NOW)

    assert codes(gap_list) == ["PR.AA-03", "PR.AA-01"]
    assert gap_list.gaps[1].classified is False
    assert gap_list.gaps[1].priority is None


def test_the_gap_list_reuses_a_given_report_view():
    data = report_input(**{"PR.AA-03": [consultant_version("not_implemented")]})
    view = build_report_view(data, NOW)
    # Remove the result from the view: the gap list must follow the view it is given.
    view = view.model_copy(update={"results": []})

    assert build_gap_list(data, NOW, view=view).gaps == []


def test_each_gap_carries_its_evidence_or_says_there_is_none():
    """HU-16: a finding shows the evidence behind it, or states explicitly that there is none."""
    from app.schemas.report import EvidenceReference, LinkedEvidenceFile

    cited = EvidenceReference(
        source_type="interview_turn", reference="Interview turn 4", nature="attestation"
    )
    linked = LinkedEvidenceFile(
        id=uuid4(), file_name="mfa-policy.pdf", file_type="PDF", size_bytes=1024,
        sha256="a" * 64, uploaded_at=NOW.replace(hour=9), linked_at=NOW.replace(hour=10),
    )
    data = report_input(**{
        "PR.AA-01": [consultant_version("not_implemented")],
        "PR.AA-03": [consultant_version("partially_implemented", evidence=[cited])],
        "PR.AA-05": [consultant_version("partially_implemented")],
    })
    data.controls[2].linked_evidence = [linked]

    gaps = {gap.control_code: gap for gap in build_gap_list(data, NOW).gaps}

    assert gaps["PR.AA-01"].evidence_absent is True
    assert gaps["PR.AA-01"].evidence == [] and gaps["PR.AA-01"].linked_evidence == []

    assert gaps["PR.AA-03"].evidence_absent is False
    assert [e.reference for e in gaps["PR.AA-03"].evidence] == ["Interview turn 4"]

    assert gaps["PR.AA-05"].evidence_absent is False
    assert [f.file_name for f in gaps["PR.AA-05"].linked_evidence] == ["mfa-policy.pdf"]


def test_implemented_and_not_applicable_controls_are_not_gaps():
    data = report_input(**{
        "PR.AA-01": [consultant_version("implemented")],
        "PR.AA-03": [consultant_version("not_applicable")],
        "PR.AA-05": [consultant_version("not_implemented")],
    })
    assert codes(build_gap_list(data, NOW)) == ["PR.AA-05"]


def test_a_file_linked_after_the_review_is_listed_but_does_not_count_as_evidence():
    """A file the reviewer never saw did not support the reviewed result (#76 review)."""
    from app.schemas.report import LinkedEvidenceFile

    late = LinkedEvidenceFile(
        id=uuid4(), file_name="late.pdf", file_type="PDF", size_bytes=10, sha256="b" * 64,
        uploaded_at=NOW.replace(hour=13), linked_at=NOW.replace(hour=14),
    )
    data = report_input(**{"PR.AA-03": [consultant_version("not_implemented")]})
    data.controls[0].linked_evidence = [late]

    (gap,) = build_gap_list(data, NOW).gaps

    assert [f.file_name for f in gap.linked_evidence] == ["late.pdf"]
    assert gap.linked_evidence[0].added_after_review is True
    assert gap.evidence_absent is True


# --- HU-18: remediation recommendation on each gap ------------------------------------------


def test_each_classified_gap_carries_its_remediation_recommendation():
    data = report_input(
        **{
            "PR.AA-03": [consultant_version("not_implemented")],
            "PR.AA-05": [consultant_version("partially_implemented")],
        }
    )

    gap_list = build_gap_list(data, NOW)

    assert gap_list.remediation_rules_id == REMEDIATION_RULE_ID
    assert gap_list.remediation_rules_provisional is True
    by_code = {gap.control_code: gap for gap in gap_list.gaps}
    mfa = by_code["PR.AA-03"].remediation
    review = by_code["PR.AA-05"].remediation
    assert mfa.task == REMEDIATION_TEMPLATES["PR.AA-03"].task
    assert mfa.how_to == list(REMEDIATION_TEMPLATES["PR.AA-03"].how_to)
    assert mfa.dependency == "Technology"
    assert mfa.time_horizon == "Short term"
    assert mfa.evidence_to_close == list(REMEDIATION_TEMPLATES["PR.AA-03"].evidence_to_close)
    assert mfa.justification.startswith("PR.AA-03 was assessed as not implemented (question IAM-01).")
    assert mfa.justification.endswith(
        "Shown by result version 1 (consultant version): Consultant set not_implemented. "
        "No evidence at the time of the review."
    )
    assert [gap.remediation_needs_review for gap in gap_list.gaps] == [False, False]
    # A partially implemented control gets the steps that start from what already exists.
    assert review.how_to == list(REMEDIATION_TEMPLATES["PR.AA-05"].partial_how_to)
    # The recommendation does not change the classification or the order.
    assert codes(gap_list) == ["PR.AA-03", "PR.AA-05"]
    assert by_code["PR.AA-03"].priority == CONTROL_RULES["PR.AA-03"].priority


def test_a_gap_without_a_template_or_a_classification_has_no_recommendation(monkeypatch):
    monkeypatch.delitem(REMEDIATION_TEMPLATES, "PR.AA-05")
    monkeypatch.delitem(CONTROL_RULES, "PR.AA-01")
    data = report_input(
        **{
            "PR.AA-01": [consultant_version("not_implemented")],
            "PR.AA-03": [consultant_version("not_implemented")],
            "PR.AA-05": [consultant_version("not_implemented")],
        }
    )

    gap_list = build_gap_list(data, NOW)

    by_code = {gap.control_code: gap for gap in gap_list.gaps}
    assert by_code["PR.AA-03"].remediation is not None
    assert by_code["PR.AA-05"].classified is True
    assert by_code["PR.AA-05"].remediation is None
    assert by_code["PR.AA-01"].classified is False
    assert by_code["PR.AA-01"].remediation is None
    assert len(gap_list.gaps) == 3
    # Without a recommendation a person must decide, so both gaps are flagged for human review.
    assert {code: gap.remediation_needs_review for code, gap in by_code.items()} == {
        "PR.AA-01": True,
        "PR.AA-03": False,
        "PR.AA-05": True,
    }


def test_the_justification_cites_the_evidence_the_reviewer_had_but_not_later_files():
    def linked(name, added_after_review):
        return LinkedEvidenceFile(
            id=uuid4(),
            file_name=name,
            file_type="PDF",
            size_bytes=10,
            sha256="a" * 64,
            uploaded_at=NOW,
            linked_at=NOW,
            added_after_review=added_after_review,
        )

    data = report_input(
        **{"PR.AA-03": [consultant_version("not_implemented", explanation="MFA is not enforced")]}
    )
    view = build_report_view(data, NOW)
    view.results[0].linked_evidence = [
        linked("seen-in-review.pdf", False),
        linked("added-later.pdf", True),
    ]

    (gap,) = build_gap_list(data, NOW, view=view).gaps

    # The explanation has no final period in the data; the sentence still ends with exactly one.
    assert gap.remediation.justification.endswith(
        "Shown by result version 1 (consultant version): MFA is not enforced. "
        "Evidence: seen-in-review.pdf."
    )
    assert "added-later.pdf" not in gap.remediation.justification


def test_no_control_in_a_kb_scope_is_still_awaiting_its_rules():
    # AGRC-202 gave every csf-0.3 subcategory a provisional rule and template.
    assert CONTROLS_AWAITING_RULES == frozenset()


def test_every_csf_0_3_gap_is_classified_with_a_recommendation_in_criticality_order():
    # The full 22-subcategory scope with every control not implemented: nothing is left
    # unclassified or without a recommendation, and the order follows priority, then the most
    # severe rated risk, with gaps whose risks Aligo has not rated after the rated ones.
    data = report_input(
        **{code: [consultant_version("not_implemented")] for code in KB_SCOPES["csf-0.3"]}
    )

    gap_list = build_gap_list(data, NOW)

    assert sorted(codes(gap_list)) == sorted(KB_SCOPES["csf-0.3"])
    assert all(gap.classified and gap.remediation is not None for gap in gap_list.gaps)
    assert not any(gap.remediation_needs_review for gap in gap_list.gaps)
    assert codes(gap_list)[0] == "PR.DS-11"  # the only Critical control
    rank = {"Extreme": 0, "High": 1, "Medium": 2, "Low": 3}
    keys = [
        (
            ["Critical", "High", "Medium", "Low"].index(gap.priority),
            min((rank[risk.severity] for risk in gap.risks if risk.severity), default=4),
            gap.control_code,
        )
        for gap in gap_list.gaps
    ]
    assert keys == sorted(keys)
    high = [gap.control_code for gap in gap_list.gaps if gap.priority == "High"]
    assert high[-2:] == ["GV.PO-01", "ID.AM-02"]
