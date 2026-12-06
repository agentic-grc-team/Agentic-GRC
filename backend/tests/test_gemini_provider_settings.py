"""ADR 0005: Gemini is used only when selected, with its approvals, and for synthetic data only."""

import pytest
from pydantic import ValidationError

from app.agent import providers
from app.core.config import Settings

KEY = "gemini-key-must-not-leak"
GEMINI = {
    "agrc_llm_provider": "gemini",
    "gemini_api_key": KEY,
    "interview_external_transfer_approved": True,
    "interview_topology_documented": True,
}


def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_ollama_is_the_default_provider():
    settings = _settings()
    assert settings.agrc_llm_provider == "ollama"
    assert settings.hosted_model_in_use is False
    assert providers.configured_model_name(settings) == settings.agrc_llm_model


def test_gemini_with_key_approvals_and_synthetic_data_is_accepted():
    settings = _settings(**GEMINI)
    assert settings.gemini_key == KEY
    assert settings.hosted_model_in_use is True
    assert providers.configured_model_name(settings) == settings.agrc_gemini_model


def test_gemini_key_is_trimmed_and_hidden():
    settings = _settings(**{**GEMINI, "gemini_api_key": f" {KEY}\n"})
    assert settings.gemini_key == KEY
    assert KEY not in repr(settings)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"gemini_api_key": None}, "GEMINI_API_KEY"),
        ({"gemini_api_key": "   "}, "GEMINI_API_KEY"),
        ({"interview_external_transfer_approved": False}, "INTERVIEW_EXTERNAL_TRANSFER_APPROVED"),
        ({"interview_topology_documented": False}, "INTERVIEW_TOPOLOGY_DOCUMENTED"),
        (
            {"interview_data_mode": "approved_anonymized", "interview_anonymized_data_approved": True},
            "synthetic data only",
        ),
    ],
)
def test_gemini_is_refused_without_its_conditions(overrides, message):
    with pytest.raises(ValidationError, match=message):
        _settings(**{**GEMINI, **overrides})


def test_a_key_alone_does_not_select_gemini():
    settings = _settings(gemini_api_key=KEY)
    assert settings.agrc_llm_provider == "ollama"
    assert settings.hosted_model_in_use is False


def test_blank_thinking_level_leaves_the_model_default():
    assert _settings(**GEMINI, agrc_gemini_thinking_level="").agrc_gemini_thinking_level is None


def test_remote_ollama_counts_as_hosted():
    settings = _settings(
        agrc_ollama_host="https://models.example.org",
        agrc_ollama_api_key="token",
        interview_external_transfer_approved=True,
        interview_topology_documented=True,
    )
    assert settings.hosted_model_in_use is True


def test_factory_builds_the_selected_client(monkeypatch):
    built = {}

    class Recorder:
        def __init__(self, *args, **kwargs):
            built["args"], built["kwargs"] = args, kwargs

    monkeypatch.setattr("app.agent.llm.GeminiLLM", Recorder)
    settings = _settings(**GEMINI, agrc_gemini_model="gemini-x", agrc_llm_timeout_s=30)
    providers.llm_from_settings(settings)
    assert built["args"] == ("gemini-x", KEY, 30, settings.agrc_llm_retries)
    assert built["kwargs"] == {"max_output_tokens": 2048, "thinking_level": "low"}


def test_factory_builds_ollama_by_default(monkeypatch):
    built = []
    monkeypatch.setattr("app.agent.llm.OllamaLLM", lambda *a, **k: built.append(a) or "ollama")
    monkeypatch.setattr("app.agent.llm.GeminiLLM", lambda *a, **k: pytest.fail("Gemini built"))
    assert providers.llm_from_settings(_settings(gemini_api_key=KEY)) == "ollama"
    assert built
