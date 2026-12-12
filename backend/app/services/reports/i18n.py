"""Report language (AGRC-275): the PDF in English or Spanish.

Only fixed text is translated: labels, section titles, status names, the risk and priority names,
the remediation templates, the classification rules' reasons and the partial-coverage notes. The
data never changes with the language: the same view renders in either, and free text (participant
answers, consultant explanations, Microsoft 365 findings, organization and control names) stays as
written. NIST subcategory titles keep NIST's English text, because there is no official translation
in the knowledge base.

The catalog is keyed by the English text, so English needs no catalog and a string missing from
the Spanish catalog falls back to English. tests/test_report_i18n.py checks that every fixed string
has a Spanish entry with the same placeholders.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from app.services.reports.i18n_es import ES, STATUS_VALUES_ES, TEMPLATES_ES

REPORT_LANGUAGES = ("en", "es")
LANGUAGE_NAMES = {"en": "English", "es": "Español"}

_language: ContextVar[str] = ContextVar("report_language", default="en")


def current_language() -> str:
    return _language.get()


@contextmanager
def report_language(language: str) -> Iterator[None]:
    if language not in REPORT_LANGUAGES:
        raise ValueError(f"Unsupported report language: {language}")
    token = _language.set(language)
    try:
        yield
    finally:
        _language.reset(token)


def translate(text: str, **values) -> str:
    """The fixed `text` in the current report language, with `values` filled in."""
    if _language.get() == "es":
        text = ES.get(text, text)
    return text.format(**values) if values else text


def _template_pattern(template: str) -> re.Pattern[str]:
    """A regex that matches `template` once filled in, capturing each {placeholder}."""
    parts = re.split(r"\{(\w+)\}", template)
    pattern = "".join(
        re.escape(part) if index % 2 == 0 else f"(?P<{part}>.+?)"
        for index, part in enumerate(parts)
    )
    return re.compile(f"^{pattern}$", re.DOTALL)


_TEMPLATE_PATTERNS = [
    (_template_pattern(english), spanish) for english, spanish in TEMPLATES_ES.items()
]


def translate_text(text: str) -> str:
    """Like translate(), for a fixed sentence that already has its values filled in.

    Some rule reasons are built from a template with a few values (question codes and an answer
    status), so the exact text is not in the catalog. They are matched against their English
    template and rebuilt in Spanish; a status value is translated too, a question code is kept.
    """
    if _language.get() != "es":
        return text
    if text in ES:
        return ES[text]
    for pattern, spanish in _TEMPLATE_PATTERNS:
        match = pattern.match(text)
        if match:
            # A value is a status, a priority or a fixed sentence from the catalog (translated), or
            # free text such as a consultant's reason or a question code (kept as written).
            values = {
                key: STATUS_VALUES_ES.get(value, ES.get(value, value))
                for key, value in match.groupdict().items()
            }
            return spanish.format(**values)
    return text
