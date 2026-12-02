"""The assessment scope matches each knowledge-base version and the official CSF 2.0 wording
(AGRC-73, AGRC-63, AGRC-172)."""

import re

import pytest

from app.db.models import CSF_CODE_REGEX
from app.schemas.assessments import DEFAULT_KB_VERSION
from app.services.assessment_scope import (
    CONTROLS_AWAITING_RULES,
    CONTROLS_AWAITING_TERMS,
    CSF_CATEGORIES,
    CSF_FUNCTIONS,
    CSF_SUBCATEGORY_TITLES,
    KB_SCOPES,
    controls_for_kb_version,
    group_controls_by_domain,
)
from app.services.framework_catalog import load_csf_core
from app.services.knowledge_bases import KB_FILES, load_knowledge_base

FRAMEWORK_ORDER = [element.code for element in load_csf_core() if element.level == "subcategory"]


def test_default_kb_version_has_a_scope_and_a_question_file():
    assert DEFAULT_KB_VERSION in KB_SCOPES
    assert DEFAULT_KB_VERSION in KB_FILES


def test_every_kb_version_has_both_a_scope_and_a_question_file():
    assert list(KB_SCOPES) == list(KB_FILES)


@pytest.mark.parametrize("kb_version", list(KB_SCOPES))
def test_each_scope_matches_the_mappings_of_its_questions(kb_version):
    assert set(KB_SCOPES[kb_version]) == load_knowledge_base(kb_version).subcategory_codes()


def test_titles_are_the_official_csf_wording():
    # Checked against NIST CSWP 29 itself, independently of the catalog file they are read from.
    assert CSF_SUBCATEGORY_TITLES["PR.AA-01"] == (
        "Identities and credentials for authorized users, services, and hardware are managed by the organization"
    )
    assert CSF_SUBCATEGORY_TITLES["PR.AA-03"] == "Users, services, and hardware are authenticated"
    assert CSF_SUBCATEGORY_TITLES["PR.AA-05"] == (
        "Access permissions, entitlements, and authorizations are defined in a policy, managed, enforced, "
        "and reviewed, and incorporate the principles of least privilege and separation of duties"
    )
    assert CSF_SUBCATEGORY_TITLES["RS.MA-05"] == "The criteria for initiating incident recovery are applied"
    assert CSF_SUBCATEGORY_TITLES["RC.RP-02"] == "Recovery actions are selected, scoped, prioritized, and performed"


def test_titles_have_one_source_the_csf_catalog():
    catalog = {element.code: element.description for element in load_csf_core() if element.level == "subcategory"}

    assert CSF_SUBCATEGORY_TITLES == catalog
    assert len(CSF_SUBCATEGORY_TITLES) == 106


def test_every_scope_code_has_a_title_and_a_valid_format():
    for codes in KB_SCOPES.values():
        assert len(codes) == len(set(codes))
        for code in codes:
            assert re.fullmatch(CSF_CODE_REGEX, code)
            assert code in CSF_SUBCATEGORY_TITLES


def test_every_scope_is_in_framework_order():
    for codes in KB_SCOPES.values():
        assert list(codes) == sorted(codes, key=FRAMEWORK_ORDER.index)


def test_csf_0_3_is_the_22_subcategory_scope_across_all_six_functions():
    scope = KB_SCOPES["csf-0.3"]

    assert len(scope) == 22
    assert {code.split(".")[0] for code in scope} == set(CSF_FUNCTIONS)
    # The focus categories in the decisions form (Q1), plus RC.RP proposed for Recover (Q2).
    assert {code.split("-")[0] for code in scope} == {
        "GV.PO", "ID.AM", "PR.AA", "PR.DS", "DE.CM", "RS.MA", "RC.RP",
    }
    # The demo controls stay in scope, so demo results and per-control rules still apply.
    assert set(KB_SCOPES["demo-0.2"]) <= set(scope)


def test_controls_awaiting_rules_or_terms_are_in_scope():
    in_scope = {code for codes in KB_SCOPES.values() for code in codes}

    assert CONTROLS_AWAITING_RULES <= in_scope
    assert CONTROLS_AWAITING_TERMS <= in_scope
    # The demo controls already have every per-control entry.
    assert not set(KB_SCOPES["demo-0.2"]) & (CONTROLS_AWAITING_RULES | CONTROLS_AWAITING_TERMS)


def test_controls_for_kb_version_returns_codes_with_titles_in_order():
    assert controls_for_kb_version("demo-0.2") == [
        ("PR.AA-01", CSF_SUBCATEGORY_TITLES["PR.AA-01"]),
        ("PR.AA-03", CSF_SUBCATEGORY_TITLES["PR.AA-03"]),
        ("PR.AA-05", CSF_SUBCATEGORY_TITLES["PR.AA-05"]),
    ]
    assert controls_for_kb_version("csf-0.3") == [
        (code, CSF_SUBCATEGORY_TITLES[code]) for code in KB_SCOPES["csf-0.3"]
    ]


def test_csf_0_3_scope_groups_into_all_six_functions_and_seven_categories():
    functions = group_controls_by_domain(controls_for_kb_version("csf-0.3"))

    assert [function["code"] for function in functions] == ["GV", "ID", "PR", "DE", "RS", "RC"]
    assert [category["code"] for function in functions for category in function["categories"]] == [
        "GV.PO", "ID.AM", "PR.AA", "PR.DS", "DE.CM", "RS.MA", "RC.RP",
    ]
    controls = [control for function in functions for category in function["categories"] for control in category["controls"]]
    assert [control["code"] for control in controls] == list(KB_SCOPES["csf-0.3"])


def test_catalog_has_the_six_functions_and_22_categories_of_csf_2_0():
    assert list(CSF_FUNCTIONS) == ["GV", "ID", "PR", "DE", "RS", "RC"]
    assert len(CSF_CATEGORIES) == 22
    assert CSF_CATEGORIES["PR.AA"] == "Identity Management, Authentication, and Access Control"
    for category_code in CSF_CATEGORIES:
        assert category_code.split(".")[0] in CSF_FUNCTIONS


def test_demo_scope_groups_into_protect_and_identity_management():
    assert group_controls_by_domain(controls_for_kb_version("demo-0.2")) == [
        {
            "code": "PR",
            "name": "Protect",
            "categories": [
                {
                    "code": "PR.AA",
                    "name": "Identity Management, Authentication, and Access Control",
                    "controls": [
                        {"code": code, "title": title}
                        for code, title in controls_for_kb_version("demo-0.2")
                    ],
                }
            ],
        }
    ]


def test_grouping_follows_framework_order_and_skips_empty_domains():
    controls = [
        ("DE.CM-01", "Networks are monitored"),
        ("PR.DS-01", "Data at rest is protected"),
        ("GV.PO-01", "Policy is established"),
        ("PR.AA-03", "Users are authenticated"),
    ]

    functions = group_controls_by_domain(controls)

    assert [function["code"] for function in functions] == ["GV", "PR", "DE"]
    assert [category["code"] for category in functions[1]["categories"]] == ["PR.AA", "PR.DS"]


def test_unknown_category_keeps_its_code_without_an_invented_name():
    functions = group_controls_by_domain([("PR.ZZ-01", "Not a CSF 2.0 category")])

    assert functions[0]["categories"] == [
        {"code": "PR.ZZ", "name": None, "controls": [{"code": "PR.ZZ-01", "title": "Not a CSF 2.0 category"}]}
    ]


def test_no_controls_gives_no_domains():
    assert group_controls_by_domain([]) == []
