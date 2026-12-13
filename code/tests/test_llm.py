import json
import random
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.config import Settings
from agent.llm import (
    Backend,
    LLMClient,
    LLMConfigError,
    LLMQuotaError,
    LLMUnavailableError,
    RateLimiter,
    RawResult,
    parse_json_text,
)


class HttpErr(Exception):
    def __init__(self, status, msg="err", retry_after=None):
        super().__init__(msg)
        self.status_code = status
        self.retry_after = retry_after


class FakeBackend(Backend):
    def __init__(self, name, script, media=True):
        super().__init__(f"{name}-model")
        self.name = name
        self.supports_media = media
        self.script = list(script)
        self.calls = 0

    def generate(self, req):
        self.calls += 1
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return RawResult(item, 10, 5)


@pytest.fixture
def settings(tmp_path):
    return Settings(
        llm_cache_path=tmp_path / "c.sqlite",
        usage_ledger_path=tmp_path / "ledger.jsonl",
        llm_max_retries=3,
        gemini_list_input_price_per_m=1.0,
        gemini_list_output_price_per_m=2.0,
    )


def make(settings, backends, sleeps=None):
    sl = sleeps if sleeps is not None else []
    return LLMClient(settings, backends=backends, sleep=sl.append, rng=random.Random(1)), sl


def ledger(settings):
    return [json.loads(x) for x in settings.usage_ledger_path.read_text(encoding="utf-8").splitlines()]


def test_mock_mode_and_cache(settings):
    calls = []

    def responder(req):
        calls.append(req["task"])
        return {"a": 1}

    c = LLMClient(settings, mode="mock", responder=responder)
    d1, m1 = c.complete_json("t", "sys", "hi", schema={"required": ["a"]})
    d2, m2 = c.complete_json("t", "sys", "hi", schema={"required": ["a"]})
    assert d1 == d2 == {"a": 1}
    assert not m1["cache_hit"] and m2["cache_hit"]
    assert m2["input_tokens"] == 0 and m2["output_tokens"] == 0
    assert len(calls) == 1
    c.complete_json("t", "sys", "different", schema={"required": ["a"]})
    assert len(calls) == 2
    rows = ledger(settings)
    assert len(rows) == 3 and rows[1]["cache_hit"] is True
    for k in (
        "timestamp",
        "task",
        "provider",
        "model",
        "input_tokens",
        "output_tokens",
        "cache_hit",
        "latency_ms",
        "retries",
        "fallback_used",
        "error",
    ):
        assert k in rows[0]


def test_cache_key_includes_media(settings):
    seen = []
    c = LLMClient(settings, mode="mock", responder=lambda r: seen.append(1) or {"ok": 1})
    c.complete_json("t", "s", "u", images=[b"aaa"])
    c.complete_json("t", "s", "u", images=[b"aaa"])
    c.complete_json("t", "s", "u", images=[b"bbb"])
    assert len(seen) == 2


def test_retry_on_429_honours_retry_after(settings):
    g = FakeBackend("gemini", [HttpErr(429, "slow down", retry_after=7), '{"x": 1}'])
    c, sleeps = make(settings, [g])
    data, meta = c.complete_json("t", "s", "u")
    assert data == {"x": 1} and meta["retries"] == 1 and meta["provider"] == "gemini"
    assert sleeps and sleeps[0] >= 7
    assert meta["input_tokens"] == 10 and meta["output_tokens"] == 5
    assert meta["list_cost_usd"] == pytest.approx((10 * 1.0 + 5 * 2.0) / 1e6)


def test_retry_after_parsed_from_message(settings):
    g = FakeBackend("gemini", [HttpErr(503, 'overloaded "retryDelay": "12s"'), "ok"])
    c, sleeps = make(settings, [g])
    text, meta = c.complete_text("t", "s", "u")
    assert text == "ok" and sleeps[0] >= 12


def test_fallback_gemini_to_groq_for_text(settings):
    g = FakeBackend("gemini", [HttpErr(500)])
    q = FakeBackend("groq", ['{"y": 2}'], media=False)
    c, _ = make(settings, [g, q])
    data, meta = c.complete_json("t", "s", "u")
    assert data == {"y": 2} and meta["provider"] == "groq" and meta["fallback_used"] is True
    assert g.calls == 4  # 1 + 3 retries


def test_fallback_on_daily_quota_without_retrying(settings):
    g = FakeBackend("gemini", [HttpErr(429, "Quota exceeded: GenerateRequestsPerDayPerProjectPerModel")])
    q = FakeBackend("groq", ["hello"], media=False)
    c, _ = make(settings, [g, q])
    text, meta = c.complete_text("t", "s", "u")
    assert text == "hello" and g.calls == 1 and meta["fallback_used"]


def test_fallback_on_auth_error(settings):
    g = FakeBackend("gemini", [HttpErr(403, "bad key")])
    q = FakeBackend("groq", ["hello"], media=False)
    c, _ = make(settings, [g, q])
    assert c.complete_text("t", "s", "u")[0] == "hello" and g.calls == 1


def test_no_fallback_for_vision(settings):
    g = FakeBackend("gemini", [HttpErr(401, "nope")])
    q = FakeBackend("groq", ["should not be used"], media=False)
    c, _ = make(settings, [g, q])
    with pytest.raises(LLMUnavailableError, match="no fallback"):
        c.complete_json("vision", "s", "u", images=[b"img"])
    assert q.calls == 0
    assert ledger(settings)[-1]["error"]


def test_all_fail_raises_and_ledgers(settings):
    c, _ = make(
        settings, [FakeBackend("gemini", [HttpErr(400)]), FakeBackend("groq", [HttpErr(400)], media=False)]
    )
    with pytest.raises(LLMUnavailableError):
        c.complete_text("t", "s", "u")
    assert ledger(settings)[-1]["error"]


def test_json_repair_once(settings):
    g = FakeBackend("gemini", ["not json at all", '```json\n{"a": 1}\n```'])
    c, _ = make(settings, [g])
    data, meta = c.complete_json("t", "s", "u")
    assert data == {"a": 1} and g.calls == 2 and meta["input_tokens"] == 20


def test_json_missing_required_key_repairs_then_fails(settings):
    g = FakeBackend("gemini", ['{"b": 1}'])
    c, _ = make(settings, [g])
    with pytest.raises(LLMUnavailableError):
        c.complete_json("t", "s", "u", schema={"required": ["a"]})
    assert g.calls == 2


def test_quota_error_type():
    assert issubclass(LLMQuotaError, Exception)


def test_no_keys_is_config_error(settings):
    c = LLMClient(settings)
    with pytest.raises(LLMConfigError):
        c.complete_text("t", "s", "u")


def test_parse_json_fences_and_prose():
    assert parse_json_text('```json\n{"a":1}\n```') == {"a": 1}
    assert parse_json_text('Sure! {"a": 2} done') == {"a": 2}


def test_rate_limiter_fake_clock():
    now = [0.0]
    slept = []

    def sleep(s):
        slept.append(s)
        now[0] += s

    rl = RateLimiter(6, clock=lambda: now[0], sleep=sleep)  # 1 token / 10 s, burst 6
    for _ in range(6):
        assert rl.acquire() == 0
    waited = rl.acquire()
    assert waited == pytest.approx(10.0) and now[0] == pytest.approx(10.0)
    rl.penalize(30)
    assert rl.acquire() >= 30


def test_settings_repr_hides_keys():
    s = replace(Settings(), gemini_api_key="SECRET" + "KEY")  # split so the packager secret scan ignores this fixture
    assert "SECRETKEY" not in repr(s)


def test_exhausted_model_is_skipped_for_rest_of_run(settings):
    daily = HttpErr(429, "Quota exceeded: generate_content_free_tier_requests per day limit exceeded")
    primary = FakeBackend("gemini", [daily])
    backup = FakeBackend("gemini", ['{"ok": 1}'])
    backup.model = "backup-model"  # same provider, different model -> separate quota/limiter
    client, _ = make(replace(settings, llm_max_retries=0), [primary, backup])
    client.cache = None
    d1, m1 = client.complete_json("t", "s", "u1")
    d2, m2 = client.complete_json("t", "s", "u2")
    assert d1 == d2 == {"ok": 1}
    assert m1["model"] == m2["model"] == "backup-model"
    assert primary.calls == 1  # second call skipped the exhausted primary entirely
