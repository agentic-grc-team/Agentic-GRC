import csv
import io
import json
from datetime import datetime, timezone
from io import BytesIO
from uuid import UUID, uuid4

import pdfplumber
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.v1.dependencies import get_db_session
from app.api.v1.endpoints.reports import get_signed_report_lookup
from app.core.config import Settings
from app.main import app
from app.schemas.report import (
    LinkedEvidenceFile,
    AssessmentInfo,
    ControlInScope,
    EvidenceReference,
    OrganizationInfo,
    ReportInput,
    ResultReview,
    ResultVersion,
)
from app.security.auth import get_current_user
from app.services.reports.builder import build_report_view
from app.services.reports.pdf import render_report_pdf
from app.services.reports.source import (
    DEMO_ASSESSMENT_ID,
    CompositeReportSource,
    DbReportSource,
    DemoReportSource,
    get_report_source,
)

client = TestClient(app)

MEMBER_ORG_ID = UUID("11111111-1111-4111-8111-111111111111")
NON_MEMBER_ORG_ID = UUID("22222222-2222-4222-8222-222222222222")
KNOWN_ASSESSMENT_ID = UUID("33333333-3333-4333-8333-333333333333")
UNKNOWN_ASSESSMENT_ID = UUID("44444444-4444-4444-8444-444444444444")
MEMBER_USER_ID = UUID("55555555-5555-4555-8555-555555555555")

FIXED_DT = datetime(2026, 1, 15, 12, 0, 0, tzinfo=timezone.utc)


class FakeUser:
    def __init__(self, id: UUID, is_platform_admin: bool = False):
        self.id = id
        self.is_platform_admin = is_platform_admin


def make_test_report_input(
    controls: list[ControlInScope] | None = None, is_demo_data: bool = False
) -> ReportInput:
    if controls is None:
        controls = [
            ControlInScope(
                code="PR.AA-01",
                title="Identities and credentials",
                versions=[
                    ResultVersion(
                        version_no=1,
                        author_actor="agent",
                        control_status="implemented",
                        explanation="Centrally managed identities.",
                        created_at=FIXED_DT,
                        review=ResultReview(
                            outcome="accepted",
                            reviewer_name="Consultant Alice",
                            reviewed_at=FIXED_DT,
                            comment="Looks good.",
                        ),
                        evidence=[
                            EvidenceReference(
                                source_type="document_span",
                                reference="Policy.pdf",
                                excerpt="All users registered.",
                                nature="intent",
                            )
                        ],
                    )
                ],
            ),
            ControlInScope(
                code="PR.AA-05",
                title="Access permissions",
                versions=[
                    ResultVersion(
                        version_no=1,
                        author_actor="agent",
                        control_status="implemented",
                        explanation="Role-based access.",
                        created_at=FIXED_DT,
                        review=None,
                    )
                ],
            ),
        ]

    return ReportInput(
        organization=OrganizationInfo(
            id=MEMBER_ORG_ID,
            name="Acme Corp",
            sector="Financial services",
            size="51-250 employees",
        ),
        assessment=AssessmentInfo(
            id=KNOWN_ASSESSMENT_ID,
            title="Access Security Assessment",
            framework="NIST CSF 2.0",
            kb_version="kb-1.0",
            status="awaiting_review",
            started_at=FIXED_DT,
        ),
        controls=controls,
        is_demo_data=is_demo_data,
    )


class FakeReportSource:
    def load(
        self, db, organization_id: UUID, assessment_id: UUID
    ) -> ReportInput | None:
        if assessment_id != KNOWN_ASSESSMENT_ID:
            return None
        return make_test_report_input()


def extract_pdf_text(pdf_bytes: bytes) -> str:
    with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
        text = " ".join((page.extract_text() or "") for page in pdf.pages)
    return " ".join(text.split())


@pytest.fixture(autouse=True)
def isolate_dependency_overrides(monkeypatch):
    saved_overrides = dict(app.dependency_overrides)

    default_user = FakeUser(id=MEMBER_USER_ID, is_platform_admin=False)
    app.dependency_overrides[get_current_user] = lambda: default_user
    app.dependency_overrides[get_db_session] = lambda: iter([None])
    app.dependency_overrides[get_signed_report_lookup] = lambda: lambda *args: None
    app.dependency_overrides[get_report_source] = lambda: FakeReportSource()

    def fake_membership(db, organization_id, user_id):
        if organization_id == MEMBER_ORG_ID:
            return True
        return None

    monkeypatch.setattr("app.api.v1.report_access._active_membership", fake_membership)

    try:
        yield
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved_overrides)


# --- 1. Schema Tests ---


def test_schema_not_applicable_without_justification_raises():
    with pytest.raises(ValidationError):
        ResultVersion(
            version_no=1,
            author_actor="aligo_consultant",
            author_name="Alice",
            control_status="not_applicable",
            explanation="Not relevant to our cloud.",
            justification=None,
            created_at=FIXED_DT,
        )


def test_schema_consultant_version_without_author_name_raises():
    with pytest.raises(ValidationError):
        ResultVersion(
            version_no=1,
            author_actor="aligo_consultant",
            author_name=None,
            control_status="implemented",
            explanation="Implemented fully.",
            created_at=FIXED_DT,
        )


def test_schema_invalid_control_code_raises():
    with pytest.raises(ValidationError):
        ControlInScope(code="PRAA03", title="Users authenticated")


def test_schema_control_with_duplicate_version_no_raises():
    with pytest.raises(ValidationError, match="duplicate version_no"):
        ControlInScope(
            code="PR.AA-01",
            title="Identities and credentials",
            versions=[
                ResultVersion(
                    version_no=2,
                    author_actor="agent",
                    control_status="implemented",
                    explanation="First version with version_no=2",
                    created_at=FIXED_DT,
                ),
                ResultVersion(
                    version_no=2,
                    author_actor="aligo_consultant",
                    author_name="Alice",
                    control_status="implemented",
                    explanation="Second version with version_no=2",
                    created_at=FIXED_DT,
                ),
            ],
        )


# --- 2. Builder Tests ---


def test_builder_agent_version_accepted_becomes_final_result():
    ctrl = ControlInScope(
        code="PR.AA-01",
        title="Identities and credentials",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation="Centrally managed identities.",
                created_at=FIXED_DT,
                review=ResultReview(
                    outcome="accepted",
                    reviewer_name="Reviewer Bob",
                    reviewed_at=FIXED_DT,
                ),
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)

    assert len(view.results) == 1
    res = view.results[0]
    assert res.code == "PR.AA-01"
    assert res.basis == "accepted_agent_result"
    assert res.reviewed_by == "Reviewer Bob"
    assert res.control_status == "implemented"


def test_builder_agent_v1_and_consultant_v2_highest_decides():
    ctrl = ControlInScope(
        code="PR.AA-03",
        title="Authentication",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation="Agent says implemented.",
                created_at=FIXED_DT,
                review=ResultReview(
                    outcome="modified",
                    reviewer_name="Consultant",
                    reviewed_at=FIXED_DT,
                ),
            ),
            ResultVersion(
                version_no=2,
                author_actor="aligo_consultant",
                author_name="Consultant Jane",
                control_status="partially_implemented",
                explanation="Consultant modified: MFA partial.",
                created_at=FIXED_DT,
            ),
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)

    assert len(view.results) == 1
    res = view.results[0]
    assert res.basis == "consultant_version"
    assert res.control_status == "partially_implemented"
    assert res.reviewed_by == "Consultant Jane"


def test_builder_agent_version_without_review_is_pending():
    ctrl = ControlInScope(
        code="PR.AA-05",
        title="Access permissions",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation="RBAC in place.",
                created_at=FIXED_DT,
                review=None,
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)

    assert len(view.results) == 0
    assert len(view.pending) == 1
    assert view.pending[0].reason == "awaiting_review"


def test_builder_agent_version_rejected_is_pending_rejected():
    ctrl = ControlInScope(
        code="ID.AM-01",
        title="Hardware inventories",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="not_implemented",
                explanation="No hardware inventory.",
                created_at=FIXED_DT,
                review=ResultReview(
                    outcome="rejected",
                    reviewer_name="Auditor Sam",
                    reviewed_at=FIXED_DT,
                ),
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)

    assert len(view.results) == 0
    assert len(view.pending) == 1
    assert view.pending[0].reason == "rejected_awaiting_new_version"


def test_builder_consultant_v1_then_agent_v2_without_review_highest_decides():
    ctrl = ControlInScope(
        code="PR.AA-01",
        title="Identities and credentials",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="aligo_consultant",
                author_name="Consultant Jane",
                control_status="implemented",
                explanation="Old consultant version.",
                created_at=FIXED_DT,
            ),
            ResultVersion(
                version_no=2,
                author_actor="agent",
                control_status="partially_implemented",
                explanation="New agent draft.",
                created_at=FIXED_DT,
                review=None,
            ),
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)

    assert len(view.results) == 0
    assert len(view.pending) == 1
    assert view.pending[0].reason == "awaiting_review"


def test_builder_control_without_versions_is_no_result():
    ctrl = ControlInScope(
        code="DE.CM-01",
        title="Network monitoring",
        versions=[],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)

    assert len(view.results) == 0
    assert len(view.pending) == 1
    assert view.pending[0].reason == "no_result"


def test_builder_final_not_applicable_becomes_exclusion():
    ctrl = ControlInScope(
        code="PR.PS-06",
        title="Secure software development",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="aligo_consultant",
                author_name="Consultant Dave",
                control_status="not_applicable",
                explanation="No in-house development.",
                justification="Organization does not develop software.",
                created_at=FIXED_DT,
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)

    assert len(view.results) == 0
    assert len(view.exclusions) == 1
    assert view.exclusions[0].code == "PR.PS-06"
    assert view.exclusions[0].justification == "Organization does not develop software."
    assert view.summary.status_counts == {
        "implemented": 0,
        "partially_implemented": 0,
        "not_implemented": 0,
        "not_assessed": 0,
    }


def test_builder_summary_numbers():
    controls = [
        ControlInScope(
            code="PR.AA-01",
            title="Identities and credentials",
            versions=[
                ResultVersion(
                    version_no=1,
                    author_actor="agent",
                    control_status="implemented",
                    explanation="Implemented.",
                    created_at=FIXED_DT,
                    review=ResultReview(
                        outcome="accepted", reviewer_name="Alice", reviewed_at=FIXED_DT
                    ),
                )
            ],
        ),
        ControlInScope(
            code="PR.AA-03",
            title="Authentication",
            versions=[
                ResultVersion(
                    version_no=1,
                    author_actor="aligo_consultant",
                    author_name="Bob",
                    control_status="partially_implemented",
                    explanation="Partially implemented.",
                    created_at=FIXED_DT,
                )
            ],
        ),
        ControlInScope(
            code="PR.PS-06",
            title="Secure development",
            versions=[
                ResultVersion(
                    version_no=1,
                    author_actor="aligo_consultant",
                    author_name="Bob",
                    control_status="not_applicable",
                    explanation="No code.",
                    justification="No software built.",
                    created_at=FIXED_DT,
                )
            ],
        ),
        ControlInScope(
            code="DE.CM-01",
            title="Network monitoring",
            versions=[],
        ),
    ]
    inp = make_test_report_input(controls=controls)
    view = build_report_view(inp, FIXED_DT)

    assert view.summary.controls_in_scope == 4
    assert view.summary.finalized == 3  # 2 results + 1 exclusion
    assert view.summary.pending == 1
    assert view.summary.coverage_pct == 75.0
    assert set(view.summary.status_counts.keys()) == {
        "implemented",
        "partially_implemented",
        "not_implemented",
        "not_assessed",
    }
    assert view.summary.status_counts["implemented"] == 1
    assert view.summary.status_counts["partially_implemented"] == 1
    assert view.summary.status_counts["not_implemented"] == 0
    assert view.summary.status_counts["not_assessed"] == 0


def test_builder_draft_text_never_leaks_into_report_view():
    draft_marker = "DRAFT-MARKER-123-SECRET"
    ctrl = ControlInScope(
        code="PR.AA-05",
        title="Access permissions",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation=draft_marker,
                created_at=FIXED_DT,
                review=None,
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)

    json_data = view.model_dump_json()
    assert draft_marker not in json_data


def test_builder_evidence_pending_accepted_result():
    ctrl = ControlInScope(
        code="PR.AA-01",
        title="Identities and credentials",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation="Identities managed based on participant statement.",
                created_at=FIXED_DT,
                evidence_pending=True,
                review=ResultReview(
                    outcome="accepted",
                    reviewer_name="Consultant Alice",
                    reviewed_at=FIXED_DT,
                ),
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)

    assert len(view.results) == 1
    res = view.results[0]
    assert res.basis == "accepted_agent_result"
    assert res.evidence_pending is True
    assert view.summary.final_with_evidence_pending == 1


def test_builder_agent_version_modified_without_consultant_version_is_pending_modified():
    secret_draft = "SECRET-AGENT-DRAFT-12345"
    ctrl = ControlInScope(
        code="PR.AA-03",
        title="Authentication",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation=secret_draft,
                created_at=FIXED_DT,
                review=ResultReview(
                    outcome="modified",
                    reviewer_name="Consultant Jane",
                    reviewed_at=FIXED_DT,
                ),
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)

    assert len(view.results) == 0
    assert len(view.pending) == 1
    item = view.pending[0]
    assert item.code == "PR.AA-03"
    assert item.reason == "modified_awaiting_consultant_version"
    assert item.reason_label == "Modified by reviewer — consultant version pending"

    json_data = view.model_dump_json()
    assert secret_draft not in json_data


# --- 3. PDF Tests ---


def test_pdf_starts_with_pdf_magic_bytes():
    inp = make_test_report_input()
    view = build_report_view(inp, FIXED_DT)
    pdf_bytes = render_report_pdf(view)

    assert pdf_bytes.startswith(b"%PDF")


def test_pdf_contains_required_sections_and_strings():
    controls = [
        ControlInScope(
            code="PR.AA-03",
            title="Authentication",
            versions=[
                ResultVersion(
                    version_no=1,
                    author_actor="aligo_consultant",
                    author_name="Bob Consultant",
                    control_status="partially_implemented",
                    explanation="MFA configured partially.",
                    created_at=FIXED_DT,
                )
            ],
        ),
        ControlInScope(
            code="PR.AA-05",
            title="Access permissions",
            versions=[
                ResultVersion(
                    version_no=1,
                    author_actor="agent",
                    control_status="implemented",
                    explanation="Awaiting agent review.",
                    created_at=FIXED_DT,
                    review=None,
                )
            ],
        ),
        ControlInScope(
            code="PR.PS-06",
            title="Software development",
            versions=[
                ResultVersion(
                    version_no=1,
                    author_actor="aligo_consultant",
                    author_name="Bob Consultant",
                    control_status="not_applicable",
                    explanation="No software.",
                    justification="Custom exclusion reason XYZ",
                    created_at=FIXED_DT,
                )
            ],
        ),
    ]
    inp = make_test_report_input(controls=controls)
    view = build_report_view(inp, FIXED_DT)
    pdf_bytes = render_report_pdf(view)
    text = extract_pdf_text(pdf_bytes)

    assert "NIST CSF 2.0 Assessment Report" in text
    assert "Acme Corp" in text
    assert "Partially implemented" in text
    assert "Pending review" in text
    assert "Awaiting expert review" in text
    assert "Custom exclusion reason XYZ" in text


def test_pdf_draft_marker_never_appears_in_pdf():
    draft_marker = "DRAFT-MARKER-123-UNREVIEWED"
    ctrl = ControlInScope(
        code="PR.AA-05",
        title="Access permissions",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation=draft_marker,
                created_at=FIXED_DT,
                review=None,
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)
    pdf_bytes = render_report_pdf(view)
    text = extract_pdf_text(pdf_bytes)

    assert draft_marker not in text


def test_pdf_special_characters_render_valid_pdf():
    ctrl = ControlInScope(
        code="PR.AA-01",
        title="Identities and credentials",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="aligo_consultant",
                author_name="Alice <Consultant>",
                control_status="implemented",
                explanation="<script> & </b> characters are tested here.",
                created_at=FIXED_DT,
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)
    pdf_bytes = render_report_pdf(view)

    assert pdf_bytes.startswith(b"%PDF")
    text = extract_pdf_text(pdf_bytes)
    assert "<script> & </b>" in text


def _linked_file(
    name: str = "conditional-access-mfa.pdf", linked_at: datetime = FIXED_DT
) -> LinkedEvidenceFile:
    return LinkedEvidenceFile(
        id=uuid4(),
        file_name=name,
        file_type="PDF",
        size_bytes=120_400,
        sha256="b" * 64,
        uploaded_at=linked_at,
        linked_at=linked_at,
    )


def _accepted_control(
    code: str, linked: list[LinkedEvidenceFile], *, accepted: bool = True
) -> ControlInScope:
    return ControlInScope(
        code=code,
        title="Users, services, and hardware are authenticated",
        linked_evidence=linked,
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation="Administrators use FIDO2 keys.",
                created_at=FIXED_DT,
                evidence_pending=True,
                review=(
                    ResultReview(
                        outcome="accepted",
                        reviewer_name="Aligo consultant",
                        reviewed_at=FIXED_DT,
                    )
                    if accepted
                    else None
                ),
            )
        ],
    )


def test_builder_final_result_carries_linked_evidence_and_keeps_evidence_pending():
    view = build_report_view(
        make_test_report_input(
            controls=[_accepted_control("PR.AA-03", [_linked_file()])]
        ),
        FIXED_DT,
    )

    (result,) = view.results
    assert [file.file_name for file in result.linked_evidence] == [
        "conditional-access-mfa.pdf"
    ]
    assert result.linked_evidence[0].verification == "not_verified"
    # An uploaded file is not verified yet, so the statement-based flag stays.
    assert result.evidence_pending is True
    assert view.summary.final_with_evidence_pending == 1


def test_builder_marks_files_linked_after_the_review():
    before = _linked_file(
        "before.pdf", linked_at=datetime(2026, 1, 15, 11, 0, tzinfo=timezone.utc)
    )
    at_review = _linked_file("at-review.pdf", linked_at=FIXED_DT)
    after = _linked_file(
        "after.pdf", linked_at=datetime(2026, 1, 16, 9, 0, tzinfo=timezone.utc)
    )
    view = build_report_view(
        make_test_report_input(
            controls=[_accepted_control("PR.AA-03", [before, at_review, after])]
        ),
        FIXED_DT,
    )

    (result,) = view.results
    assert [(f.file_name, f.added_after_review) for f in result.linked_evidence] == [
        ("before.pdf", False),
        ("at-review.pdf", False),
        ("after.pdf", True),
    ]


def test_pdf_says_when_a_file_was_added_after_the_review():
    after = _linked_file(
        "after.pdf", linked_at=datetime(2026, 1, 16, 9, 0, tzinfo=timezone.utc)
    )
    view = build_report_view(
        make_test_report_input(controls=[_accepted_control("PR.AA-03", [after])]),
        FIXED_DT,
    )
    text = extract_pdf_text(render_report_pdf(view))

    assert "added after the review" in text
    # The upload time is shown with its time zone, like every other timestamp in the PDF.
    assert "uploaded 2026-01-16 09:00 UTC" in text


def test_builder_pending_control_does_not_expose_linked_evidence():
    view = build_report_view(
        make_test_report_input(
            controls=[_accepted_control("PR.AA-03", [_linked_file()], accepted=False)]
        ),
        FIXED_DT,
    )

    assert view.results == []
    assert "conditional-access-mfa.pdf" not in view.model_dump_json()


def test_pdf_lists_linked_evidence_as_not_verified():
    view = build_report_view(
        make_test_report_input(
            controls=[_accepted_control("PR.AA-03", [_linked_file()])]
        ),
        FIXED_DT,
    )
    text = extract_pdf_text(render_report_pdf(view))

    assert "conditional-access-mfa.pdf" in text
    assert "Not yet verified by Aligo" in text
    assert "118 KB" in text
    assert "No evidence on file." not in text


def test_pdf_result_with_no_evidence_shows_notice():
    ctrl = ControlInScope(
        code="PR.AA-01",
        title="Identities and credentials",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="aligo_consultant",
                author_name="Alice",
                control_status="implemented",
                explanation="No evidence provided.",
                evidence=[],
                created_at=FIXED_DT,
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)
    pdf_bytes = render_report_pdf(view)
    text = extract_pdf_text(pdf_bytes)

    assert "No evidence on file." in text


def test_pdf_with_demo_data_shows_notice():
    inp = make_test_report_input(is_demo_data=True)
    view = build_report_view(inp, FIXED_DT)
    pdf_bytes = render_report_pdf(view)
    text = extract_pdf_text(pdf_bytes)

    assert "DEMO DATA" in text


EVIDENCE_PENDING_PARAGRAPH = (
    "Results marked “evidence pending” were accepted by an Aligo consultant on the basis of the "
    "participant's statement; the supporting evidence has not been validated yet."
)


def test_pdf_preserves_spanish_characters():
    ctrl = ControlInScope(
        code="PR.AA-01",
        title="Identities and credentials",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation="Política de contraseñas con autenticación multifactor; ¿cobertura total? ¡Aún no!",
                created_at=FIXED_DT,
                review=ResultReview(
                    outcome="accepted",
                    reviewer_name="José Muñoz Güell",
                    reviewed_at=FIXED_DT,
                ),
            )
        ],
    )
    inp = ReportInput(
        organization=OrganizationInfo(
            id=MEMBER_ORG_ID,
            name="Compañía Ñandú Ltda.",
            sector="Financial services",
            size="51-250 employees",
        ),
        assessment=AssessmentInfo(
            id=KNOWN_ASSESSMENT_ID,
            title="Evaluación de Seguridad",
            framework="NIST CSF 2.0",
            kb_version="kb-1.0",
            status="completed",
            started_at=FIXED_DT,
        ),
        controls=[ctrl],
    )
    view = build_report_view(inp, FIXED_DT)
    pdf_bytes = render_report_pdf(view)
    text = extract_pdf_text(pdf_bytes)

    assert "Compañía Ñandú Ltda." in text
    assert "José Muñoz Güell" in text
    assert "autenticación" in text
    assert "¿cobertura total?" in text
    assert "¡Aún no!" in text


def test_pdf_with_evidence_pending_contains_notice_and_row():
    ctrl = ControlInScope(
        code="PR.AA-01",
        title="Identities and credentials",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation="Identities managed based on statement.",
                created_at=FIXED_DT,
                evidence_pending=True,
                review=ResultReview(
                    outcome="accepted",
                    reviewer_name="Consultant Alice",
                    reviewed_at=FIXED_DT,
                ),
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])
    view = build_report_view(inp, FIXED_DT)
    pdf_bytes = render_report_pdf(view)
    text = extract_pdf_text(pdf_bytes)

    # Only the Status cell uses parentheses; the paragraph uses quotes and the detail notice neither.
    assert "(evidence pending)" in text
    assert "Final results with evidence pending 1" in text
    assert EVIDENCE_PENDING_PARAGRAPH in text


def test_pdf_without_evidence_pending_does_not_contain_explanatory_paragraph():
    inp = make_test_report_input()
    view = build_report_view(inp, FIXED_DT)
    assert view.summary.final_with_evidence_pending == 0
    pdf_bytes = render_report_pdf(view)
    text = extract_pdf_text(pdf_bytes)

    assert EVIDENCE_PENDING_PARAGRAPH not in text
    assert "(evidence pending)" not in text
    # The summary row is always present, with a zero count.
    assert "Final results with evidence pending 0" in text


def test_pdf_assessment_status_label_rendered_instead_of_raw_value():
    inp = make_test_report_input()
    assert inp.assessment.status == "awaiting_review"
    view = build_report_view(inp, FIXED_DT)
    pdf_bytes = render_report_pdf(view)
    text = extract_pdf_text(pdf_bytes)

    assert "Awaiting review" in text
    assert "awaiting_review" not in text


# --- 4. API Tests ---


def test_api_no_auth_returns_401():
    app.dependency_overrides.pop(get_current_user, None)
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report"
    )
    assert response.status_code == 401


def test_api_non_member_org_returns_404():
    response = client.get(
        f"/api/v1/organizations/{NON_MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report"
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Assessment not found."


def test_api_member_unknown_assessment_returns_404():
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{UNKNOWN_ASSESSMENT_ID}/report"
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Assessment not found."


def test_api_member_known_assessment_pdf_returns_200():
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report.pdf"
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    content_disp = response.headers.get("content-disposition", "")
    assert "attachment" in content_disp
    assert f"agentic-grc-report-{KNOWN_ASSESSMENT_ID}.pdf" in content_disp
    assert response.content.startswith(b"%PDF")


def test_api_member_json_report_returns_200():
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report"
    )
    assert response.status_code == 200
    data = response.json()
    assert "results" in data
    assert "pending" in data
    assert any(p["code"] == "PR.AA-05" for p in data["pending"])
    assert not any(r["code"] == "PR.AA-05" for r in data["results"])


def test_api_report_preview_carries_the_gap_list_of_the_same_view():
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report"
    )
    assert response.status_code == 200
    data = response.json()
    gap_list = data["gap_list"]
    assert gap_list["generated_at"] == data["generated_at"]
    assert gap_list["pending_controls"] == data["summary"]["pending"]
    gap_statuses = {"partially_implemented", "not_implemented"}
    assert {gap["control_code"] for gap in gap_list["gaps"]} == {
        r["code"] for r in data["results"] if r["control_status"] in gap_statuses
    }


def test_api_report_export_carries_reviewed_gaps_without_pending_drafts():
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report.json"
    )
    assert response.status_code == 200
    exported = response.json()
    assert "gap_list" not in exported["report"]
    assert (
        exported["gap_list"]["pending_controls"]
        == exported["report"]["summary"]["pending"]
    )
    assert {gap["control_code"] for gap in exported["gap_list"]["gaps"]} == {
        result["code"]
        for result in exported["report"]["results"]
        if result["control_status"] in {"partially_implemented", "not_implemented"}
    }
    assert all(
        gap["control_code"] != "PR.AA-05" for gap in exported["gap_list"]["gaps"]
    )


def test_api_platform_admin_without_membership_returns_200():
    admin_user = FakeUser(id=uuid4(), is_platform_admin=True)
    app.dependency_overrides[get_current_user] = lambda: admin_user

    response = client.get(
        f"/api/v1/organizations/{NON_MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report"
    )
    assert response.status_code == 200


def test_api_invalid_uuid_returns_422():
    response = client.get(
        "/api/v1/organizations/not-a-valid-uuid/assessments/also-invalid/report"
    )
    assert response.status_code == 422


def test_api_member_known_assessment_json_export_returns_200():
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report.json"
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    content_disp = response.headers.get("content-disposition", "")
    assert "attachment" in content_disp
    assert f"agentic-grc-report-{KNOWN_ASSESSMENT_ID}.json" in content_disp
    data = json.loads(response.text)
    assert data["export_format"] == "agentic-grc.assessment-report"
    assert data["export_version"] == "1.7"


def test_json_export_report_matches_report_view():
    report_resp = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report"
    )
    export_resp = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report.json"
    )
    assert report_resp.status_code == 200
    assert export_resp.status_code == 200

    report_data = report_resp.json()
    export_report = export_resp.json()["report"]

    report_data.pop("generated_at", None)
    export_report.pop("generated_at", None)
    # The on-screen preview also carries the gap list (HU-17); the export is the report itself.
    report_data.pop("gap_list", None)
    report_data.pop("roadmap", None)  # AGRC-274: the roadmap is exported as CSV
    report_data.pop("remediation_by_risk", None)  # AGRC-281: derived from the gap list, in the PDF
    assert export_report == report_data


def test_roadmap_csv_matches_the_preview_roadmap():
    base = f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}"
    preview = client.get(f"{base}/report")
    exported = client.get(f"{base}/roadmap.csv")
    assert preview.status_code == 200
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("text/csv")
    assert "agentic-grc-roadmap-" in exported.headers["content-disposition"]

    rows = list(csv.reader(io.StringIO(exported.text.lstrip("\ufeff"))))
    assert rows[0][:3] == ["order", "phase", "control_code"]
    assert [row[2] for row in rows[1:]] == [
        action["control_code"] for action in preview.json()["roadmap"]["actions"]
    ]


def test_roadmap_csv_non_member_org_returns_404():
    response = client.get(
        f"/api/v1/organizations/{NON_MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/roadmap.csv"
    )
    assert response.status_code == 404


def test_json_export_keeps_pending_out_of_results():
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report.json"
    )
    assert response.status_code == 200
    report = response.json()["report"]
    assert any(p["code"] == "PR.AA-05" for p in report["pending"])
    assert not any(r["code"] == "PR.AA-05" for r in report["results"])


def test_json_export_no_auth_returns_401():
    app.dependency_overrides.pop(get_current_user, None)
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report.json"
    )
    assert response.status_code == 401


def test_json_export_non_member_org_returns_404():
    response = client.get(
        f"/api/v1/organizations/{NON_MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report.json"
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Assessment not found."


def test_json_export_unknown_assessment_returns_404():
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{UNKNOWN_ASSESSMENT_ID}/report.json"
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Assessment not found."


def test_json_export_never_contains_draft_text():
    draft_marker = "DRAFT-MARKER-123-SECRET"
    ctrl = ControlInScope(
        code="PR.AA-05",
        title="Access permissions",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation=draft_marker,
                created_at=FIXED_DT,
                review=None,
            )
        ],
    )
    inp = make_test_report_input(controls=[ctrl])

    class DraftReportSource:
        def load(
            self, db, organization_id: UUID, assessment_id: UUID
        ) -> ReportInput | None:
            return inp

    app.dependency_overrides[get_report_source] = lambda: DraftReportSource()
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report.json"
    )
    assert response.status_code == 200
    assert draft_marker not in response.text


def test_json_export_preserves_unicode():
    ctrl = ControlInScope(
        code="PR.AA-01",
        title="Identities and credentials",
        versions=[
            ResultVersion(
                version_no=1,
                author_actor="agent",
                control_status="implemented",
                explanation="Política de contraseñas con autenticación multifactor; ¿cobertura total? ¡Aún no!",
                created_at=FIXED_DT,
                review=ResultReview(
                    outcome="accepted",
                    reviewer_name="José Muñoz Güell",
                    reviewed_at=FIXED_DT,
                ),
            )
        ],
    )
    inp = ReportInput(
        organization=OrganizationInfo(
            id=MEMBER_ORG_ID,
            name="Compañía Ñandú Ltda.",
            sector="Financial services",
            size="51-250 employees",
        ),
        assessment=AssessmentInfo(
            id=KNOWN_ASSESSMENT_ID,
            title="Evaluación de Seguridad",
            framework="NIST CSF 2.0",
            kb_version="kb-1.0",
            status="completed",
            started_at=FIXED_DT,
        ),
        controls=[ctrl],
    )

    class SpanishReportSource:
        def load(
            self, db, organization_id: UUID, assessment_id: UUID
        ) -> ReportInput | None:
            return inp

    app.dependency_overrides[get_report_source] = lambda: SpanishReportSource()
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report.json"
    )
    assert response.status_code == 200
    raw_text = response.content.decode("utf-8")
    assert "Compañía Ñandú Ltda." in raw_text
    assert "José Muñoz Güell" in raw_text
    assert "autenticación" in raw_text
    assert "¿cobertura total?" in raw_text
    assert "¡Aún no!" in raw_text


def test_json_export_has_no_email_addresses():
    response = client.get(
        f"/api/v1/organizations/{MEMBER_ORG_ID}/assessments/{KNOWN_ASSESSMENT_ID}/report.json"
    )
    assert response.status_code == 200
    assert "@" not in response.text


# --- 5. Demo Source Tests ---


def test_demo_source_loads_expected_structure():
    class FakeSector:
        label = "Financial services"

    class FakeSize:
        label = "51-250 employees"

    class FakeOrg:
        name = "Demo Corp"
        industry_sector = FakeSector()
        organization_size = FakeSize()

    class FakeDB:
        def get(self, model, ident):
            if ident == MEMBER_ORG_ID:
                return FakeOrg()
            return None

    source = DemoReportSource()
    data = source.load(FakeDB(), MEMBER_ORG_ID, DEMO_ASSESSMENT_ID)
    assert data is not None

    view = build_report_view(data, FIXED_DT)

    result_codes = [r.code for r in view.results]
    pending_codes = [p.code for p in view.pending]
    exclusion_codes = [e.code for e in view.exclusions]

    assert result_codes == ["PR.AA-01", "PR.AA-03"]
    assert pending_codes == ["DE.CM-01", "ID.AM-01", "PR.AA-05"]
    assert exclusion_codes == ["PR.PS-06"]


def test_demo_source_unknown_assessment_returns_none():
    class FakeDB:
        def get(self, model, ident):
            return None

    source = DemoReportSource()
    res = source.load(FakeDB(), MEMBER_ORG_ID, uuid4())
    assert res is None


# --- 6. Composite Source Tests ---


def test_composite_source_disallows_demo_outside_allowed():
    source = CompositeReportSource(allow_demo=False)
    res = source.load(None, MEMBER_ORG_ID, DEMO_ASSESSMENT_ID)
    assert res is None


def test_composite_source_allows_demo_when_enabled():
    class FakeSector:
        label = "Financial services"

    class FakeSize:
        label = "51-250 employees"

    class FakeOrg:
        name = "Demo Corp"
        industry_sector = FakeSector()
        organization_size = FakeSize()

    class FakeDB:
        def get(self, model, ident):
            if ident == MEMBER_ORG_ID:
                return FakeOrg()
            return None

    source = CompositeReportSource(allow_demo=True)
    res = source.load(FakeDB(), MEMBER_ORG_ID, DEMO_ASSESSMENT_ID)
    assert res is not None
    assert res.is_demo_data is True
    assert res.organization.name == "Demo Corp"


def test_composite_source_delegates_non_demo_to_db_source(monkeypatch):
    sentinel = make_test_report_input()
    source = CompositeReportSource(allow_demo=True)

    def fake_db_load(self, db, org_id, assess_id):
        return sentinel

    monkeypatch.setattr(DbReportSource, "load", fake_db_load)
    res = source.load(None, MEMBER_ORG_ID, KNOWN_ASSESSMENT_ID)
    assert res is sentinel


def test_get_report_source_default_settings_disallows_demo(monkeypatch):
    class FakeSector:
        label = "Financial services"

    class FakeSize:
        label = "51-250 employees"

    class FakeOrg:
        name = "Demo Corp"
        industry_sector = FakeSector()
        organization_size = FakeSize()

    class FakeDB:
        def get(self, model, ident):
            if ident == MEMBER_ORG_ID:
                return FakeOrg()
            return None

    dev_settings = Settings(_env_file=None, app_environment="development")
    monkeypatch.setattr(
        "app.services.reports.source.get_settings", lambda: dev_settings
    )

    source = get_report_source()
    res = source.load(FakeDB(), MEMBER_ORG_ID, DEMO_ASSESSMENT_ID)
    assert res is None


def test_get_report_source_allow_demo_report_returns_demo_data(monkeypatch):
    class FakeSector:
        label = "Financial services"

    class FakeSize:
        label = "51-250 employees"

    class FakeOrg:
        name = "Demo Corp"
        industry_sector = FakeSector()
        organization_size = FakeSize()

    class FakeDB:
        def get(self, model, ident):
            if ident == MEMBER_ORG_ID:
                return FakeOrg()
            return None

    dev_settings = Settings(
        _env_file=None, app_environment="development", allow_demo_report=True
    )
    monkeypatch.setattr(
        "app.services.reports.source.get_settings", lambda: dev_settings
    )

    source = get_report_source()
    res = source.load(FakeDB(), MEMBER_ORG_ID, DEMO_ASSESSMENT_ID)
    assert res is not None
    assert res.is_demo_data is True
    assert res.organization.name == "Demo Corp"


def test_settings_production_refuses_allow_demo_report():
    with pytest.raises(ValidationError, match="ALLOW_DEMO_REPORT"):
        Settings(
            _env_file=None,
            app_environment="production",
            allow_demo_report=True,
            app_base_url="https://app.example.com",
            supabase_url="https://project.example.supabase.co/",
            supabase_publishable_key="sb_publishable_public-key",
            supabase_secret_key="sb_secret_server-key",
            smtp_host="smtp.example.com",
            smtp_sender_email="noreply@example.com",
            smtp_starttls=True,
        )



@pytest.mark.parametrize("author", ["agent", "aligo_consultant"])
@pytest.mark.parametrize("verified", [False, True])
def test_evidence_request_explanation_is_historical_in_report_and_exports(
    author, verified
):
    from app.services.result_explanations import HISTORICAL_EVIDENCE_NOTICE

    original = "Evidence was requested and is still to be validated."
    version = ResultVersion(
        version_no=1,
        author_actor=author,
        control_status="implemented",
        explanation=original,
        created_at=FIXED_DT,
        evidence_pending=True,
        review=ResultReview(
            outcome="accepted", reviewer_name="QA", reviewed_at=FIXED_DT
        )
        if author == "agent"
        else None,
        author_name="QA",
    )
    control = ControlInScope(
        code="PR.AA-03",
        title="Authentication",
        versions=[version],
        linked_evidence=[
            LinkedEvidenceFile(
                id=uuid4(),
                file_name="qa.txt",
                file_type="TXT",
                size_bytes=1,
                sha256="a" * 64,
                uploaded_at=FIXED_DT,
                linked_at=FIXED_DT,
                verification="verified" if verified else "not_verified",
                verified_at=FIXED_DT if verified else None,
            )
        ],
    )
    view = build_report_view(
        make_test_report_input(controls=[control]), generated_at=FIXED_DT
    )
    final = view.results[0]
    assert final.explanation.startswith(HISTORICAL_EVIDENCE_NOTICE)
    assert original in final.explanation
    assert final.evidence_pending is (not verified)
    assert version.explanation == original
    assert (
        view.model_dump(mode="json")["results"][0]["explanation"] == final.explanation
    )
    with pdfplumber.open(BytesIO(render_report_pdf(view))) as pdf:
        text = " ".join(page.extract_text() or "" for page in pdf.pages)
    assert "Recorded explanation at assessment time (historical)." in text
    assert original in " ".join(text.split())

    # Withdrawal restores pending state without mutating the stored reasoning.
    control.linked_evidence = []
    again = build_report_view(
        make_test_report_input(controls=[control]), generated_at=FIXED_DT
    )
    assert again.results[0].evidence_pending is True
    assert again.results[0].explanation == final.explanation
