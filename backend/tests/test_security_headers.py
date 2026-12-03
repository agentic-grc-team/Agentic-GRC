from fastapi.testclient import TestClient

from app.main import app


def test_api_responses_are_not_cacheable_or_frameable():
    client = TestClient(app)
    for path, status in (
        ("/api/v1/health", 200),
        ("/api/v1/nonexistent-agrc-security-test", 404),
    ):
        response = client.get(path)
        assert response.status_code == status
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["x-frame-options"] == "DENY"


def test_api_policy_does_not_change_docs_or_enable_cross_origin_access():
    client = TestClient(app)
    assert "x-frame-options" not in client.get("/docs").headers
    response = client.get("/api/v1/health", headers={"Origin": "https://untrusted.example"})
    assert "access-control-allow-origin" not in response.headers
