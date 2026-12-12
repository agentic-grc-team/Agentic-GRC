"""AGRC-236/237/238: one authorization matrix over every organization-scoped API route.

Each route lists the organization roles allowed to call it. For every route the matrix checks that:

* a member of another organization gets 403/404 (organization isolation);
* a member who puts another organization's assessment under their own organization gets 404
  (assessment isolation: the assessment id is checked against the path's organization);
* an active member whose role is not allowed gets 403/404 (role enforcement in the backend, not only
  in the frontend);
* a suspended member gets 403/404 (membership changes apply on the next request).

Only denials are asserted here; the allowed cases are covered by each feature's own tests. A route
added to the API without an entry here fails ``test_every_scoped_route_is_in_the_matrix``.
"""

import uuid
from dataclasses import dataclass
from types import SimpleNamespace

import httpx
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.api.v1.endpoints.tenant_snapshots import get_graph_transport
from app.db.models import OrganizationMembership
from app.db.session import get_engine
from app.main import app
from app.security.auth import get_current_user
from tests.test_expert_review_db import make_review_context, make_user

DENIED = {403, 404}
ADMIN = frozenset({"administrator"})
EXPERTS = frozenset({"administrator", "consultant"})
MEMBERS = frozenset({"administrator", "consultant", "representative"})
REPRESENTATIVE = frozenset({"representative"})
GENERATORS = frozenset({"consultant", "representative"})

ASSESSMENT = "/api/v1/organizations/{org}/assessments/{assessment}"
ORGANIZATION = "/api/v1/organizations/{org}"


@dataclass(frozen=True)
class Route:
    method: str
    path: str  # FastAPI route path, as the app registers it
    url: str  # template filled with {org}, {assessment}, {control}, {result}, {any}
    roles: frozenset
    json: dict | None = None
    assessment_scoped: bool = True

    @property
    def key(self) -> str:
        return f"{self.method} {self.path}"


def _turn_body() -> dict:
    return {
        "session_id": str(uuid.uuid4()),
        "content": "We use MFA.",
        "replies_to_turn_id": str(uuid.uuid4()),
        "client_request_id": str(uuid.uuid4()),
    }


AP = "/api/v1/organizations/{organization_id}/assessments/{assessment_id}"
OP = "/api/v1/organizations/{organization_id}"

MATRIX = [
    # Organization administration
    Route("PATCH", OP, ORGANIZATION, ADMIN, json={"name": "Renamed"}, assessment_scoped=False),
    Route("POST", f"{OP}/invitations", f"{ORGANIZATION}/invitations", ADMIN,
          json={"email": "new@example.com", "role": "consultant", "delivery": "in_app"}, assessment_scoped=False),
    Route("GET", f"{OP}/members", f"{ORGANIZATION}/members", ADMIN, assessment_scoped=False),
    Route("PATCH", f"{OP}/members/{{membership_id}}", f"{ORGANIZATION}/members/{{any}}", ADMIN,
          json={"role": "consultant"}, assessment_scoped=False),
    Route("DELETE", f"{OP}/members/{{membership_id}}", f"{ORGANIZATION}/members/{{any}}", ADMIN,
          assessment_scoped=False),
    # Assessments
    Route("POST", f"{OP}/assessments", f"{ORGANIZATION}/assessments", EXPERTS,
          json={"title": "Matrix check"}, assessment_scoped=False),
    Route("GET", f"{OP}/assessments", f"{ORGANIZATION}/assessments", MEMBERS, assessment_scoped=False),
    Route("GET", AP, ASSESSMENT, MEMBERS),
    Route("GET", f"{AP}/scope", f"{ASSESSMENT}/scope", MEMBERS),
    Route("GET", f"{AP}/controls", f"{ASSESSMENT}/controls", MEMBERS),
    # Interview (both roles answer)
    Route("POST", f"{AP}/interview", f"{ASSESSMENT}/interview", MEMBERS, json={}),
    Route("GET", f"{AP}/interview", f"{ASSESSMENT}/interview", MEMBERS),
    Route("GET", f"{AP}/interview/status", f"{ASSESSMENT}/interview/status", MEMBERS),
    Route("POST", f"{AP}/interview/turns", f"{ASSESSMENT}/interview/turns", MEMBERS, json=_turn_body()),
    # Internal reasoning: never for the representative (HU-03, HU-25)
    Route("GET", f"{AP}/traces", f"{ASSESSMENT}/traces", EXPERTS),
    Route("GET", f"{AP}/traces/export", f"{ASSESSMENT}/traces/export", EXPERTS),
    Route("GET", f"{AP}/controls/{{control_code}}/trace", f"{ASSESSMENT}/controls/PR.AA-03/trace", EXPERTS),
    # Reports and exports: every member reads; only experts sign and revoke
    Route("GET", f"{AP}/report", f"{ASSESSMENT}/report", MEMBERS),
    Route("GET", f"{AP}/report.pdf", f"{ASSESSMENT}/report.pdf", MEMBERS),
    Route("GET", f"{AP}/report.json", f"{ASSESSMENT}/report.json", MEMBERS),
    Route("GET", f"{AP}/report/signature/{{report_id}}/json.zip",
          f"{ASSESSMENT}/report/signature/{{any}}/json.zip", MEMBERS),
    Route("GET", f"{AP}/roadmap.csv", f"{ASSESSMENT}/roadmap.csv", MEMBERS),
    # Cynomi-shaped export (HU-22): a consultant tool for importing into Aligo's platform
    Route("GET", f"{AP}/export/cynomi.json", f"{ASSESSMENT}/export/cynomi.json", EXPERTS),
    Route("GET", f"{AP}/comparison/candidates", f"{ASSESSMENT}/comparison/candidates", MEMBERS),
    Route("GET", f"{AP}/posture-trend", f"{ASSESSMENT}/posture-trend", MEMBERS),
    Route("GET", f"{AP}/comparison", f"{ASSESSMENT}/comparison?previous={{any}}", MEMBERS),
    Route("GET", f"{AP}/report/signature", f"{ASSESSMENT}/report/signature", MEMBERS),
    Route("POST", f"{AP}/report/finalize", f"{ASSESSMENT}/report/finalize", EXPERTS),
    Route("POST", f"{AP}/report/signature/{{report_id}}/revoke", f"{ASSESSMENT}/report/signature/{{any}}/revoke",
          EXPERTS, json={"reason": "Matrix check"}),
    # Gaps and remediation
    Route("GET", f"{AP}/gaps", f"{ASSESSMENT}/gaps", MEMBERS),
    Route("GET", f"{AP}/gaps/runs", f"{ASSESSMENT}/gaps/runs", MEMBERS),
    Route("POST", f"{AP}/gaps/regenerate", f"{ASSESSMENT}/gaps/regenerate", EXPERTS),
    Route("PUT", f"{AP}/gaps/{{control_code}}/priority", f"{ASSESSMENT}/gaps/PR.AA-01/priority", EXPERTS,
          json={"priority": "High", "reason": "Authorization matrix"}),
    # Document answers (HU-12, HU-13): only the representative decides
    Route("GET", f"{AP}/passage-matches", f"{ASSESSMENT}/passage-matches", MEMBERS),
    Route("POST", f"{AP}/answer-proposals:generate", f"{ASSESSMENT}/answer-proposals:generate", GENERATORS),
    Route("GET", f"{AP}/answer-proposals", f"{ASSESSMENT}/answer-proposals", MEMBERS),
    Route("POST", f"{AP}/answer-proposals/{{proposal_id}}/decision",
          f"{ASSESSMENT}/answer-proposals/{{any}}/decision", REPRESENTATIVE, json={"action": "confirm"}),
    # Microsoft 365 configuration evidence (lists tenant users and admins)
    Route("POST", f"{AP}/tenant-snapshots", f"{ASSESSMENT}/tenant-snapshots", EXPERTS),
    Route("GET", f"{AP}/tenant-snapshots", f"{ASSESSMENT}/tenant-snapshots", EXPERTS),
    Route("GET", f"{AP}/tenant-snapshots/{{snapshot_id}}", f"{ASSESSMENT}/tenant-snapshots/{{any}}", EXPERTS),
    Route("GET", f"{AP}/tenant-checks", f"{ASSESSMENT}/tenant-checks", EXPERTS),
    # Normalized evidence and contradictions
    Route("GET", f"{AP}/evidence-items", f"{ASSESSMENT}/evidence-items", EXPERTS),
    Route("GET", f"{AP}/contradictions", f"{ASSESSMENT}/contradictions", EXPERTS),
    # Uploaded evidence: organization in the query or body, not the path
    Route("GET", "/api/v1/evidence/", "/api/v1/evidence/?organization_id={org}&assessment_id={assessment}", MEMBERS),
    Route("GET", "/api/v1/evidence/links", "/api/v1/evidence/links?organization_id={org}&assessment_id={assessment}",
          MEMBERS),
    Route("POST", "/api/v1/evidence/{evidence_id}/controls", "/api/v1/evidence/{any}/controls", MEMBERS,
          json={"organization_id": "{org}", "assessment_control_id": "{control}"}),
    Route("DELETE", "/api/v1/evidence/{evidence_id}/controls/{assessment_control_id}",
          "/api/v1/evidence/{any}/controls/{control}?organization_id={org}", MEMBERS),
    # Expert review of agent results: addressed by result id only
    Route("GET", "/api/v1/expert-reviews/{result_id}/trace", "/api/v1/expert-reviews/{result}/trace", EXPERTS),
    Route("GET", "/api/v1/expert-reviews/{result_id}/evidence", "/api/v1/expert-reviews/{result}/evidence", EXPERTS),
    Route("GET", "/api/v1/expert-reviews/{result_id}/evidence/{evidence_file_id}/file",
          "/api/v1/expert-reviews/{result}/evidence/{any}/file", EXPERTS),
    Route("PUT", "/api/v1/expert-reviews/{result_id}/evidence/{evidence_file_id}/verification",
          "/api/v1/expert-reviews/{result}/evidence/{any}/verification", EXPERTS, json={"note": "Matrix check"}),
    Route("DELETE", "/api/v1/expert-reviews/{result_id}/evidence/{evidence_file_id}/verification",
          "/api/v1/expert-reviews/{result}/evidence/{any}/verification", EXPERTS),
    Route("POST", "/api/v1/expert-reviews/{result_id}/decision", "/api/v1/expert-reviews/{result}/decision", EXPERTS,
          json={"outcome": "accepted", "comment": "Matrix check"}),
]

# Routes outside the matrix, and why.
NOT_ORGANIZATION_SCOPED = {
    "GET /api/v1/health": "public liveness check",
    "GET /api/v1/auth/me": "the caller's own profile",
    "POST /api/v1/auth/accept-invitation": "single-use invitation token",
    "GET /api/v1/reference-data/industry-sectors": "shared catalog",
    "GET /api/v1/reference-data/organization-sizes": "shared catalog",
    "GET /api/v1/reference-data/knowledge-bases": "shared catalog",
    "POST /api/v1/organizations": "creates a new organization (platform admins)",
    "GET /api/v1/organizations": "lists only the caller's organizations (test_cross_organization_api)",
    "GET /api/v1/organizations/{organization_id}": "covered in test_cross_organization_api",
    "GET /api/v1/organizations/me/invitations": "the caller's own invitations",
    "POST /api/v1/organizations/invitations/{invitation_id}/accept": "invitation addressed to the caller's email",
    "POST /api/v1/evidence/": "multipart upload, covered in test_cross_organization_api and test_evidence_memberships",
    "GET /api/v1/expert-reviews/pending": "filtered to the caller's organizations (test_cross_organization_api)",
    "GET /api/v1/expert-reviews/reviewed": "filtered to active expert memberships in list_reviewed_results",
    "GET /api/v1/reports/verify/{report_id}": "public verification of a signed report",
    "POST /api/v1/reports/verify/{report_id}": "public verification of a signed report",
}


def _app_routes():
    def walk(routes, prefix=""):
        for route in routes:
            if isinstance(route, APIRoute):
                yield prefix + route.path, route
                continue
            nested = getattr(route, "original_router", None) or getattr(route, "router", None)
            if nested is not None:
                # FastAPI keeps the include_router prefix on the include context, not on the route.
                context = getattr(route, "include_context", None)
                include_prefix = getattr(context, "prefix", None) or getattr(route, "prefix", "") or ""
                yield from walk(nested.routes, prefix + include_prefix)

    for path, route in walk(app.routes):
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            yield f"{method} {path}"


def test_every_scoped_route_is_in_the_matrix():
    known = {route.key for route in MATRIX} | set(NOT_ORGANIZATION_SCOPED)
    registered = set(_app_routes())
    assert registered - known == set(), "Add these routes to MATRIX or NOT_ORGANIZATION_SCOPED"
    assert known - registered == set(), "These matrix entries no longer match a route"


@pytest.fixture
def db():
    try:
        connection = get_engine().connect()
    except (OSError, SQLAlchemyError, RuntimeError):
        pytest.skip("PostgreSQL is unavailable for integration tests.")
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    transaction.rollback()
    connection.close()


def _add_member(db, organization, role, status="active"):
    user = make_user(db)
    db.add(OrganizationMembership(organization_id=organization.id, user_id=user.id, role=role, status=status))
    db.flush()
    return user


@pytest.fixture
def world(db):
    org_a, consultant_a, assessment_a, control_a, result_a, _ = make_review_context(db)
    org_b, consultant_b, assessment_b, control_b, result_b, _ = make_review_context(db)
    return SimpleNamespace(
        org_a=org_a, assessment_a=assessment_a, control_a=control_a, result_a=result_a,
        org_b=org_b, assessment_b=assessment_b, control_b=control_b, result_b=result_b,
        members_a={
            "administrator": _add_member(db, org_a, "administrator"),
            "consultant": consultant_a,
            "representative": _add_member(db, org_a, "representative"),
        },
        suspended_a={
            role: _add_member(db, org_a, role, status="suspended")
            for role in ("administrator", "consultant", "representative")
        },
    )


class _NoNetwork(httpx.BaseTransport):
    def handle_request(self, request):
        raise AssertionError(f"An authorization check let a request reach {request.url}")


@pytest.fixture
def call(db):
    saved = dict(app.dependency_overrides)
    app.dependency_overrides[get_db_session] = lambda: db
    app.dependency_overrides[get_graph_transport] = lambda: _NoNetwork()
    client = TestClient(app, raise_server_exceptions=False)

    def _call(user, route: Route, *, org, assessment, control, result):
        values = {
            "org": str(org.id), "assessment": str(assessment.id), "control": str(control.id),
            "result": str(result.id), "any": str(uuid.uuid4()),
        }
        url = route.url.format(**values)
        body = None
        if route.json is not None:
            body = {k: (v.format(**values) if isinstance(v, str) else v) for k, v in route.json.items()}
        app.dependency_overrides[get_current_user] = lambda: user
        headers = {"Idempotency-Key": str(uuid.uuid4())}
        return client.request(route.method, url, json=body, headers=headers)

    try:
        yield _call
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved)


def _ids(route: Route) -> str:
    return route.key.replace("/api/v1", "")


@pytest.mark.parametrize("route", MATRIX, ids=_ids)
def test_member_of_another_organization_is_denied(world, call, route):
    """A consultant of organization A reaches for organization B's data through B's own ids."""
    response = call(
        world.members_a["consultant"], route,
        org=world.org_b, assessment=world.assessment_b, control=world.control_b, result=world.result_b,
    )
    assert response.status_code in DENIED, response.text
    assert str(world.assessment_b.id) not in response.text


@pytest.mark.parametrize("route", [r for r in MATRIX if r.assessment_scoped], ids=_ids)
def test_foreign_assessment_under_own_organization_is_not_found(world, call, route):
    """Organization A's administrator puts organization B's assessment and control under A's path."""
    response = call(
        world.members_a["administrator"], route,
        org=world.org_a, assessment=world.assessment_b, control=world.control_b, result=world.result_b,
    )
    assert response.status_code in DENIED, response.text
    assert str(world.assessment_b.id) not in response.text


ROLE_DENIALS = [
    pytest.param(route, role, id=f"{role}-{_ids(route)}")
    for route in MATRIX
    for role in ("administrator", "consultant", "representative")
    if role not in route.roles
]


@pytest.mark.parametrize(("route", "role"), ROLE_DENIALS)
def test_role_without_permission_is_denied(world, call, route, role):
    """The backend enforces the role, whatever the frontend shows (AGRC-238)."""
    response = call(
        world.members_a[role], route,
        org=world.org_a, assessment=world.assessment_a, control=world.control_a, result=world.result_a,
    )
    assert response.status_code in DENIED, response.text


SUSPENDED = [
    pytest.param(route, role, id=f"{role}-{_ids(route)}")
    for route in MATRIX
    for role in sorted(route.roles)
]


@pytest.mark.parametrize(("route", "role"), SUSPENDED)
def test_suspended_member_is_denied(world, call, route, role):
    """A suspended membership grants nothing, even for a role the route allows (AGRC-243)."""
    response = call(
        world.suspended_a[role], route,
        org=world.org_a, assessment=world.assessment_a, control=world.control_a, result=world.result_a,
    )
    assert response.status_code in DENIED, response.text
