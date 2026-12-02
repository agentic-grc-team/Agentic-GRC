import argparse
import subprocess

import pytest

from scripts.local_qa import docker_preflight, local_environment, qa_database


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


@pytest.mark.parametrize("command", ["port", "exec"])
def test_docker_preflight_reports_unavailable_container(monkeypatch, capsys, command):
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, ["docker", *args], stderr="internal details")

    monkeypatch.setattr("scripts.local_qa.docker", fail)
    with pytest.raises(SystemExit) as exc:
        docker_preflight(argparse.ArgumentParser(), command, "missing-container")
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert f"Docker {command} failed" in error
    assert "internal details" not in error


def test_docker_preflight_reports_missing_cli(monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise FileNotFoundError("docker")

    monkeypatch.setattr("scripts.local_qa.docker", fail)
    with pytest.raises(SystemExit) as exc:
        docker_preflight(argparse.ArgumentParser(), "port", "qa")
    assert exc.value.code == 2
    assert "Docker CLI not found" in capsys.readouterr().err


def test_docker_preflight_returns_captured_output(monkeypatch):
    def succeed(*args, **kwargs):
        assert args == ("port", "qa", "5432/tcp")
        assert kwargs == {"capture": True}
        return "127.0.0.1:15432"

    monkeypatch.setattr("scripts.local_qa.docker", succeed)
    assert docker_preflight(argparse.ArgumentParser(), "port", "qa", "5432/tcp") == "127.0.0.1:15432"
