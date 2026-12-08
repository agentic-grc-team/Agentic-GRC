"""Builds the interview model client from the deployment settings (ADR 0005).

Every part of the backend that talks to the model goes through `llm_from_settings`, so the
provider is chosen in one place and there is no automatic switch between providers.
"""

from __future__ import annotations

from app.agent import llm as llm_clients
from app.agent.llm import LLM


def llm_from_settings(settings) -> LLM:
    """The client for the configured provider; `settings` is `app.core.config.Settings`.

    The classes are looked up on the module at call time so tests can replace them.
    """
    if settings.agrc_llm_provider == "gemini":
        return llm_clients.GeminiLLM(
            settings.agrc_gemini_model,
            settings.gemini_key,
            settings.agrc_llm_timeout_s,
            settings.agrc_llm_retries,
            max_output_tokens=settings.agrc_gemini_max_output_tokens,
            thinking_level=settings.agrc_gemini_thinking_level,
        )
    return llm_clients.OllamaLLM(
        settings.agrc_llm_model,
        settings.agrc_ollama_host,
        settings.agrc_llm_timeout_s,
        settings.agrc_llm_retries,
        keep_alive=settings.agrc_llm_keep_alive,
        num_predict=settings.agrc_llm_num_predict,
        api_key=settings.ollama_api_key,
    )


def configured_model_name(settings) -> str:
    if settings.agrc_llm_provider == "gemini":
        return settings.agrc_gemini_model
    return settings.agrc_llm_model
