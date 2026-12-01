"""Knowledge-base versions that assessments can use, and their question files (AGRC-172).

Each version is one YAML file in app/agent/data. An assessment keeps the version it was started
with, so the interview and the answer proposals load the file of that version: a new version
(csf-0.3) can be added without changing assessments that already use an older one (demo-0.2).

Loading checks the file against its registered version and against the NIST CSF 2.0 catalog
(app/data/nist_csf_2_0/core.csv), so a question can never map to a subcategory that does not exist.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.agent.knowledge import load_kb
from app.agent.schemas import KnowledgeBase
from app.services.assessment_scope import KB_SCOPES
from app.services.framework_catalog import csf_subcategory_titles

KB_DATA_DIR = Path(__file__).resolve().parents[1] / "agent" / "data"

# Knowledge-base version -> its question file. KB_SCOPES in assessment_scope.py lists the controls
# each version puts in scope; a test keeps both in step with the files.
KB_FILES = {
    "demo-0.2": KB_DATA_DIR / "kb_demo.yaml",
    "csf-0.3": KB_DATA_DIR / "kb_csf_0_3.yaml",
}


class UnknownKnowledgeBaseVersion(LookupError):
    """No question file is registered for this knowledge-base version."""


class InvalidKnowledgeBase(ValueError):
    """The question file does not match its version or the NIST CSF 2.0 catalog."""


@dataclass(frozen=True)
class KnowledgeBaseSummary:
    kb_version: str
    title: str
    is_provisional: bool
    question_count: int
    control_count: int  # controls an assessment of this version starts with (KB_SCOPES)


def check_against_catalog(knowledge_base: KnowledgeBase) -> None:
    """Every mapped code must be a subcategory of the NIST CSF 2.0 Core."""
    unknown = sorted(knowledge_base.subcategory_codes() - set(csf_subcategory_titles()))
    if unknown:
        raise InvalidKnowledgeBase(
            f"Knowledge base {knowledge_base.kb_version} maps to codes that are not NIST CSF 2.0 "
            f"subcategories: {', '.join(unknown)}."
        )


def load_knowledge_base(kb_version: str, override_path: Path | None = None) -> KnowledgeBase:
    """The validated knowledge base of one version.

    `override_path` (AGRC_KB_PATH) is a development override: it is used only for assessments of
    the version written in that file, so it never changes which questions another version gets.
    Raises UnknownKnowledgeBaseVersion, InvalidKnowledgeBase, or OSError/ValueError for a file
    that cannot be read or parsed.
    """
    if override_path is not None:
        knowledge_base = load_kb(override_path)
        if knowledge_base.kb_version == kb_version:
            check_against_catalog(knowledge_base)
            return knowledge_base

    path = KB_FILES.get(kb_version)
    if path is None:
        raise UnknownKnowledgeBaseVersion(f"No question file is registered for {kb_version!r}.")
    knowledge_base = load_kb(path)
    if knowledge_base.kb_version != kb_version:
        raise InvalidKnowledgeBase(
            f"{path.name} declares kb_version {knowledge_base.kb_version!r}, "
            f"but it is registered for {kb_version!r}."
        )
    check_against_catalog(knowledge_base)
    return knowledge_base


def knowledge_base_summaries() -> list[KnowledgeBaseSummary]:
    """Every registered version, in registration order, for choosing one when an assessment starts."""
    summaries = []
    for kb_version in KB_FILES:
        knowledge_base = load_knowledge_base(kb_version)
        summaries.append(
            KnowledgeBaseSummary(
                kb_version=kb_version,
                title=knowledge_base.title or kb_version,
                is_provisional=knowledge_base.is_provisional,
                question_count=len(knowledge_base.questions),
                control_count=len(KB_SCOPES[kb_version]),
            )
        )
    return summaries
