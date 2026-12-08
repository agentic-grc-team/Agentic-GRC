"""Contradictions between answers in the same interview session (HU-07, AGRC-197).

The knowledge base lists consistency rules: if the participant says one practice is in place, another
practice must be in place too (for example, a policy that is reviewed must exist). When the answer to
the dependent question is implemented or partially implemented, and every required question that was
answered in the same interview is not implemented, the answers cannot both be true.

Detection is a deterministic rule, not a model call: it adds no latency and the same answers always
give the same result. A contradiction is recorded for a consultant to review (decision type
`contradiction_detected`, rule `rule:answer-consistency`). It never changes a status: the consultant
decides which answer is right.

A rule is checked once, when the last of its questions closes, and only on the questions this session
asks. A required question that is not asked in the session, or not answered yet, is not evidence of
anything, so a rule waits or is skipped rather than guessing.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from .schemas import ConsistencyRule

RULE_ID = "rule:answer-consistency"
RULE_VERSION = "0.1.0"

# Statuses that say the practice is in place, at least in part, and the one that says it is not.
IN_PLACE = frozenset({"implemented", "partially_implemented"})
NOT_IN_PLACE = "not_implemented"


@dataclass(frozen=True)
class AnswerContradiction:
    rule: ConsistencyRule
    dependent: tuple[str, str]  # (question code, status)
    required: tuple[tuple[str, str], ...]  # the required questions asked in the session, with status


def find_contradictions(
    rules: list[ConsistencyRule],
    statuses: Mapping[str, str],
    just_closed: str,
    asked: Collection[str],
) -> list[AnswerContradiction]:
    """The contradictions that the answer to `just_closed` completes.

    `statuses` maps every question closed so far in the session, `just_closed` included, to its
    status. `asked` is the questions this session asks. A rule is evaluated only when `just_closed`
    is one of its questions and all of its questions asked in the session are closed, so each
    contradiction is found exactly once.

    `statuses` can also hold answers from earlier sessions that this session does not ask
    (AGRC-260). They never start a contradiction, but a required question one of them answered as in
    place means the rule holds, so nothing is reported.
    """
    found = []
    for rule in rules:
        if just_closed != rule.question and just_closed not in rule.requires_any:
            continue
        if rule.question not in asked:
            continue
        required = [code for code in rule.requires_any if code in asked]
        if not required:
            continue
        if rule.question not in statuses or any(code not in statuses for code in required):
            continue  # wait until every question of the rule is answered
        if statuses[rule.question] not in IN_PLACE:
            continue
        if any(statuses.get(code) in IN_PLACE for code in rule.requires_any):
            continue  # an earlier session answered a required question as in place
        if all(statuses[code] == NOT_IN_PLACE for code in required):
            found.append(
                AnswerContradiction(
                    rule=rule,
                    dependent=(rule.question, statuses[rule.question]),
                    required=tuple((code, statuses[code]) for code in required),
                )
            )
    return found
