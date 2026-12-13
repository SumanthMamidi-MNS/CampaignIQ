import json

import pytest

from agent.config import Settings
from agent.llm import LLMClient
from agent.planner import plan_case
from agent.signals import detect_required_outputs, parse_test_pricing
from agent.tools import estimate_test_cost
from agent.validator import validate_row

TEST_CASES = ["case_01", "case_30", "case_32", "case_33", "case_34", "case_636", "case_637"]


def _client(tmp_path, responder):
    s = Settings(llm_cache_path=tmp_path / "c.sqlite", usage_ledger_path=tmp_path / "u.jsonl")
    return LLMClient(s, mode="mock", responder=responder)


def _expected(store, case_id):
    exp = store.sample_output[case_id]
    return {
        "proposed_test": any(c.get("status") == "proposed" for c in json.loads(exp["comparisons_json"])),
        "creative_recommendation": bool(json.loads(exp["creative_recommendations_json"])),
    }


def test_signals_match_every_sample(store):
    for case_id in store.sample_output:
        got = detect_required_outputs(store.request(case_id).question)
        want = _expected(store, case_id)
        assert got["proposed_test"] == want["proposed_test"], case_id
        assert got["creative_recommendation"] == want["creative_recommendation"], case_id


@pytest.mark.parametrize(
    "text",
    [
        "Then stress-test its reviewed return rate by counting one additional return.",
        "For each booked cohort, test whether a second substitution would still meet the limit.",
        "Credit one review once the assigned change passes the tests.",
        "Recommend a follow-up creative test for ad_46 only if the current cohort has a settled count of zero.",
    ],
)
def test_signals_ignore_non_requests(text):
    assert detect_required_outputs(text) == {"proposed_test": False, "creative_recommendation": False, "new_creative_brief": False}


@pytest.mark.parametrize(
    "text,test,creative",
    [
        ("Propose a single opening-shot test with a timestamp.", True, True),
        ("Design a follow-up experiment that isolates the framing claim.", True, False),
        ("Write a testable sentence and say what result would justify switching the copy.", True, True),
        ("Which ad can we fund and what exactly should we keep visible?", False, True),
    ],
)
def test_signal_phrases(text, test, creative):
    got = detect_required_outputs(text)
    assert (got["proposed_test"], got["creative_recommendation"]) == (test, creative)


def test_pricing_phrases():
    p = parse_test_pricing("A useful comparison requires at least $24 of media per arm plus a one-time $12 setup fee.")
    assert (p["per_arm_usd"], p["fees_usd"], p["arms"]) == (24.0, 12.0, 2)
    assert parse_test_pricing("calculate the shortfall against the $25-per-arm minimum")["per_arm_usd"] == 25.0
    p = parse_test_pricing("Each arm costs $27.50, setup fee $6, and results take seven days to settle.")
    assert (p["per_arm_usd"], p["fees_usd"], p["reporting_days"]) == (27.5, 6.0, 7)
    assert parse_test_pricing("Split $150 across two markets.") is None


def test_estimate_test_cost_per_arm():
    c = estimate_test_cost(25, 2, 0, 30, None, None, "2026-01-10", None)
    assert (c["estimated_cost_usd"], c["fits_budget"], c["per_arm_affordable_usd"], c["per_arm_shortfall_usd"], c["shortfall_usd"]) == (50, False, 15, 10, 20)


def _responder(compose=None, repair=None, missing=None, calls=None, pricing=None, propose=True):
    def respond(call):
        if calls is not None:
            calls.append(call["task"])
        pack = json.loads(call["user"])
        if call["task"] == "interpret":
            return {"overrides": {}, "needs": {"propose_test": propose}, "test_pricing": pricing, "question_intent": "x", "notes": []}
        fn = {"compose": compose, "compose_repair": repair, "compose_missing": missing}[call["task"]]
        out = fn(pack) if fn else {}
        return {"creative_recommendations": [], "comparisons": [], "evidence_ref_details": {}, "rationale": "Plain rationale.", **out}

    return respond


def _valid_test():
    return {
        "status": "proposed", "comparison_id": None, "arms": ["Current opening", "Order-ahead first"],
        "varied": ["opening scene"], "held_fixed": ["audience", "copy", "CTA"],
        "decision_rule": "Switch if cost per order falls and uninstalls stay at or below 10% after both arms settle.",
    }


def _valid_rec(pack):
    seg = pack["segments"][0]["segments"][0]
    return {
        "ad_variant_id": pack["segments"][0]["ad_id"], "element": "opening", "reference": f"{seg['start']}-{seg['end']}",
        "proposed_change": "Open on the product shot.", "source_id": seg["segment_report_id"],
    }


def test_missing_test_reprompts_then_falls_back(store, tmp_path):
    calls: list[str] = []
    row = plan_case("case_01", store, _client(tmp_path, _responder(calls=calls)), run_id="t", traces_dir=tmp_path)
    assert calls.count("compose_missing") == 1
    tests = [c for c in row["comparisons"] if c.get("status") == "proposed"]
    assert len(tests) == 1 and len(tests[0]["arms"]) >= 2 and tests[0]["varied"] and tests[0]["held_fixed"] and tests[0]["decision_rule"]
    assert row["creative_recommendations"] and row["creative_recommendations"][0]["source_id"]
    assert validate_row(store, store.request("case_01"), row) == []
    trace = json.loads((tmp_path / "case_01.json").read_text(encoding="utf-8"))
    assert trace["required_outputs"]["proposed_test"] is True and "propose_test" in trace["interpret_needs"]
    names = {s["name"] for s in trace["steps"]}
    assert {"required_proposed_test", "required_creative_recommendation", "compose_missing"} <= names


def test_reprompt_result_is_used_without_fallback(store, tmp_path):
    calls: list[str] = []
    resp = _responder(calls=calls, missing=lambda pack: {"comparisons": [_valid_test()], "creative_recommendations": [_valid_rec(pack)]})
    row = plan_case("case_01", store, _client(tmp_path, resp), run_id="t", traces_dir=tmp_path)
    assert calls.count("compose_missing") == 1
    assert [c["arms"] for c in row["comparisons"] if c.get("status") == "proposed"] == [["Current opening", "Order-ahead first"]]
    trace = json.loads((tmp_path / "case_01.json").read_text(encoding="utf-8"))
    assert not any(s["name"].startswith("required_") and s["type"] == "fallback" for s in trace["steps"])


def test_repair_that_drops_a_valid_item_keeps_the_original(store, tmp_path):
    calls: list[str] = []
    resp = _responder(
        calls=calls,
        compose=lambda pack: {"comparisons": [_valid_test()], "creative_recommendations": [_valid_rec(pack)], "rationale": "We should spend $987654 more."},
        repair=lambda pack: {"rationale": "Fixed rationale."},
    )
    row = plan_case("case_01", store, _client(tmp_path, resp), run_id="t", traces_dir=tmp_path)
    assert "compose_repair" in calls and "compose_missing" not in calls
    assert row["rationale"] == "Fixed rationale."
    assert [c["arms"] for c in row["comparisons"] if c.get("status") == "proposed"] == [["Current opening", "Order-ahead first"]]
    assert len(row["creative_recommendations"]) == 1


def test_grounding_accepts_code_figures_and_formats(store, tmp_path):
    calls: list[str] = []
    resp = _responder(calls=calls, compose=lambda pack: {"rationale": "Allocations total $165.00 of the $180 budget, leaving $15 for the test."})
    row = plan_case("case_01", store, _client(tmp_path, resp), run_id="t", traces_dir=tmp_path)
    assert row["rationale"].startswith("Allocations total $165.00")
    assert "compose_repair" not in calls


def test_sentence_level_sanitizing(store, tmp_path):
    resp = _responder(compose=lambda pack: {"rationale": "Fund the cheaper pair. It will return $987654 next week."}, repair=lambda pack: {})
    row = plan_case("case_01", store, _client(tmp_path, resp), run_id="t", traces_dir=tmp_path)
    assert row["rationale"] == "Fund the cheaper pair."


def test_priced_fallback_test_has_cost_fields(store, tmp_path):
    row = plan_case("case_637", store, _client(tmp_path, _responder(pricing=None)), run_id="t", traces_dir=tmp_path)
    test = next(c for c in row["comparisons"] if c.get("status") == "proposed")
    assert (test["estimated_cost_usd"], test["available_for_test_usd"], test["fits_budget"]) == (50, 30, False)
    assert validate_row(store, store.request("case_637"), row) == []


@pytest.mark.parametrize("case_id", TEST_CASES)
def test_every_sample_with_a_test_gets_one(store, tmp_path, case_id):
    row = plan_case(case_id, store, _client(tmp_path, _responder()), run_id="t", traces_dir=tmp_path)
    assert any(c.get("status") == "proposed" for c in row["comparisons"])
    assert row["creative_recommendations"]
    assert validate_row(store, store.request(case_id), row) == []
