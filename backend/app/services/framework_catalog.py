"""NIST CSF 2.0 Core catalog (AGRC-173).

`app/data/nist_csf_2_0/core.csv` is the canonical list of the 6 functions, 22 categories and 106
subcategories, extracted from NIST's CSF 2.0 Organizational Profile Template (see SOURCE.md there).
`import_csf_core` loads it into `framework_elements` under the NIST CSF 2.0 framework version, so the
database can reference subcategories (for example for maturity results) without copying their text.

The file is also readable without a database (`load_csf_core`, `csf_subcategory_titles`), which keeps
tests and the assessment scope independent of whether the import has run.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Framework, FrameworkElement, FrameworkVersion

CSF_CORE_PATH = Path(__file__).resolve().parent.parent / "data" / "nist_csf_2_0" / "core.csv"

CSF_FRAMEWORK_CODE = "nist-csf"
CSF_FRAMEWORK_NAME = "NIST Cybersecurity Framework"
CSF_FRAMEWORK_VERSION = "2.0"
CSF_SOURCE_URL = "https://www.nist.gov/cyberframework"

LEVELS = ("function", "category", "subcategory")


@dataclass(frozen=True)
class CsfElement:
    code: str
    level: str
    parent_code: str | None
    name: str | None
    description: str
    sort_order: int


@dataclass(frozen=True)
class CsfImportResult:
    created: int
    updated: int
    unchanged: int


@lru_cache(maxsize=1)
def load_csf_core() -> tuple[CsfElement, ...]:
    """Every CSF 2.0 Core outcome in framework order."""
    with CSF_CORE_PATH.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    elements = []
    for row in rows:
        if row["level"] not in LEVELS:
            raise ValueError(f"Unknown CSF level {row['level']!r} for {row['code']}.")
        elements.append(
            CsfElement(
                code=row["code"],
                level=row["level"],
                parent_code=row["parent_code"] or None,
                name=row["name"] or None,
                description=row["description"],
                sort_order=int(row["sort_order"]),
            )
        )
    return tuple(elements)


def csf_subcategory_titles() -> dict[str, str]:
    """Official wording of each subcategory, keyed like `CSF_SUBCATEGORY_TITLES` (e.g. "PR.AA-01")."""
    return {element.code: element.description for element in load_csf_core() if element.level == "subcategory"}


def _framework_version(db: Session) -> FrameworkVersion:
    framework = db.scalar(select(Framework).where(Framework.code == CSF_FRAMEWORK_CODE))
    if framework is None:
        framework = Framework(code=CSF_FRAMEWORK_CODE, name=CSF_FRAMEWORK_NAME)
        db.add(framework)
        db.flush()
    version = db.scalar(
        select(FrameworkVersion).where(
            FrameworkVersion.framework_id == framework.id,
            FrameworkVersion.version == CSF_FRAMEWORK_VERSION,
        )
    )
    if version is None:
        version = FrameworkVersion(
            framework_id=framework.id,
            version=CSF_FRAMEWORK_VERSION,
            source_url=CSF_SOURCE_URL,
        )
        db.add(version)
        db.flush()
    return version


def import_csf_core(db: Session) -> CsfImportResult:
    """Load core.csv into framework_elements. Safe to run repeatedly: it never creates duplicates.

    The caller owns the transaction (commit or roll back).
    """
    version = _framework_version(db)
    existing = {
        element.code: element
        for element in db.scalars(
            select(FrameworkElement).where(FrameworkElement.framework_version_id == version.id)
        )
    }
    created = updated = unchanged = 0
    for item in load_csf_core():
        values = {
            "level": item.level,
            "parent_code": item.parent_code,
            "name": item.name,
            "description": item.description,
            "sort_order": item.sort_order,
        }
        row = existing.get(item.code)
        if row is None:
            db.add(FrameworkElement(framework_version_id=version.id, code=item.code, **values))
            created += 1
        elif any(getattr(row, field) != value for field, value in values.items()):
            for field, value in values.items():
                setattr(row, field, value)
            updated += 1
        else:
            unchanged += 1
    db.flush()
    return CsfImportResult(created=created, updated=updated, unchanged=unchanged)


def subcategory_titles_from_db(db: Session) -> dict[str, str]:
    """Same mapping as `csf_subcategory_titles`, read from the imported NIST CSF 2.0 version."""
    rows = db.execute(
        select(FrameworkElement.code, FrameworkElement.description)
        .join(FrameworkVersion, FrameworkVersion.id == FrameworkElement.framework_version_id)
        .join(Framework, Framework.id == FrameworkVersion.framework_id)
        .where(
            Framework.code == CSF_FRAMEWORK_CODE,
            FrameworkVersion.version == CSF_FRAMEWORK_VERSION,
            FrameworkElement.level == "subcategory",
        )
        .order_by(FrameworkElement.sort_order)
    )
    return {code: description for code, description in rows}
