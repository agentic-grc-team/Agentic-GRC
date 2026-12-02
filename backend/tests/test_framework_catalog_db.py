"""AGRC-173: importing the NIST CSF 2.0 Core into framework_elements (real PostgreSQL)."""

from collections import Counter

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.db.models import Framework, FrameworkElement, FrameworkVersion
from app.services.framework_catalog import (
    CSF_FRAMEWORK_CODE,
    CSF_FRAMEWORK_VERSION,
    csf_subcategory_titles,
    import_csf_core,
    load_csf_core,
    subcategory_titles_from_db,
)
from tests.test_report_db_source import db


def csf_version(db):
    return db.scalar(
        select(FrameworkVersion)
        .join(Framework, Framework.id == FrameworkVersion.framework_id)
        .where(Framework.code == CSF_FRAMEWORK_CODE, FrameworkVersion.version == CSF_FRAMEWORK_VERSION)
    )


def element_count(db, version_id):
    return db.scalar(
        select(func.count()).select_from(FrameworkElement).where(FrameworkElement.framework_version_id == version_id)
    )


def test_import_loads_every_outcome_under_nist_csf_2_0(db):
    import_csf_core(db)

    version = csf_version(db)
    assert version is not None
    assert element_count(db, version.id) == len(load_csf_core()) == 134
    levels = Counter(
        db.scalars(select(FrameworkElement.level).where(FrameworkElement.framework_version_id == version.id))
    )
    assert levels == {"function": 6, "category": 22, "subcategory": 106}


def test_repeated_imports_do_not_create_duplicates(db):
    import_csf_core(db)
    version = csf_version(db)
    first_count = element_count(db, version.id)

    result = import_csf_core(db)

    assert result.created == 0
    assert result.updated == 0
    assert result.unchanged == first_count
    assert element_count(db, version.id) == first_count
    assert db.scalar(select(func.count()).select_from(Framework).where(Framework.code == CSF_FRAMEWORK_CODE)) == 1


def test_import_restores_changed_wording(db):
    import_csf_core(db)
    version = csf_version(db)
    row = db.scalar(
        select(FrameworkElement).where(
            FrameworkElement.framework_version_id == version.id, FrameworkElement.code == "PR.AA-01"
        )
    )
    row.description = "Edited by hand"
    db.flush()

    result = import_csf_core(db)

    assert result.updated == 1
    assert row.description == csf_subcategory_titles()["PR.AA-01"]


def test_titles_from_the_database_match_the_file(db):
    import_csf_core(db)
    assert subcategory_titles_from_db(db) == csf_subcategory_titles()


def test_code_is_unique_within_a_framework_version(db):
    import_csf_core(db)
    version = csf_version(db)
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(
                FrameworkElement(
                    framework_version_id=version.id,
                    code="GV",
                    level="function",
                    name="Govern",
                    description="Duplicate",
                    sort_order=999,
                )
            )
            db.flush()


def test_framework_elements_have_row_level_security_enabled(db):
    enabled = db.scalar(text("SELECT relrowsecurity FROM pg_class WHERE oid = 'public.framework_elements'::regclass"))
    assert enabled is True
