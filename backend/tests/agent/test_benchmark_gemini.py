"""ADR 0005: the benchmark runs gemini/<model> on the Gemini API next to the Ollama models."""

import scripts.benchmark_models as bm
from app.agent.config import Settings


def test_env_file_gives_only_the_named_values(tmp_path):
    env = tmp_path / "backend.env"
    env.write_text(
        "SUPABASE_SECRET_KEY=never-read\n# GEMINI_API_KEY=commented\nGEMINI_API_KEY='abc'\n"
        "AGRC_GEMINI_THINKING_LEVEL=minimal\n",
        encoding="utf-8",
    )
    values = bm.read_env_values(str(env), ("GEMINI_API_KEY", "AGRC_GEMINI_THINKING_LEVEL"))
    assert values == {"GEMINI_API_KEY": "abc", "AGRC_GEMINI_THINKING_LEVEL": "minimal"}


def test_gemini_prefix_builds_a_gemini_client(monkeypatch):
    built = {}

    class Recorder:
        def __init__(self, *args, **kwargs):
            built["args"], built["kwargs"] = args, kwargs

    monkeypatch.setattr(bm, "GeminiLLM", Recorder)
    monkeypatch.setattr(bm, "OllamaLLM", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Ollama built")))
    bm.make_llm("gemini/gemini-x", Settings(), 30, {"GEMINI_API_KEY": "k"})
    assert built["args"] == ("gemini-x", "k", 30)
    assert built["kwargs"] == {"retries": 0, "max_output_tokens": 2048, "thinking_level": "low"}


def test_other_names_stay_on_ollama(monkeypatch):
    built = []
    monkeypatch.setattr(bm, "OllamaLLM", lambda *a, **k: built.append(a) or "ollama")
    assert bm.make_llm("llama3.1:8b", Settings(), 30, {"GEMINI_API_KEY": "k"}) == "ollama"
    assert built[0][0] == "llama3.1:8b"


def test_token_summary_per_turn():
    calls = [
        {"prompt_tokens": 100, "output_tokens": 10, "thinking_tokens": 30},
        {"prompt_tokens": 50, "output_tokens": 5, "thinking_tokens": None},
    ]
    summary = bm.summarize_tokens(calls, turns=1)
    assert summary["prompt_tokens"] == 150
    assert summary["per_turn"] == {"prompt_tokens": 150, "output_tokens": 15, "thinking_tokens": 30}
    assert bm.summarize_tokens([], turns=0)["per_turn"]["prompt_tokens"] == 0.0
