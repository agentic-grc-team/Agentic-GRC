"""Resolution keeps single-control compatibility and rejects ambiguous requests."""

from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.services.evidence_links import (
    resolve_requested_evidence_control,
    resolve_requested_evidence_controls,
)


@pytest.mark.parametrize(
    "trace_codes", [[], ["PR.AA-01"], ["PR.AA-02", "PR.AA-01", "PR.AA-02"]]
)
def test_resolves_the_recorded_request_as_one_scoped_query(trace_codes):
    db = Mock(spec=Session)
    organization_id, assessment_id, turn_id = uuid4(), uuid4(), uuid4()
    controls = [
        SimpleNamespace(id=uuid4(), control_code=code)
        for code in sorted(set(trace_codes))
    ]
    traces = Mock()
    traces.all.return_value = [SimpleNamespace(control_ids=trace_codes)]
    rows = Mock()
    rows.all.return_value = controls
    db.scalars.side_effect = [traces, rows]

    resolved = resolve_requested_evidence_controls(
        db, organization_id, assessment_id, turn_id
    )

    assert resolved == controls
    statements = [call.args[0].compile().params for call in db.scalars.call_args_list]
    assert organization_id in statements[0].values()
    assert assessment_id in statements[0].values()
    assert turn_id in statements[0].values()
    if trace_codes:
        assert organization_id in statements[1].values()
        assert assessment_id in statements[1].values()
        assert any(
            set(value) == set(trace_codes)
            for value in statements[1].values()
            if isinstance(value, list)
        )
        assert "assessment_controls.in_scope IS true" in str(
            db.scalars.call_args_list[1].args[0]
        )
    else:
        db.scalars.assert_called_once()


@pytest.mark.parametrize(
    "traces", [[], [SimpleNamespace(control_ids=["PR.AA-01"])] * 2]
)
def test_missing_or_ambiguous_trace_does_not_resolve_any_controls(traces):
    db = Mock(spec=Session)
    db.scalars.return_value.all.return_value = traces
    assert resolve_requested_evidence_controls(db, uuid4(), uuid4(), uuid4()) == []
    db.scalars.assert_called_once()


@pytest.mark.parametrize("count", [0, 1, 2])
def test_single_control_display_never_picks_an_arbitrary_mapping(monkeypatch, count):
    controls = [SimpleNamespace(control_code=f"PR.AA-0{i}") for i in range(count)]
    monkeypatch.setattr(
        "app.services.evidence_links.resolve_requested_evidence_controls",
        lambda *args: controls,
    )
    actual = resolve_requested_evidence_control(Mock(), uuid4(), uuid4(), uuid4())
    assert actual is (controls[0] if count == 1 else None)
