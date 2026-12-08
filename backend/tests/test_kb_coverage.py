"""Questionnaire coverage and traceability against Aligo's methodology (AGRC-181). No database needed."""

from pathlib import Path

import pytest

from app.agent.schemas import KnowledgeBase
from app.services import kb_coverage
from app.services.assessment_scope import KB_SCOPES
from app.services.kb_coverage import (
    CHECKS,
    DIRECT_CONFIDENCE,
    GENERATED_END,
    GENERATED_START,
    coverage_report,
    generated_part,
    render_markdown,
    replace_generated_part,
)
from app.services.knowledge_bases import KB_FILES, load_knowledge_base
from scripts.kb_coverage_report import main

COVERAGE_DOC = Path(__file__).resolve().parents[2] / "docs" / "knowledge-base" / "csf-0.3-coverage.md"


def mapping(code="PR.AA-03", confidence=0.8, justification="Second factor at sign-in (PR.AA-03 Ex1)."):
    return {"node_code": code, "justification": justification, "confidence": confidence}


def question(code, mappings, text=None, module="Access"):
    return {
        "code": code,
        "module": module,
        "text": text or f"Is practice {code} in place?",
        "intent": "Find out.",
        "detail_needed": "Which systems.",
        "clarification": "Explained.",
        "mappings": mappings,
    }


def report_for(questions, scope):
    knowledge_base = KnowledgeBase.model_validate({"kb_version": "test-0.1", "questions": questions})
    return coverage_report(knowledge_base, scope)


def subjects(report, check):
    return [finding.subject for finding in report.findings if finding.check == check]


# --- The registered question files --------------------------------------------------------------


@pytest.mark.parametrize("kb_version", list(KB_FILES))
def test_every_registered_version_assesses_its_whole_scope_without_errors(kb_version):
    report = coverage_report(load_knowledge_base(kb_version))

    assert report.errors == ()
    assert [s.code for s in report.subcategories] == list(KB_SCOPES[kb_version])
    assert all(s.direct for s in report.subcategories)


def test_csf_0_3_coverage_in_numbers():
    report = coverage_report(load_knowledge_base("csf-0.3"))

    assert report.question_count == 35
    assert len(report.modules) == 16
    assert {block for block, _ in report.modules} == {"A", "B", "C", "D", "E"}
    assert len(report.subcategories) == 22
    assert report.mapping_count == 47
    assert report.confirmed_mapping_count == 0  # every mapping waits for Aligo


def test_both_matrices_trace_every_mapping_exactly_once():
    knowledge_base = load_knowledge_base("csf-0.3")
    report = coverage_report(knowledge_base)
    in_file = sorted((q.code, m.node_code, m.confidence) for q in knowledge_base.questions for m in q.mappings)

    by_subcategory = sorted((q.code, s.code, q.confidence) for s in report.subcategories for q in s.questions)
    by_question = sorted((code, node, confidence) for code, _, mappings in report.questions for node, confidence in mappings)

    assert by_subcategory == in_file
    assert by_question == in_file


# The review findings of csf-0.3, each one reviewed in docs/knowledge-base/csf-0.3-coverage.md
# (section 3). When the question file changes and this test fails, review the new or removed
# finding there and update this list.
REVIEWED_CSF_0_3 = {
    "single_question": ["RS.MA-03", "RS.MA-04", "RS.MA-05", "RC.RP-02"],
    "no_implementation_example": [
        "ISM-03 -> GV.PO-02", "DAT-02 -> ID.AM-05", "IAM-03 -> PR.AA-01",
        "LOG-02 -> DE.CM-01", "LOG-02 -> DE.CM-03", "LOG-02 -> DE.CM-09",
    ],
    "side_mappings_only": ["LOG-02", "DAT-02", "ISM-03", "AST-03"],
    "same_subcategories": [
        "IAM-01, PWD-01, RAC-01", "IAM-02, ADS-01", "IAM-03, HRM-01",
        "END-01, CLD-01", "END-02, EML-02", "EML-01, WEB-01",
    ],
    "compound_question": ["EML-01", "EML-02", "CLD-01", "DAT-02", "ISM-03", "BCM-03", "BCM-04"],
}


def test_csf_0_3_review_findings_are_the_reviewed_ones():
    report = coverage_report(load_knowledge_base("csf-0.3"))
    found = {}
    for finding in report.findings:
        found.setdefault(finding.check, []).append(finding.subject)

    assert found == REVIEWED_CSF_0_3


def test_the_coverage_document_shows_the_current_report():
    # The generated part of the document is the report of the question file as it is now; after a
    # change, run: python scripts/kb_coverage_report.py csf-0.3 --write ../docs/knowledge-base/csf-0.3-coverage.md
    document = COVERAGE_DOC.read_text(encoding="utf-8")

    assert document.count(GENERATED_START) == 1 and document.count(GENERATED_END) == 1
    assert generated_part(document) == render_markdown(coverage_report(load_knowledge_base("csf-0.3")))


# --- Errors: a subcategory in scope that is not assessed properly ------------------------------


def test_a_subcategory_in_scope_without_a_question_is_an_error():
    report = report_for([question("Q1", [mapping("PR.AA-03")])], ("PR.AA-03", "PR.AA-05"))

    assert subjects(report, "not_covered") == ["PR.AA-05"]
    assert [f.severity for f in report.errors] == ["error"]


def test_a_mapping_outside_the_scope_is_an_error():
    report = report_for([question("Q1", [mapping("PR.AA-03"), mapping("PR.AA-05", justification="Ex1.")])], ("PR.AA-03",))

    assert subjects(report, "out_of_scope") == ["PR.AA-05"]


def test_a_subcategory_with_side_mappings_only_is_an_error():
    report = report_for(
        [question("Q1", [mapping("PR.AA-03", 0.9), mapping("PR.AA-05", DIRECT_CONFIDENCE - 0.01, "Ex2.")])],
        ("PR.AA-03", "PR.AA-05"),
    )

    assert subjects(report, "no_direct_mapping") == ["PR.AA-05"]


def test_a_mapping_at_the_threshold_is_direct():
    report = report_for([question("Q1", [mapping("PR.AA-03", DIRECT_CONFIDENCE)])], ("PR.AA-03",))

    assert report.errors == ()
    assert subjects(report, "side_mappings_only") == []


def test_a_justification_that_names_another_subcategory_is_an_error():
    wrong = mapping("PR.AA-05", 0.8, "Separate administrator accounts (PR.AA-03 Ex1).")
    report = report_for([question("Q1", [wrong])], ("PR.AA-05",))

    assert subjects(report, "cites_another_subcategory") == ["Q1 -> PR.AA-05"]
    assert "PR.AA-03" in report.findings[0].detail


def test_a_justification_may_name_its_own_subcategory():
    report = report_for([question("Q1", [mapping("PR.AA-03", 0.8, "As PR.AA-03 Ex1 says.")])], ("PR.AA-03",))

    assert subjects(report, "cites_another_subcategory") == []
    assert subjects(report, "no_implementation_example") == []


# --- Findings to review -------------------------------------------------------------------------


def test_a_subcategory_informed_by_one_question_is_flagged():
    report = report_for(
        [question("Q1", [mapping("PR.AA-03")]), question("Q2", [mapping("PR.AA-05", justification="Ex1.")]),
         question("Q3", [mapping("PR.AA-05", justification="Ex2.")], text="Is a different practice in place?")],
        ("PR.AA-03", "PR.AA-05"),
    )

    assert subjects(report, "single_question") == ["PR.AA-03"]


def test_a_justification_without_an_implementation_example_is_flagged():
    report = report_for([question("Q1", [mapping("PR.AA-03", 0.8, "Because it is about sign-in.")])], ("PR.AA-03",))

    assert subjects(report, "no_implementation_example") == ["Q1 -> PR.AA-03"]
    assert report.errors == ()


def test_a_question_that_assesses_no_subcategory_directly_is_flagged():
    report = report_for(
        [question("Q1", [mapping("PR.AA-03", 0.9)]), question("Q2", [mapping("PR.AA-03", 0.6)])],
        ("PR.AA-03",),
    )

    assert subjects(report, "side_mappings_only") == ["Q2"]


def test_questions_with_the_same_subcategories_are_flagged_together():
    report = report_for(
        [question("Q1", [mapping("PR.AA-03"), mapping("PR.AA-05", justification="Ex1.")]),
         question("Q2", [mapping("PR.AA-05", justification="Ex1."), mapping("PR.AA-03")]),
         question("Q3", [mapping("PR.AA-03")])],
        ("PR.AA-03", "PR.AA-05"),
    )

    assert subjects(report, "same_subcategories") == ["Q1, Q2"]


@pytest.mark.parametrize(
    ("text", "compound"),
    [
        ("Is incoming email filtered, and does someone look at what the filter blocks?", True),
        ("Do staff confirm that they read the policy, and do you check that it is followed?", True),
        ("Is the policy reviewed on a set schedule, and also after important changes?", False),
        ("Does someone approve the request and confirm the person's identity?", False),
        ("Do you keep an inventory of the devices and servers that the organization manages?", False),
    ],
)
def test_two_yes_no_questions_in_one_are_flagged(text, compound):
    report = report_for([question("Q1", [mapping()], text=text)], ("PR.AA-03",))

    assert subjects(report, "compound_question") == (["Q1"] if compound else [])


# --- Order and rendering ------------------------------------------------------------------------


def test_questions_of_a_subcategory_are_strongest_first_and_in_file_order_on_a_tie():
    report = report_for(
        [question("Q1", [mapping("PR.AA-03", 0.8)]), question("Q2", [mapping("PR.AA-03", 0.9)]),
         question("Q3", [mapping("PR.AA-03", 0.8)])],
        ("PR.AA-03",),
    )

    assert [q.code for q in report.subcategories[0].questions] == ["Q2", "Q1", "Q3"]


def test_findings_follow_the_order_of_the_checks():
    report = coverage_report(load_knowledge_base("csf-0.3"))
    order = list(CHECKS)

    positions = [order.index(finding.check) for finding in report.findings]
    assert positions == sorted(positions)


def test_markdown_marks_direct_mappings_and_lists_unused_aligo_modules():
    markdown = render_markdown(coverage_report(load_knowledge_base("csf-0.3")))

    assert "| PR.AA-03 | **IAM-01** (0.90), **RAC-01** (0.85), **PWD-01** (0.75) |" in markdown
    assert "| GV.PO-01 | **ISM-01** (0.90), ISM-03 (0.70) |" in markdown
    assert "| F | Software Development, System Development, AI Governance and Development, Generative AI |" in markdown
    assert "| A | Domain and DNS |" in markdown


def test_a_question_set_without_findings_says_so():
    report = report_for(
        [question("Q1", [mapping("PR.AA-03"), mapping("PR.AA-05", justification="Least privilege (PR.AA-05 Ex1).")]),
         question("Q2", [mapping("PR.AA-03")]),
         question("Q3", [mapping("PR.AA-05", justification="Access reviews (PR.AA-05 Ex2).")])],
        ("PR.AA-03", "PR.AA-05"),
    )

    assert report.findings == ()
    assert render_markdown(report).endswith("### Findings\n\nNone.\n")


def test_the_generated_part_is_replaced_and_read_back():
    document = f"# Title\n\nBefore.\n\n{GENERATED_START}\n\nold\n{GENERATED_END}\n\nAfter.\n"

    updated = replace_generated_part(document, "new table\n")

    assert updated.startswith("# Title\n\nBefore.\n\n") and updated.endswith(f"{GENERATED_END}\n\nAfter.\n")
    assert generated_part(updated) == "new table\n"


# --- The script ---------------------------------------------------------------------------------


def test_the_script_prints_the_report_and_exits_0_without_errors(capsys):
    assert main(["csf-0.3"]) == 0
    assert capsys.readouterr().out == render_markdown(coverage_report(load_knowledge_base("csf-0.3")))


def test_the_script_writes_the_generated_part(tmp_path, capsys):
    document = tmp_path / "coverage.md"
    document.write_text(f"Intro.\n\n{GENERATED_START}\n\nstale\n{GENERATED_END}\n\nReview.\n", encoding="utf-8")

    assert main(["csf-0.3", "--write", str(document)]) == 0
    written = document.read_text(encoding="utf-8")
    assert generated_part(written) == render_markdown(coverage_report(load_knowledge_base("csf-0.3")))
    assert written.startswith("Intro.\n\n") and written.endswith("Review.\n")
    assert "0 errors, 27 findings to review" in capsys.readouterr().out


def test_the_script_exits_1_when_a_subcategory_in_scope_is_not_covered(monkeypatch, capsys):
    monkeypatch.setattr(kb_coverage, "KB_SCOPES", {**KB_SCOPES, "csf-0.3": (*KB_SCOPES["csf-0.3"], "GV.SC-01")})

    assert main(["csf-0.3"]) == 1
    assert "| error | `not_covered` | GV.SC-01 |" in capsys.readouterr().out
