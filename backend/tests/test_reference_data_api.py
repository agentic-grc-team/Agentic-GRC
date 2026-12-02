"""API tests for the knowledge-base versions an assessment can be started with (AGRC-172)."""

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.v1.dependencies import get_db_session
from app.main import app
from app.schemas.assessments import DEFAULT_KB_VERSION
from app.security.auth import get_current_user
from app.services.knowledge_bases import KB_FILES, InvalidKnowledgeBase

client = TestClient(app)
URL = "/api/v1/reference-data/knowledge-bases"


def no_database():
    # The endpoint reads files only; login still asks for a session, so no database is needed.
    yield None


@pytest.fixture(autouse=True)
def signed_in():
    """A signed-in user for every test, then restore what other test files set."""
    saved_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db_session] = no_database
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid.uuid4(), is_platform_admin=False
    )
    yield
    app.dependency_overrides.clear()
    app.dependency_overrides.update(saved_overrides)


def test_lists_every_registered_version_in_registration_order():
    response = client.get(URL)

    assert response.status_code == 200
    assert [option["kb_version"] for option in response.json()] == list(KB_FILES)


def test_describes_the_demo_and_the_mvp_scope():
    options = {option["kb_version"]: option for option in client.get(URL).json()}

    assert options["demo-0.2"] == {
        "kb_version": "demo-0.2",
        "title": "Demo: identity and access",
        "is_default": True,
        "is_provisional": True,
        "question_count": 3,
        "control_count": 3,
    }
    assert options["csf-0.3"] == {
        "kb_version": "csf-0.3",
        "title": "NIST CSF 2.0 MVP scope",
        "is_default": False,
        "is_provisional": True,
        "question_count": 35,
        "control_count": 22,
    }


def test_exactly_one_version_is_the_default_and_it_is_the_one_new_assessments_get():
    defaults = [option["kb_version"] for option in client.get(URL).json() if option["is_default"]]

    assert defaults == [DEFAULT_KB_VERSION]


def test_an_unreadable_question_file_returns_503(monkeypatch):
    def broken():
        raise InvalidKnowledgeBase("kb_csf_0_3.yaml declares kb_version 'csf-0.2'.")

    monkeypatch.setattr("app.api.v1.endpoints.reference_data.knowledge_base_summaries", broken)

    response = client.get(URL)

    assert response.status_code == 503
    assert response.json()["detail"] == "The assessment knowledge bases are unavailable."


def test_request_without_login_is_unauthorized():
    app.dependency_overrides.pop(get_current_user)

    response = client.get(URL)

    assert response.status_code == 401
