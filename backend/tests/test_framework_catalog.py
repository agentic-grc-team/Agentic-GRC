"""AGRC-173: the NIST CSF 2.0 Core catalog file (no database needed)."""

from collections import Counter

from app.services.assessment_scope import (
    CSF_CATEGORIES,
    CSF_FUNCTIONS,
    CSF_SUBCATEGORY_TITLES,
    KB_SCOPES,
)
from app.services.framework_catalog import csf_subcategory_titles, load_csf_core


def by_level(level):
    return [element for element in load_csf_core() if element.level == level]


def test_core_has_the_106_official_subcategories_per_function():
    subcategories = by_level("subcategory")
    assert len(subcategories) == 106
    assert Counter(element.code[:2] for element in subcategories) == {
        "GV": 31,
        "ID": 21,
        "PR": 22,
        "DE": 11,
        "RS": 13,
        "RC": 8,
    }


def test_core_has_the_six_functions_and_twenty_two_categories():
    assert [element.code for element in by_level("function")] == list(CSF_FUNCTIONS)
    assert {element.code for element in by_level("category")} == set(CSF_CATEGORIES)


def test_function_and_category_names_match_the_assessment_scope():
    for element in by_level("function"):
        assert element.name == CSF_FUNCTIONS[element.code]
    for element in by_level("category"):
        assert element.name == CSF_CATEGORIES[element.code]


def test_codes_are_unique_and_follow_the_framework_order():
    elements = load_csf_core()
    codes = [element.code for element in elements]
    assert len(codes) == len(set(codes))
    assert [element.sort_order for element in elements] == list(range(1, len(elements) + 1))


def test_hierarchy_is_complete():
    codes = {element.code for element in load_csf_core()}
    for element in load_csf_core():
        if element.level == "function":
            assert element.parent_code is None
        elif element.level == "category":
            assert element.parent_code == element.code[:2]
        else:
            assert element.parent_code == element.code.split("-")[0]
        if element.parent_code is not None:
            assert element.parent_code in codes


def test_no_csf_1_1_or_extension_rows():
    codes = {element.code for element in load_csf_core()}
    assert not {code for code in codes if code.startswith("PR.IP") or code.startswith("EX.")}


def test_every_outcome_has_a_description_without_extra_whitespace():
    for element in load_csf_core():
        assert element.description
        assert element.description == " ".join(element.description.split())


def test_wording_matches_the_titles_already_in_the_assessment_scope():
    titles = csf_subcategory_titles()
    for code, title in CSF_SUBCATEGORY_TITLES.items():
        assert titles[code] == title


def test_every_subcategory_in_a_kb_scope_exists_in_the_core():
    titles = csf_subcategory_titles()
    for codes in KB_SCOPES.values():
        assert set(codes) <= set(titles)
