import argparse

import pytest

from scripts.local_qa import local_environment, qa_database


@pytest.mark.parametrize("name", ["postgres", "agentic_grc", "agrc_qa_", "agrc_qa_bad; DROP"])
def test_qa_database_rejects_nonisolated_or_invalid_names(name):
    with pytest.raises(argparse.ArgumentTypeError):
        qa_database(name)


def test_local_environment_replaces_remote_database_and_real_data_settings(monkeypatch):
    monkeypatch.setenv("DB_HOST", "remote.example")
    monkeypatch.setenv("DB_PASSWORD", "remote-placeholder")
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    monkeypatch.setenv("INTERVIEW_DATA_MODE", "real")
    monkeypatch.setenv("MS365_DATA_MODE", "graph")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "remote-placeholder")
    monkeypatch.setenv("SMTP_HOST", "smtp.remote.example")
    env = local_environment("agrc_qa_feature_257", 15432, "local-placeholder", 4181)
    assert env["DB_HOST"] == "127.0.0.1"
    assert env["DB_PORT"] == "15432"
    assert env["DB_NAME"] == "agrc_qa_feature_257"
    assert env["DB_USER"] == "postgres"
    assert env["DB_PASSWORD"] == "local-placeholder"
    assert env["DB_SSLMODE"] == "disable"
    assert env["APP_ENVIRONMENT"] == "development"
    assert env["INTERVIEW_DATA_MODE"] == "synthetic"
    assert env["MS365_DATA_MODE"] == "disabled"
    assert env["SUPABASE_SECRET_KEY"] == "local-qa-disabled"
    assert env["SMTP_HOST"] == "127.0.0.1"
    assert env["SMTP_PORT"] == "1"
    assert env["AUTH_MIRROR_LOCAL_IDENTITIES"] == "true"
    assert env["APP_BASE_URL"] == "http://localhost:4181"
