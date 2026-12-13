"""Live AGRC-251: unresolved answers are not absence evidence; target actual gaps."""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.cynomi_export import (
    _FinalVersion,
    _evidence,
    _finding,
    _stated_absence,
)
from app.services.gaps import build_gap_list
from app.services.knowledge_bases import load_knowledge_base
from app.services.remediation import recommend_remediation
from app.services.risk_classification import apply_aligo_conditions, classify_gap
from tests.test_gaps import NOW, agent_version, report_input
from app.services.reports.builder import build_report_view


ANSWERS = {
    "IAM-01": "implemented",
    "PWD-01": "partially_implemented",
    "RAC-01": "partially_implemented",
}


def final_trace(output, sources=None):
    return _FinalVersion(
        row=SimpleNamespace(),
        agent_trace=SimpleNamespace(
            output=output,
            sources=sources or [{"type": "interview_turn", "ref": "turn:uncertain"}],
        ),
        agent_requires_human_review=True,
    )


@pytest.mark.parametrize(
    "statuses",
    [
        ["not_assessed", "not_implemented"],
        ["not_implemented", "not_implemented"],
    ],
)
def test_combined_sources_without_question_attribution_never_prove_absence(statuses):
    final = final_trace(
        {
            "status": "not_implemented",
            "combined_from": [
                {"question_code": code, "status": status}
                for code, status in zip(["ISM-02", "ISM-03"], statuses)
            ],
        }
    )
    assert _stated_absence(final) is None
    question = next(
        q for q in load_knowledge_base("csf-0.3").questions if q.code == "ISM-02"
    )
    result = SimpleNamespace(
        control_status="not_implemented", linked_evidence=[], basis="consultant_version"
    )
    assert _evidence(result, final, question, False) == []


def test_single_question_explicit_absence_keeps_its_interview_reference():
    assert (
        _stated_absence(
            final_trace({"status": "not_implemented", "question_code": "ISM-02"})
        )
        == "turn:uncertain"
    )
    assert _stated_absence(final_trace({"status": "not_assessed"})) is None


@pytest.mark.parametrize(
    "staff", ["implemented", "partially_implemented", "not_implemented"]
)
def test_password_gap_with_admin_mfa_does_not_recommend_admin_mfa(staff):
    answers = {**ANSWERS, "RAC-01": staff}
    gap = apply_aligo_conditions(
        classify_gap("PR.AA-03", "partially_implemented"), answers
    )
    recommendation = recommend_remediation(gap, answers)
    assert recommendation.priority == "High"
    assert recommendation.risks == gap.risks
    assert "password standards" in recommendation.task
    assert "administrator accounts" not in recommendation.task
    assert ("staff MFA" in recommendation.task) == (staff != "implemented")


def test_report_and_cynomi_use_the_same_mixed_gap_recommendation():
    data = report_input(
        **{"PR.AA-03": [agent_version("partially_implemented", "accepted")]}
    )
    data.question_statuses = {"PR.AA-03": ANSWERS}
    data.controls[0].versions[0].confidence = 0.95
    gap = build_gap_list(data, NOW).gaps[0]
    result = build_report_view(data, NOW).results[0]
    final = final_trace({"status": "partially_implemented"})
    finding = _finding(
        result,
        final,
        data.controls[0].versions,
        {q.code: q for q in load_knowledge_base("csf-0.3").questions},
        set(),
        None,
        uuid4(),
        question_statuses=ANSWERS,
    )
    assert gap.priority == finding["priority"] == "High"
    assert gap.remediation.task == finding["remediation"]["task"]
    assert list(gap.remediation.how_to) == finding["remediation"]["how_to"]
    assert "password" in gap.remediation.task.lower()
    assert "staff MFA" in gap.remediation.task


@pytest.mark.parametrize(
    "admin", [None, "not_assessed", "partially_implemented", "not_implemented"]
)
def test_uncertain_or_missing_admin_mfa_preserves_conservative_template(admin):
    gap = classify_gap("PR.AA-03", "partially_implemented")
    answers = {**ANSWERS, "IAM-01": admin}
    assert "administrator accounts" in recommend_remediation(gap, answers).task


def test_verified_administrator_file_does_not_become_password_policy_evidence():
    from app.schemas.report import LinkedEvidenceFile

    data = report_input(
        **{"PR.AA-03": [agent_version("partially_implemented", "accepted")]}
    )
    data.controls[0].versions[0].confidence = 0.95
    result = build_report_view(data, NOW).results[0]
    result.linked_evidence = [
        LinkedEvidenceFile(
            id=uuid4(),
            file_name="synthetic-admin-mfa.txt",
            file_type="TXT",
            sha256="a" * 64,
            size_bytes=100,
            uploaded_at=NOW,
            linked_at=NOW,
            added_after_review=False,
            verification="verified",
            verified_at=NOW,
        )
    ]
    finding = _finding(
        result,
        final_trace({"status": "partially_implemented"}),
        data.controls[0].versions,
        {q.code: q for q in load_knowledge_base("csf-0.3").questions},
        set(),
        None,
        uuid4(),
        question_statuses=ANSWERS,
    )
    evidence = finding["evidence"][0]
    assert evidence["state"] == "provided_sufficient"
    assert "MFA" in evidence["requirement"]
    assert "Password policy" not in evidence["requirement"]
