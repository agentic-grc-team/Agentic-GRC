"""Assessment export in the structure of Aligo's Cynomi findings (HU-22, AGRC-205).

The export follows Aligo's draft schema (`backend/schemas/cynomi/assessment_export_schema_v0.json`,
documented in docs/cynomi-json-export.md). It is separate from the report's own JSON export
(`report.json`), which keeps its contract.

What a finding is: one per in-scope control with a final reviewed result, as in Aligo's exports,
where fulfilled tasks are findings too. Only results a consultant confirmed count, exactly as in the
report, so the export and the report never disagree. The decisions behind the mapping were approved
by the Product Owner:

- Status is remediation progress in Cynomi, not the control status. Partially and not implemented
  are both "Not started", because the platform does not track remediation yet; implemented is
  "Fulfilled" and not applicable is "Not applicable".
- Not assessed controls and controls still pending review are not findings: Cynomi has no status for
  "we could not determine this", and Aligo asks not to mix it with non-compliance. They are listed
  in the `extensions.x_agentic_grc` block, with the reason.
- Priority and recommendation follow the gap list: the HU-17 rule of the control, with Aligo's
  conditions on the rules applied the same way (AGRC-278: a PR.AA-03 MFA gap that only
  non-privileged users have is Medium, with the staff MFA recommendation).
- Nothing is invented. Fields without a source (estimated effort, improvement score, solutions,
  participants, company size and country) are left out, and the extension block says so.
- Interview answers are cited by reference only, never with their text (ADR 0003).
- A file a member linked is given a verdict only when a consultant verified it in expert review
  (AGRC-269): it is then `provided_sufficient`, validated by `aligo_consultant`. A file nobody
  verified is a source and an unverified item in the extension block, never an `evidence[]` entry.

The JSON schema accepts an export with no findings, so the tests also check this module's own rules:
every final result is a finding or is listed as not exported with a reason, and every finding has
at least one source.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.schemas import Question
from app.db.models import Assessment, AssessmentControl, ControlResult, DecisionTraceRecord
from app.schemas.report import FinalResult, GapPriorityReview, LinkedEvidenceFile, ReportInput, ResultVersion
from app.services import remediation, risk_classification
from app.services.contradictions import detect_contradictions
from app.services.evidence_links import document_reference
from app.services.gaps import applicable_priority_review
from app.services.knowledge_bases import load_knowledge_base
from app.services.reports.builder import build_report_view

EXPORT_FORMAT = "agentic-grc.cynomi-export"
EXPORT_VERSION = "0.1"
SCHEMA_VERSION = "0.1.0"  # Aligo's draft schema v0

FINDING_STATUS = {
    "not_implemented": "Not started",
    "partially_implemented": "Not started",
    "implemented": "Fulfilled",
    "not_applicable": "Not applicable",
}

# Fields of Aligo's schema that the export leaves out, and why. Shown in the extension block.
OMITTED_FIELDS = {
    "organization.size_employees": "The organization's size is stored as a range, not a number.",
    "organization.country": "The country is not stored.",
    "assessment.participants": "Not exported in this version.",
    "findings[].remediation.estimated_effort_hours": "No effort estimates exist; none are invented.",
    "findings[].remediation.solutions": "The remediation templates name no product categories.",
    "findings[].improvement_score_pct": "No improvement scores exist; none are invented.",
}

INTERVIEW_SOURCE = "interview_turn"
# A verified file is exported as evidence for these statuses only. For another status it stays in
# the extension block with its verification, since "sufficient" would contradict the result.
EVIDENCE_STATUSES = ("implemented", "partially_implemented")


class CynomiExportError(Exception):
    """The assessment cannot be exported. The message is safe to show to the user."""


@dataclass(frozen=True)
class _FinalVersion:
    """The latest stored version of a control's result, with the agent decision it rests on."""

    row: ControlResult
    agent_trace: DecisionTraceRecord | None
    agent_requires_human_review: bool


def build_cynomi_export(
    db: Session, data: ReportInput, generated_at: datetime
) -> dict[str, Any]:
    """The Cynomi-shaped export of one assessment, as a JSON-ready dict."""
    if data.assessment.status == "draft":
        raise CynomiExportError("A draft assessment cannot be exported.")
    organization_id = data.organization.id
    assessment_id = data.assessment.id
    assessment = db.scalar(
        select(Assessment).where(
            Assessment.organization_id == organization_id,
            Assessment.id == assessment_id,
        )
    )
    if assessment is None:
        raise CynomiExportError("Assessment not found.")

    view = build_report_view(data, generated_at)
    finals = _final_versions(db, organization_id, assessment_id)
    requested = _controls_with_evidence_request(db, organization_id, assessment_id)
    consistency = {
        control.control_code: control
        for control in detect_contradictions(
            db, organization_id, assessment_id
        ).controls
    }
    questions = {
        question.code: question
        for question in load_knowledge_base(data.assessment.kb_version).questions
    }
    versions_by_code = {control.code: control.versions for control in data.controls}

    findings: list[dict[str, Any]] = []
    not_exported: list[dict[str, str]] = []
    not_assessed: list[dict[str, str | None]] = []
    unverified: list[dict[str, Any]] = []
    control_statuses: dict[str, str] = {}
    evidence_pending: dict[str, bool] = {}
    conditions: list[dict[str, str]] = []

    linked_by_code = {
        control.code: control.linked_evidence for control in data.controls
    }
    final_results = [result for result in view.results] + [
        _exclusion_as_result(
            exclusion,
            versions_by_code.get(exclusion.code, []),
            linked_by_code.get(exclusion.code, []),
        )
        for exclusion in view.exclusions
    ]
    for result in sorted(final_results, key=lambda item: item.code):
        for file in result.linked_evidence:
            if (
                file.verification == "verified"
                and result.control_status in EVIDENCE_STATUSES
            ):
                continue  # an evidence[] entry of the finding (AGRC-269)
            unverified.append(
                {
                    "control_code": result.code,
                    "file_id": str(file.id),
                    "file_name": file.file_name,
                    "sha256": file.sha256,
                    "linked_at": file.linked_at.isoformat(),
                    "added_after_review": file.added_after_review,
                    "verification": file.verification,
                }
            )
        if result.control_status == "not_assessed":
            not_assessed.append(
                {"control_code": result.code, "reason": result.not_assessed_reason}
            )
            continue
        try:
            condition = _aligo_condition(
                result, data.question_statuses.get(result.code)
            )
            finding = _finding(
                result,
                finals.get(result.code),
                versions_by_code.get(result.code, []),
                questions,
                requested,
                consistency.get(result.code),
                assessment_id,
                condition,
                data.priority_reviews.get(result.code),
                data.question_statuses.get(result.code)
                if result.basis == "accepted_agent_result"
                else None,
            )
            findings.append(finding)
            control_statuses[finding["id"]] = result.control_status
            evidence_pending[finding["id"]] = result.evidence_pending
            if condition is not None:
                conditions.append(
                    {
                        "control_code": result.code,
                        "condition": condition.condition,
                        "priority": condition.priority,
                        "reason": condition.reason,
                    }
                )
        except _NotExportable as reason:
            not_exported.append({"control_code": result.code, "reason": str(reason)})

    started_at = data.assessment.started_at or assessment.created_at
    export: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "organization": {
            "name": data.organization.name,
            "sector": data.organization.sector,
        },
        "assessment": {
            "id": str(assessment_id),
            "framework": "NIST CSF 2.0",
            "scope_subcategories": [item.code for item in view.scope],
            "started_at": started_at.isoformat(),
            "completed_at": data.assessment.completed_at.isoformat()
            if data.assessment.completed_at
            else None,
            "status": data.assessment.status,
        },
        "findings": findings,
        "extensions": {
            "x_agentic_grc": {
                "export_format": EXPORT_FORMAT,
                "export_version": EXPORT_VERSION,
                "generated_at": generated_at.isoformat(),
                "kb_version": data.assessment.kb_version,
                "is_demo_data": data.is_demo_data,
                "assessment_title": data.assessment.title,
                "rules": {
                    "classification": {
                        "id": risk_classification.RULE_ID,
                        "version": risk_classification.RULE_VERSION,
                        "provisional": risk_classification.RULES_PROVISIONAL,
                    },
                    "remediation": {
                        "id": remediation.RULE_ID,
                        "version": remediation.RULE_VERSION,
                        "provisional": remediation.RULES_PROVISIONAL,
                    },
                },
                "status_mapping": FINDING_STATUS,
                # Cynomi's status is remediation progress, so "Not started" covers both partially and not
                # implemented. The control status of each finding is kept here, so they stay apart.
                "control_status_by_finding": control_statuses,
                "evidence_pending_by_finding": evidence_pending,
                # Aligo's conditions that changed a finding's priority and recommendation (AGRC-278).
                "aligo_conditions": conditions,
                # Final results that rest on a question covering only part of the subcategory (AGRC-277,
                # Aligo's Q1 condition), with what was left out.
                "partially_assessed": [
                    {
                        "control_code": result.code,
                        "finding_id": f"{assessment_id}/{result.code}"
                        if f"{assessment_id}/{result.code}" in control_statuses
                        else None,
                        "questions": result.partial_assessment.questions,
                        "covered": result.partial_assessment.covered,
                        "left_out": result.partial_assessment.left_out,
                    }
                    for result in view.results
                    if result.partial_assessment is not None
                ],
                "pending": [
                    {
                        "control_code": item.code,
                        "reason": item.reason,
                        "reason_label": item.reason_label,
                    }
                    for item in view.pending
                ],
                "not_assessed": not_assessed,
                "not_exported": not_exported,
                "unverified_evidence": unverified,
                "omitted_fields": OMITTED_FIELDS,
            },
        },
    }
    return export


class _NotExportable(Exception):
    """A final result that cannot become a valid finding. The message says why."""


def _aligo_condition(
    result: FinalResult, answers: dict[str, str] | None
) -> risk_classification.GapClassification | None:
    """The gap with an Aligo condition applied, when one changes it; None otherwise (AGRC-278).

    The same rule as the gap list (services/gaps.py): only for a gap an accepted agent result
    shows, read from the answers behind it. A consultant's version is the consultant's own finding
    and keeps the rule's priority.
    """
    if result.basis != "accepted_agent_result":
        return None
    if result.control_status not in risk_classification.GAP_STATUS_ORDER:
        return None
    try:
        gap = risk_classification.classify_gap(result.code, result.control_status)
    except ValueError:
        return None  # _finding reports a control without a valid rule
    gap = risk_classification.apply_aligo_conditions(gap, answers)
    return gap if gap is not None and gap.condition is not None else None


def _finding(
    result: FinalResult,
    final: _FinalVersion | None,
    versions: list[ResultVersion],
    questions: dict[str, Question],
    requested: set[str],
    consistency,
    assessment_id: UUID,
    condition: risk_classification.GapClassification | None = None,
    priority_review: GapPriorityReview | None = None,
    question_statuses: dict[str, str] | None = None,
) -> dict[str, Any]:
    code = result.code
    template = remediation.select_template(
        code, condition.condition if condition else None, question_statuses
    )
    if template is None:
        raise _NotExportable("The control has no remediation template.")
    try:
        rule, risks = risk_classification.control_classification(code)
    except ValueError as error:
        raise _NotExportable(str(error)) from error
    question = questions.get(template.question_code)
    mapping = (
        next((m for m in question.mappings if m.node_code == code), None)
        if question
        else None
    )
    if question is None or mapping is None:
        raise _NotExportable(
            f"Question {template.question_code} does not map to the control in this knowledge-base version."
        )
    if final is None:
        raise _NotExportable("The stored result of the control was not found.")

    sources = _sources(final, result)
    if not sources:
        raise _NotExportable("No source is recorded for the result.")

    consultant_version = result.basis == "consultant_version"
    confidence = 1.0 if consultant_version else _agent_confidence(versions)
    if confidence is None:
        raise _NotExportable("The agent result has no confidence.")

    # AGRC-276: a consultant's priority for the gap, while it applies, as in the gap list.
    rule_priority = condition.priority if condition is not None else rule.priority
    review = (
        applicable_priority_review(
            priority_review,
            result_version=max((version.version_no for version in versions), default=0),
            rule_priority=rule_priority,
        )
        if result.control_status in risk_classification.GAP_STATUS_ORDER
        else None
    )
    priority = review.priority if review is not None else rule_priority
    changed = review is not None and review.action == "changed"
    note = _review_comment(versions, consultant_version)
    if changed:
        priority_note = (
            f"Priority changed by the consultant from {review.rule_priority} to {review.priority}: "
            f"{review.reason}"
        )
        note = f"{note} {priority_note}".strip()

    partial = result.control_status == "partially_implemented"
    finding: dict[str, Any] = {
        "id": f"{assessment_id}/{code}",
        "module": question.module,
        "statement": template.statement,
        "issue": template.issue,
        "requirement": template.requirement,
        "remediation": {
            "task": template.task,
            "description": (
                "Part of this is already in place. " + template.task_description
                if partial
                else template.task_description
            ),
            "how_to": list(template.partial_how_to if partial else template.how_to),
            "dependency": template.dependency,
        },
        "priority": priority,
        "status": FINDING_STATUS[result.control_status],
        "risks": [
            {"name": name, "severity": severity}
            if severity is not None
            else {"name": name}
            for name, severity in risks
        ],
        "framework_mapping": [
            {
                "subcategory": code,
                "justification": mapping.justification,
                "confidence": mapping.confidence,
            }
        ],
        "evidence": _evidence(
            result,
            final,
            question,
            code in requested,
            verified_question=(
                questions.get("IAM-01")
                if code == "PR.AA-03" and template.question_code == "PWD-01"
                else question
            ),
        ),
        "sources": sources,
        "confidence": confidence,
        # Keep the agent's original flag even after consultant review or evidence verification.
        "requires_human_review": final.agent_requires_human_review,
        "review": {
            "reviewed_by_role": "aligo_consultant",
            "outcome": "modified" if consultant_version or changed else "accepted",
            "note": note,
        },
        "contradictions": _contradictions(consistency),
    }
    return finding


def _final_versions(db: Session, organization_id: UUID, assessment_id: UUID) -> dict[str, _FinalVersion]:
    """The latest result version of each in-scope control, with the agent decision behind it.

    A consultant version is recorded with its human_review trace, which cites no source: the
    sources are those of the agent decision the consultant reviewed.
    """
    rows = db.execute(
        select(ControlResult, AssessmentControl.control_code)
        .join(
            AssessmentControl,
            (AssessmentControl.id == ControlResult.assessment_control_id)
            & (AssessmentControl.organization_id == ControlResult.organization_id),
        )
        .where(
            ControlResult.organization_id == organization_id,
            ControlResult.assessment_id == assessment_id,
            AssessmentControl.in_scope.is_(True),
        )
        .order_by(AssessmentControl.control_code, ControlResult.version_no)
    ).all()
    latest: dict[str, ControlResult] = {}
    by_id = {row.id: row for row, _ in rows}
    for row, code in rows:
        latest[code] = row

    finals = {}
    for code, row in latest.items():
        agent_row = row
        seen = set()
        while agent_row.author_actor != "agent" and agent_row.based_on_result_id in by_id:
            if agent_row.id in seen:
                break
            seen.add(agent_row.id)
            agent_row = by_id[agent_row.based_on_result_id]
        trace = _trace(db, organization_id, assessment_id, row.trace_id)
        if trace is not None and trace.decision_type == "human_review":
            trace = _trace(db, organization_id, assessment_id, trace.reviews_trace_id)
        if trace is not None and trace.decision_type != "status_assessed":
            trace = None
        finals[code] = _FinalVersion(
            row=row, agent_trace=trace,
            agent_requires_human_review=bool(agent_row.requires_human_review)
            if agent_row.author_actor == "agent" else False,
        )
    return finals


def _trace(
    db: Session, organization_id: UUID, assessment_id: UUID, trace_id: UUID | None
) -> DecisionTraceRecord | None:
    if trace_id is None:
        return None
    trace = db.get(DecisionTraceRecord, trace_id)
    if trace is None or trace.organization_id != organization_id or trace.assessment_id != assessment_id:
        return None
    return trace


def _controls_with_evidence_request(db: Session, organization_id: UUID, assessment_id: UUID) -> set[str]:
    traces = db.scalars(
        select(DecisionTraceRecord.control_ids).where(
            DecisionTraceRecord.organization_id == organization_id,
            DecisionTraceRecord.assessment_id == assessment_id,
            DecisionTraceRecord.decision_type == "evidence_requested",
        )
    )
    return {code for control_ids in traces for code in control_ids}


def _sources(final: _FinalVersion, result: FinalResult) -> list[dict[str, str]]:
    """Every input behind the result: the agent decision's sources and the files linked before review."""
    sources: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(source: dict[str, str]) -> None:
        key = (source["type"], source["ref"])
        if key not in seen:
            seen.add(key)
            sources.append(source)

    if final.agent_trace is not None:
        for item in final.agent_trace.sources or []:
            kind, ref = item.get("type"), item.get("ref")
            if not kind or not ref:
                continue
            source = {"type": kind, "ref": ref}
            # Interview answers are cited by reference only (ADR 0003); document passages keep
            # their short excerpt, as in the trace.
            excerpt = item.get("excerpt")
            if kind != INTERVIEW_SOURCE and isinstance(excerpt, str) and excerpt.strip():
                source["excerpt"] = excerpt[:300]
            add(source)
    for file in result.linked_evidence:
        if not file.added_after_review:
            add({"type": "document_span", "ref": document_reference(file.id)})
    return sources


def _evidence(
    result: FinalResult,
    final: _FinalVersion,
    question: Question,
    evidence_requested: bool,
    verified_question: Question | None = None,
) -> list[dict[str, Any]]:
    """Only what is known: an absence the organization stated, or that no evidence was asked for.

    `documented_absence` means the organization said the practice is not in place (evidence rubric,
    rule 1). It is used only when the agent decision behind the result read it from an interview
    answer and also concluded not implemented. A consultant who sets not implemented against an
    agent decision that said otherwise, for example after a failed Microsoft 365 check or a
    document, is making a judgment, not recording a statement, so no evidence state is invented.

    A linked file a consultant verified in expert review (AGRC-269) is `provided_sufficient` for a
    control that is implemented or partially implemented: the consultant confirmed that it supports
    the practice. A file nobody verified is never given a verdict; it is listed as a source and as
    unverified evidence in the extension block.
    """
    verified = [
        file for file in result.linked_evidence if file.verification == "verified"
    ]
    if verified and result.control_status in EVIDENCE_STATUSES:
        examples = "; ".join((verified_question or question).evidence_examples)
        requirement = (
            f"Any of: {examples}"
            if examples
            else "A document that supports the practice"
        )
        return [
            {
                "requirement": requirement,
                "state": "provided_sufficient",
                "artifact_ref": document_reference(file.id),
                "validated_by": "aligo_consultant",
                "validation_note": (
                    f"{file.file_name} was verified by an Aligo consultant in expert review"
                    + (
                        f" on {_utc(file.verified_at).date().isoformat()}."
                        if file.verified_at
                        else "."
                    )
                ),
            }
            for file in verified
        ]
    if result.control_status == "not_implemented":
        statement = _stated_absence(final)
        if statement is None:
            return []
        if result.basis == "consultant_version":
            note = (
                "The organization stated in the interview that the practice is not in place, and a "
                "consultant kept not implemented in a corrected result."
            )
        else:
            note = (
                "The organization stated in the interview that the practice is not in place, and a "
                "consultant accepted the result."
            )
        return [
            {
                "requirement": requirement,
                "state": "documented_absence",
                "artifact_ref": statement,
                "validated_by": None,
                "validation_note": note,
            }
            for requirement in question.evidence_examples
        ]
    if not evidence_requested and not result.linked_evidence:
        return [
            {
                "requirement": requirement,
                "state": "not_requested",
                "artifact_ref": None,
                "validated_by": None,
                "validation_note": None,
            }
            for requirement in question.evidence_examples
        ]
    return []


def _stated_absence(final: _FinalVersion) -> str | None:
    """The interview answer in which the organization stated the absence, or None if it did not."""
    trace = final.agent_trace
    if trace is None or (trace.output or {}).get("status") != "not_implemented":
        return None
    # Combined traces do not attribute individual sources to their question. Their first
    # source may be a clarification or an unassessed answer, so it cannot prove absence.
    if (trace.output or {}).get("combined_from") is not None:
        return None
    return next(
        (
            item["ref"]
            for item in trace.sources or []
            if item.get("type") == INTERVIEW_SOURCE and item.get("ref")
        ),
        None,
    )


def _agent_confidence(versions: list[ResultVersion]) -> float | None:
    if not versions:
        return None
    return max(versions, key=lambda version: version.version_no).confidence


def _review_comment(versions: list[ResultVersion], consultant_version: bool) -> str:
    """The consultant's comment: on the final agent version, or on the version a consultant changed."""
    ordered = sorted(versions, key=lambda version: version.version_no)
    if not ordered:
        return ""
    if consultant_version:
        reviewed = next(
            (
                version
                for version in reversed(ordered[:-1])
                if version.review is not None and version.review.outcome == "modified"
            ),
            None,
        )
    else:
        reviewed = ordered[-1]
    return reviewed.review.comment if reviewed is not None and reviewed.review is not None else ""


def _contradictions(consistency) -> list[dict[str, str]]:
    if consistency is None:
        return []
    return [
        {
            "with_source": f"{flag.first.reference} | {flag.second.reference}",
            "explanation": flag.summary,
        }
        for flag in consistency.contradictions
    ]


def _exclusion_as_result(
    exclusion, versions: list[ResultVersion], linked: list[LinkedEvidenceFile]
) -> FinalResult:
    """A not applicable exclusion, in the shape of a final result, so it becomes a finding too.

    The report keeps no linked files on an exclusion, so they are taken from the control and marked
    the way the report marks them on a final result: added after the review or not.
    """
    latest = max(versions, key=lambda version: version.version_no) if versions else None
    consultant = latest is None or latest.author_actor == "aligo_consultant"
    return FinalResult(
        code=exclusion.code,
        title=exclusion.title,
        control_status="not_applicable",
        status_label="Not applicable",
        basis="consultant_version" if consultant else "accepted_agent_result",
        reviewed_by=exclusion.reviewed_by,
        reviewed_at=exclusion.reviewed_at,
        explanation=exclusion.justification,
        linked_evidence=[
            file.model_copy(update={"added_after_review": _utc(file.linked_at) > _utc(exclusion.reviewed_at)})
            for file in linked
        ],
    )


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)
