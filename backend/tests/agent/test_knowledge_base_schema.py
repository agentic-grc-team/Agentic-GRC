"""Validation of a knowledge-base file: structure, mappings and their confirmation (AGRC-172)."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.agent.schemas import CSF_SUBCATEGORY_CODE, ControlMapping, KnowledgeBase
from app.db.models import CSF_CODE_REGEX


def mapping(code="PR.AA-03", **changes):
    return {"node_code": code, "justification": "Because.", "confidence": 0.8, **changes}


def question(code="Q1", module="Access", mappings=None):
    return {
        "code": code,
        "module": module,
        "text": f"Question {code}?",
        "intent": "Find out.",
        "detail_needed": "Which systems.",
        "clarification": "Explained.",
        "mappings": mappings if mappings is not None else [mapping()],
    }


def kb(**changes):
    return {"kb_version": "test-0.1", "questions": [question()], **changes}


def test_a_minimal_knowledge_base_is_valid_and_provisional():
    knowledge_base = KnowledgeBase.model_validate(kb())

    assert knowledge_base.is_provisional is True
    assert knowledge_base.questions[0].mappings[0].confirmation == "provisional"
    assert knowledge_base.subcategory_codes() == {"PR.AA-03"}


@pytest.mark.parametrize("code", ["PR.AA-3", "pr.aa-03", "PR.IP-10x", "XX.AA-01", "PR.AA"])
def test_a_mapping_must_name_a_csf_subcategory_code(code):
    with pytest.raises(ValidationError, match="is not a NIST CSF 2.0 subcategory code"):
        ControlMapping.model_validate(mapping(code))


def test_mappings_accept_the_same_codes_as_the_assessment_controls_table():
    assert CSF_SUBCATEGORY_CODE.pattern == CSF_CODE_REGEX


def test_a_mapping_needs_a_justification():
    with pytest.raises(ValidationError, match="Every mapping needs a justification"):
        ControlMapping.model_validate(mapping(justification="   "))


@pytest.mark.parametrize("confidence", [-0.1, 1.1])
def test_mapping_confidence_is_between_0_and_1(confidence):
    with pytest.raises(ValidationError):
        ControlMapping.model_validate(mapping(confidence=confidence))


def test_a_client_confirmed_mapping_records_when_it_was_confirmed():
    confirmed = ControlMapping.model_validate(mapping(confirmation="client_confirmed", confirmed_on="2026-12-08"))
    assert confirmed.confirmed_on == date(2026, 12, 8)

    with pytest.raises(ValidationError, match="needs confirmed_on"):
        ControlMapping.model_validate(mapping(confirmation="client_confirmed"))
    with pytest.raises(ValidationError, match="cannot have confirmed_on"):
        ControlMapping.model_validate(mapping(confirmed_on="2026-12-08"))
    with pytest.raises(ValidationError):
        ControlMapping.model_validate(mapping(confirmation="approved"))


def test_a_question_needs_at_least_one_mapping_and_no_repeated_one():
    with pytest.raises(ValidationError):
        KnowledgeBase.model_validate(kb(questions=[question(mappings=[])]))
    with pytest.raises(ValidationError, match="maps to the same subcategory more than once"):
        KnowledgeBase.model_validate(kb(questions=[question(mappings=[mapping(), mapping()])]))


def test_a_question_can_map_to_several_subcategories_and_share_them_with_other_questions():
    knowledge_base = KnowledgeBase.model_validate(
        kb(questions=[question("Q1", mappings=[mapping("PR.AA-03"), mapping("PR.AA-05")]), question("Q2")])
    )

    assert knowledge_base.subcategory_codes() == {"PR.AA-03", "PR.AA-05"}


def test_question_codes_are_unique():
    with pytest.raises(ValidationError, match="Question codes must be unique: Q1"):
        KnowledgeBase.model_validate(kb(questions=[question("Q1"), question("Q1")]))


def test_a_knowledge_base_needs_questions():
    with pytest.raises(ValidationError):
        KnowledgeBase.model_validate(kb(questions=[]))


def test_declared_modules_and_the_modules_of_the_questions_must_match():
    modules = [{"name": "Access", "block": "A"}]
    assert KnowledgeBase.model_validate(kb(modules=modules)).modules[0].block == "A"

    with pytest.raises(ValidationError, match="not declared: Cloud Security"):
        KnowledgeBase.model_validate(kb(modules=modules, questions=[question(module="Cloud Security")]))
    with pytest.raises(ValidationError, match="Declared modules without questions: Privacy"):
        KnowledgeBase.model_validate(kb(modules=[*modules, {"name": "Privacy", "block": "C"}]))
    with pytest.raises(ValidationError, match="Module names must be unique"):
        KnowledgeBase.model_validate(kb(modules=[*modules, *modules]))
    with pytest.raises(ValidationError):
        KnowledgeBase.model_validate(kb(modules=[{"name": "Access", "block": "G"}]))


def test_a_knowledge_base_is_final_only_when_every_mapping_is_client_confirmed():
    confirmed = mapping(confirmation="client_confirmed", confirmed_on="2026-12-08")
    final = KnowledgeBase.model_validate(kb(is_provisional=False, questions=[question(mappings=[confirmed])]))
    assert final.is_provisional is False

    with pytest.raises(ValidationError, match="cannot contain provisional mappings: Q1 -> PR.AA-03"):
        KnowledgeBase.model_validate(kb(is_provisional=False))
