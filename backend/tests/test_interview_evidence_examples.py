"""Regression coverage for structured interview evidence examples."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.db.models import (
    AssessmentSession,
    DecisionTraceSourceRecord,
    InterviewTurn,
)
from app.services import interview_agent, interviews
from app.services.evidence_links import resolve_requested_evidence_details
from tests.test_expert_review_db import (
    db,  # noqa: F401
    make_assessment,
    make_control,
    make_organization,
    make_trace,
)


SERIALIZERS = [interview_agent._turn_read, interviews._turn_read]


@pytest.mark.parametrize("serializer", SERIALIZERS)
@pytest.mark.parametrize(
    ("output", "expected"),
    [
        (
            {"evidence_examples": ["MFA policy", "Registration report"]},
            ["MFA policy", "Registration report"],
        ),
        ({"evidence_examples": []}, []),
        ({}, []),
        ({"evidence_examples": "Invalid legacy value"}, []),
        (
            {"evidence_examples": [" Policy ", "", None, 123]},
            ["Policy"],
        ),
    ],
)
def test_structured_examples(serializer, output, expected):
    session = Mock(spec=Session)
    assessment_id = uuid4()

    turn = InterviewTurn(
        id=uuid4(),
        organization_id=uuid4(),
        sequence_no=3,
        speaker="agent",
        turn_type="evidence_request",
        content="Please provide supporting documentation.",
        language_code="en",
        created_at=datetime.now(timezone.utc),
    )

    session.scalars.return_value.all.return_value = [
        SimpleNamespace(
            control_ids=["PR.AA-03"],
            output={**output, "internal_reasoning": "Must not be exposed"},
        ),
    ]
    session.scalar.return_value = SimpleNamespace(control_code="PR.AA-03")

    result = serializer(turn, session, assessment_id)

    assert result.evidence_examples == expected
    assert result.evidence_control_code == "PR.AA-03"
    assert result.content == turn.content
    assert "Must not be exposed" not in result.model_dump_json()


@pytest.mark.parametrize("serializer", SERIALIZERS)
def test_regular_turn_does_not_query_evidence(serializer):
    session = Mock(spec=Session)

    turn = InterviewTurn(
        id=uuid4(),
        organization_id=uuid4(),
        sequence_no=1,
        speaker="agent",
        turn_type="question",
        content="How do you manage access?",
        language_code="en",
        created_at=datetime.now(timezone.utc),
    )

    result = serializer(turn, session, uuid4())

    assert result.evidence_examples == []
    assert result.evidence_control_code is None
    session.scalars.assert_not_called()


@pytest.mark.parametrize("trace_count", [0, 2])
def test_missing_or_ambiguous_trace_returns_no_examples(trace_count):
    session = Mock(spec=Session)
    session.scalars.return_value.all.return_value = [
        SimpleNamespace(
            control_ids=["PR.AA-03"],
            output={"evidence_examples": ["Policy"]},
        )
        for _ in range(trace_count)
    ]

    assert resolve_requested_evidence_details(
        session, uuid4(), uuid4(), uuid4()
    ) == (None, [])

    session.scalar.assert_not_called()


def test_persisted_examples_are_scoped_to_the_exact_request(db):
    organization = make_organization(db)
    assessment = make_assessment(db, organization)
    other_assessment = make_assessment(db, organization)
    other_organization = make_organization(db)
    make_control(db, organization, assessment)

    session = AssessmentSession(
        organization_id=organization.id,
        assessment_id=assessment.id,
        session_type="kickoff",
    )
    db.add(session)
    db.flush()

    requests = [
        ["MFA configuration"],
        ["Administrator access policy"],
        [],
    ]

    for sequence, examples in enumerate(requests, start=1):
        turn = InterviewTurn(
            organization_id=organization.id,
            session_id=session.id,
            sequence_no=sequence,
            speaker="agent",
            turn_type="evidence_request",
            content="Please provide supporting documentation.",
            language_code="en",
        )
        db.add(turn)
        db.flush()

        trace = make_trace(
            db,
            organization,
            assessment,
            decision_type="evidence_requested",
            sources=[
                {"type": "interview_turn", "ref": f"interview_turn:{turn.id}"}
            ],
            output={"evidence_examples": examples} if examples else {},
        )
        db.add(
            DecisionTraceSourceRecord(
                organization_id=organization.id,
                trace_id=trace.id,
                source_type="interview_turn",
                interview_turn_id=turn.id,
            )
        )
        db.commit()

        for serializer in SERIALIZERS:
            result = serializer(turn, db, assessment.id)
            assert result.evidence_examples == examples
            assert result.evidence_control_code == "PR.AA-03"

        assert resolve_requested_evidence_details(
            db, organization.id, other_assessment.id, turn.id
        ) == (None, [])

        assert resolve_requested_evidence_details(
            db, other_organization.id, assessment.id, turn.id
        ) == (None, [])
