"""The conclusions the prompt-cache probe prints from its timings (no Ollama needed)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from probe_prompt_cache import Call, read_probe  # noqa: E402


def calls(first, second, third, after, fresh_schema, fresh_plain, tokens=186):
    def call(step, ms, prompt_tokens=tokens):
        return Call(step, prompt_tokens, ms, 2000, 3)

    return [
        call("same #1", first),
        call("same #2", second, 10),
        call("same #3", third, 10),
        call("interpret", 9000, 900),
        call("after", after),
        call("fresh schema", fresh_schema),
        call("fresh plain", fresh_plain),
    ]


def test_a_cache_that_is_reused_and_kept_reads_fast_everywhere():
    findings = read_probe(calls(800, 40, 40, 40, 800, 780))
    assert findings[0].startswith("Cache: reused")
    assert findings[1].startswith("Eviction: no")
    assert findings[2].startswith("Reading speed: normal")
    assert findings[3].startswith("JSON schema: no visible cost")


def test_another_prompt_evicting_the_cache_is_reported():
    findings = read_probe(calls(800, 40, 40, 790, 800, 780))
    assert findings[1].startswith("Eviction: yes")


def test_a_cache_that_is_never_reused_skips_the_eviction_question():
    findings = read_probe(calls(10000, 9800, 9900, 10000, 10000, 9900))
    assert findings[0].startswith("Cache: NOT reused")
    assert not any(finding.startswith("Eviction") for finding in findings)
    # 186 tokens in about 10 s is far below what a GPU reads.
    assert findings[1].startswith("Reading speed: slow (19 tokens/s")


def test_a_json_schema_that_slows_reading_is_reported():
    findings = read_probe(calls(800, 40, 40, 40, 2400, 800))
    assert findings[-1].startswith("JSON schema: adds to reading time (2400 ms with it, 800 ms without)")


def test_missing_timings_do_not_break_the_reading():
    empty = [Call(step, None, None, None, None) for step in "abcdefg"]
    findings = read_probe(empty)
    assert findings[0].startswith("Cache: NOT reused")
    assert findings[-1].startswith("JSON schema: no visible cost")
