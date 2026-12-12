"""The Cynomi review flag keeps the agent's decision after consultant editing."""

from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from app.services.cynomi_export import _final_versions


def test_modified_result_keeps_original_agent_review_flag():
    organization_id, assessment_id = uuid4(), uuid4()
    agent = SimpleNamespace(
        id=uuid4(),
        author_actor="agent",
        based_on_result_id=None,
        requires_human_review=True,
        trace_id=None,
    )
    consultant = SimpleNamespace(
        id=uuid4(),
        author_actor="aligo_consultant",
        based_on_result_id=agent.id,
        requires_human_review=False,
        trace_id=None,
    )
    db = Mock()
    db.execute.return_value.all.return_value = [
        (agent, "PR.AA-01"),
        (consultant, "PR.AA-01"),
    ]
    db.scalar.return_value = None

    final = _final_versions(db, organization_id, assessment_id)["PR.AA-01"]

    assert final.row is consultant
    assert final.agent_requires_human_review is True


def test_agent_review_flag_does_not_inherit_evidence_pending():
    agent = SimpleNamespace(
        id=uuid4(),
        author_actor="agent",
        based_on_result_id=None,
        requires_human_review=False,
        trace_id=None,
    )
    db = Mock()
    db.execute.return_value.all.return_value = [(agent, "PR.AA-03")]
    db.scalar.return_value = None

    final = _final_versions(db, uuid4(), uuid4())["PR.AA-03"]

    assert final.agent_requires_human_review is False
