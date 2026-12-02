"""Exercise the additive catalog migration without touching the application database."""

from importlib import import_module

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

migration = import_module("migrations.versions.20261202_agrc258_organization_catalogs")


@pytest.fixture
def catalog_db():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys = ON")
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS public")
        for name in ("industry_sectors", "organization_sizes"):
            connection.exec_driver_sql(
                f"CREATE TABLE public.{name} (code TEXT PRIMARY KEY, label TEXT NOT NULL)"
            )
        connection.exec_driver_sql(
            "CREATE TABLE public.organizations ("
            "sector_code TEXT NOT NULL REFERENCES industry_sectors(code), "
            "size_code TEXT NOT NULL REFERENCES organization_sizes(code))"
        )
        connection.exec_driver_sql(
            "INSERT INTO public.industry_sectors VALUES ('other', 'Other / not specified')"
        )
        connection.exec_driver_sql(
            "INSERT INTO public.organization_sizes VALUES ('unknown', 'Not specified')"
        )
        with Operations.context(MigrationContext.configure(connection)):
            yield connection
    engine.dispose()


def _rows(connection, name):
    return dict(connection.exec_driver_sql(f"SELECT code, label FROM public.{name}").all())


def test_fresh_catalogs_receive_all_baseline_options(catalog_db):
    migration.upgrade()
    assert _rows(catalog_db, "industry_sectors") == {
        "other": "Other / not specified", **dict(migration.SECTORS),
    }
    assert _rows(catalog_db, "organization_sizes") == {
        "unknown": "Not specified", **dict(migration.SIZES),
    }


def test_existing_codes_and_equivalent_labels_are_preserved(catalog_db):
    catalog_db.exec_driver_sql(
        "INSERT INTO public.industry_sectors VALUES ('legacy-health', ' Healthcare '), "
        "('education', 'Existing education label'), ('custom', 'Custom sector')"
    )
    catalog_db.exec_driver_sql(
        "INSERT INTO public.organization_sizes VALUES ('legacy-small', 'SMALL (10–49 EMPLOYEES)')"
    )
    migration.upgrade()
    sectors = _rows(catalog_db, "industry_sectors")
    sizes = _rows(catalog_db, "organization_sizes")
    assert sectors["legacy-health"] == " Healthcare "
    assert "healthcare" not in sectors
    assert sectors["education"] == "Existing education label"
    assert sectors["custom"] == "Custom sector"
    assert sizes["legacy-small"] == "SMALL (10–49 EMPLOYEES)"
    assert "small" not in sizes


def test_repeat_upgrade_is_idempotent(catalog_db):
    migration.upgrade()
    sectors = _rows(catalog_db, "industry_sectors")
    sizes = _rows(catalog_db, "organization_sizes")
    migration.upgrade()
    assert _rows(catalog_db, "industry_sectors") == sectors
    assert _rows(catalog_db, "organization_sizes") == sizes


def test_downgrade_removes_only_unused_matching_seed_options(catalog_db):
    catalog_db.exec_driver_sql(
        "INSERT INTO public.industry_sectors VALUES ('education', 'Custom education label')"
    )
    migration.upgrade()
    catalog_db.exec_driver_sql(
        "INSERT INTO public.organizations VALUES ('healthcare', 'small')"
    )
    migration.downgrade()
    assert _rows(catalog_db, "industry_sectors") == {
        "other": "Other / not specified",
        "education": "Custom education label",
        "healthcare": "Healthcare",
    }
    assert _rows(catalog_db, "organization_sizes") == {
        "unknown": "Not specified",
        "small": "Small (10–49 employees)",
    }
    assert catalog_db.exec_driver_sql("SELECT * FROM public.organizations").all() == [
        ("healthcare", "small")
    ]
    migration.upgrade()
    assert set(_rows(catalog_db, "industry_sectors")) == {"other", *dict(migration.SECTORS)}
    assert set(_rows(catalog_db, "organization_sizes")) == {"unknown", *dict(migration.SIZES)}
