"""Knowledge-base versions and the csf-0.3 question set (AGRC-172). No database needed."""

from collections import Counter
from pathlib import Path

import pytest
import yaml

from app.services import knowledge_bases
from app.services.assessment_scope import KB_SCOPES
from app.services.knowledge_bases import (
    KB_FILES,
    InvalidKnowledgeBase,
    UnknownKnowledgeBaseVersion,
    knowledge_base_summaries,
    load_knowledge_base,
)

# Aligo's topical modules by audience block (handover, 02_assessment_process/assessment_process.md).
ALIGO_BLOCKS = {
    "A": ["Access", "Active Directory", "Passwords and Secrets", "Remote Access",
          "Endpoints and Mobile Devices", "Email and Messages", "Domain and DNS"],
    "B": ["Cloud Security", "Hosted Server", "Hosted Network", "On-Premises Server", "On-Premises Network",
          "Website and Web Application", "Change and Configuration Management"],
    "C": ["Logging and Monitoring", "Incident Response", "Threat Intelligence", "Vulnerability Management",
          "Data Protection", "Privacy"],
    "D": ["Information Security Management", "Risk Management", "Compliance and Auditing", "Business Continuity",
          "Operations and Maintenance", "Third-Party Management", "Card Payments"],
    "E": ["Human Resources", "Awareness", "Asset Management", "Physical Infrastructure", "Environmental Control"],
    "F": ["Software Development", "System Development", "AI Governance and Development", "Generative AI"],
}

CSF_0_3 = load_knowledge_base("csf-0.3")
DEMO = load_knowledge_base("demo-0.2")


# --- Versions -----------------------------------------------------------------------------------


@pytest.mark.parametrize("kb_version", list(KB_FILES))
def test_every_registered_file_loads_as_its_own_version(kb_version):
    assert load_knowledge_base(kb_version).kb_version == kb_version


def test_an_unknown_version_is_refused():
    with pytest.raises(UnknownKnowledgeBaseVersion):
        load_knowledge_base("csf-9.9")


def write_kb(path: Path, kb_version: str, code: str = "PR.AA-03") -> Path:
    path.write_text(
        yaml.safe_dump(
            {
                "kb_version": kb_version,
                "questions": [
                    {
                        "code": "Q1",
                        "module": "Access",
                        "text": "Question?",
                        "intent": "Find out.",
                        "detail_needed": "Which systems.",
                        "clarification": "Explained.",
                        "mappings": [{"node_code": code, "justification": "Because.", "confidence": 0.8}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


def test_a_file_registered_for_another_version_is_refused(tmp_path, monkeypatch):
    monkeypatch.setitem(KB_FILES, "csf-0.3", write_kb(tmp_path / "kb.yaml", "csf-0.2"))

    with pytest.raises(InvalidKnowledgeBase, match="declares kb_version 'csf-0.2'"):
        load_knowledge_base("csf-0.3")


@pytest.mark.parametrize("code", ["PR.AA-07", "PR.IP-10", "DE.CM-04"])
def test_a_mapping_to_a_code_outside_the_csf_2_0_catalog_is_refused(tmp_path, monkeypatch, code):
    # The format is valid, but the subcategory does not exist (or was withdrawn) in CSF 2.0.
    monkeypatch.setitem(KB_FILES, "test-0.1", write_kb(tmp_path / "kb.yaml", "test-0.1", code))

    with pytest.raises(InvalidKnowledgeBase, match=f"not NIST CSF 2.0 subcategories: {code}"):
        load_knowledge_base("test-0.1")


def test_the_development_override_only_replaces_its_own_version(tmp_path):
    override = write_kb(tmp_path / "override.yaml", "demo-0.2")

    assert [q.code for q in load_knowledge_base("demo-0.2", override).questions] == ["Q1"]
    # Another version keeps its registered file.
    assert load_knowledge_base("csf-0.3", override).questions == CSF_0_3.questions


def test_the_override_is_checked_against_the_catalog_too(tmp_path):
    override = write_kb(tmp_path / "override.yaml", "demo-0.2", "PR.AA-07")

    with pytest.raises(InvalidKnowledgeBase):
        load_knowledge_base("demo-0.2", override)


def test_summaries_describe_every_version_in_registration_order():
    summaries = knowledge_base_summaries()

    assert [summary.kb_version for summary in summaries] == list(KB_FILES)
    by_version = {summary.kb_version: summary for summary in summaries}
    assert by_version["csf-0.3"].title == "NIST CSF 2.0 MVP scope"
    assert by_version["csf-0.3"].control_count == 22
    assert by_version["csf-0.3"].question_count == len(CSF_0_3.questions)
    assert by_version["csf-0.3"].is_provisional is True
    assert by_version["demo-0.2"].control_count == 3


def test_every_question_file_is_in_the_data_folder():
    for path in KB_FILES.values():
        assert path.parent == knowledge_bases.KB_DATA_DIR
        assert path.is_file()


# --- csf-0.3 follows Aligo's methodology --------------------------------------------------------


def test_csf_0_3_uses_aligo_modules_in_their_blocks():
    block_of = {module: block for block, modules in ALIGO_BLOCKS.items() for module in modules}

    for module in CSF_0_3.modules:
        assert module.name in block_of, module.name
        assert module.block == block_of[module.name], module.name


def test_csf_0_3_asks_its_questions_module_by_module_in_block_order():
    order = [module.name for module in CSF_0_3.modules]
    blocks = [module.block for module in CSF_0_3.modules]

    assert blocks == sorted(blocks)
    asked = [order.index(question.module) for question in CSF_0_3.questions]
    assert asked == sorted(asked)


def test_csf_0_3_questions_are_closed_questions_with_what_the_agent_needs():
    for question in CSF_0_3.questions:
        assert question.text.endswith("?"), question.code
        assert question.intent and question.detail_needed and question.clarification, question.code
        assert question.evidence_examples, question.code


@pytest.mark.parametrize("kb_version", list(KB_FILES))
def test_each_question_is_recognised_by_the_end_of_the_turn_that_asks_it(kb_version):
    # The answer proposals find which YAML question an agent turn asked by the end of the turn's
    # text (answer_proposals.py), so no question text may be the same as, or end with, another one.
    questions = load_knowledge_base(kb_version).questions
    for question in questions:
        assert [other.code for other in questions if question.text.endswith(other.text)] == [question.code]


def test_csf_0_3_new_questions_are_coded_by_module():
    prefixes = {}
    for question in CSF_0_3.questions:
        if question.code.startswith("IAM-"):
            continue
        prefixes.setdefault(question.code.split("-")[0], set()).add(question.module)
    assert all(len(modules) == 1 for modules in prefixes.values()), prefixes


def test_csf_0_3_keeps_the_demo_questions_with_their_codes_and_wording():
    for demo_question in DEMO.questions:
        question = CSF_0_3.get(demo_question.code)
        assert question.text == demo_question.text
        assert question.intent == demo_question.intent
        assert question.detail_needed == demo_question.detail_needed
        assert question.clarification == demo_question.clarification
        assert question.evidence_examples == demo_question.evidence_examples
        # The demo mapping is still there; csf-0.3 may add more.
        assert {m.node_code for m in demo_question.mappings} <= {m.node_code for m in question.mappings}


def test_csf_0_3_covers_every_subcategory_in_scope():
    covered = Counter(mapping.node_code for question in CSF_0_3.questions for mapping in question.mappings)

    assert set(covered) == set(KB_SCOPES["csf-0.3"])


def test_csf_0_3_mappings_are_many_to_many():
    covered = Counter(mapping.node_code for question in CSF_0_3.questions for mapping in question.mappings)

    assert any(len(question.mappings) > 1 for question in CSF_0_3.questions)
    assert any(count > 1 for count in covered.values())


def test_csf_0_3_every_subcategory_has_a_strong_mapping():
    # Each subcategory has at least one question that assesses it directly, not only side mappings.
    strongest = {}
    for question in CSF_0_3.questions:
        for mapping in question.mappings:
            strongest[mapping.node_code] = max(strongest.get(mapping.node_code, 0), mapping.confidence)

    assert min(strongest.values()) >= 0.75


def test_csf_0_3_mappings_are_all_provisional_until_aligo_confirms_them():
    assert CSF_0_3.is_provisional is True
    for question in CSF_0_3.questions:
        for mapping in question.mappings:
            assert mapping.confirmation == "provisional", (question.code, mapping.node_code)
            assert mapping.confirmed_on is None
            assert mapping.confidence >= 0.6, (question.code, mapping.node_code)


def test_csf_0_3_is_in_english():
    assert CSF_0_3.language_code == "en"
