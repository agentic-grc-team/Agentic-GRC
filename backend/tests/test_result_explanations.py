from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.services.expert_reviews import list_reviewed_results
from app.services.result_explanations import (
    HISTORICAL_EVIDENCE_NOTICE,
    recorded_explanation,
)


@pytest.mark.parametrize("requested", [False, True])
@pytest.mark.parametrize("modified", [False, True])
def test_reviewed_final_explanation_labels_recorded_evidence_reasoning(
    monkeypatch, requested, modified
):
    original = "Evidence was requested and is still to be validated."
    result = SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        assessment_id=uuid4(),
        control_status="implemented",
        maturity_current=None,
        maturity_target=None,
        confidence=0.9,
        explanation=original,
        evidence_summary="",
        requires_human_review=False,
        justification=None,
        not_assessed_reason=None,
        evidence_pending=requested,
    )
    final = (
        SimpleNamespace(
            explanation="Consultant assessment.",
            evidence_pending=requested,
            control_status="partially_implemented",
        )
        if modified
        else None
    )
    review = SimpleNamespace(
        outcome="modified" if modified else "accepted",
        comment="QA",
        reviewed_at=datetime.now(timezone.utc),
        resulting_result_id=uuid4() if modified else None,
    )
    db = Mock()
    db.execute.return_value.all.return_value = [
        (
            result,
            SimpleNamespace(control_code="PR.AA-03", control_title="Authentication"),
            SimpleNamespace(kb_version="demo-0.2", title="QA"),
            review,
            final,
            "QA Org",
        )
    ]
    monkeypatch.setattr(
        "app.services.expert_reviews.partial_coverage", lambda *args: None
    )
    item = list_reviewed_results(db, SimpleNamespace(is_platform_admin=True))[0]
    expected_original = final.explanation if modified else original
    assert item.explanation == original
    assert item.final_explanation == recorded_explanation(
        expected_original, evidence_was_requested=requested
    )
    assert (HISTORICAL_EVIDENCE_NOTICE in item.final_explanation) is requested


def test_historical_label_preserves_spanish_reasoning_without_claiming_verification():
    original = "Se solicitó evidencia y está pendiente de validación."
    labeled = recorded_explanation(original, evidence_was_requested=True)
    assert labeled.endswith(original)
    assert labeled.startswith(HISTORICAL_EVIDENCE_NOTICE)
    assert recorded_explanation(original, evidence_was_requested=False) == original
