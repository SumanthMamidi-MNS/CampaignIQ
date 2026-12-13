import json
from dataclasses import replace

import pytest

from agent.config import Settings
from agent.llm import LLMClient
from agent.optimizer import Overrides, allocate
from agent.overrides import validate_overrides
from agent.planner import plan_case
from agent.trace import CaseTrace
from agent.validator import validate_row


def _client(tmp_path, responder):
    s = Settings(llm_cache_path=tmp_path / "c.sqlite", usage_ledger_path=tmp_path / "u.jsonl")
    return LLMClient(s, mode="mock", responder=responder)


def _case_of(call) -> str:
    return json.loads(call["user"])["request"]["case_id"]


def _scope_by_region(store, case_id, region):
    return next(s for s in store.scopes_for_case(case_id, eligible_only=True) if s["region"] == region)


def make_responder(store, bad_override=False, bad_source=False):
    def respond(call):
        cid = _case_of(call)
        if call["task"] == "interpret":
            ov = {"excluded_scopes": [{"id": "scope_99999", "reason": "x", "source_id": cid}]} if bad_override else {}
            return {"overrides": ov, "needs": {"propose_test": cid == "case_01"}, "test_pricing": None,
                    "question_intent": "allocate", "notes": []}
        pack = json.loads(call["user"])
        first = pack["metrics"][0]
        out = {
            "creative_recommendations": [],
            "comparisons": [],
            "evidence_ref_details": {first["refs"][0]: "LLM detail for the first report."} if first["refs"] else {},
            "rationale": f"LLM rationale for {cid}.",
        }
        if bad_source:
            out["creative_recommendations"] = [
                {"ad_variant_id": None, "element": "opening", "proposed_change": "Open on the product.",
                 "source_id": "video-segment_99999"}
            ]
            out["evidence_ref_details"]["outcome-report_99999"] = "ghost"
        return out

    return respond


@pytest.mark.parametrize("case_id", ["case_01", "case_16", "case_32"])
def test_end_to_end_mock(store, tmp_path, case_id):
    llm = _client(tmp_path, make_responder(store))
    row = plan_case(case_id, store, llm, run_id="t", traces_dir=tmp_path / "traces")
    exp = store.sample_output[case_id]
    want = sorted((a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"])) for a in json.loads(exp["allocations_json"]))
    got = sorted((a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"])) for a in row["allocations"])
    assert got == want
    assert abs(row["unallocated"] - float(exp["unallocated_budget_usd"])) < 0.01
    assert row["rationale"] == f"LLM rationale for {case_id}."
    assert any(r["detail"] == "LLM detail for the first report." for r in row["evidence_refs"])
    assert validate_row(store, store.request(case_id), row) == []
    trace = json.loads((tmp_path / "traces" / f"{case_id}.json").read_text(encoding="utf-8"))
    assert trace["final_row"]["case_id"] == case_id and trace["run_id"] == "t"
    kinds = {s["type"] for s in trace["steps"]}
    assert {"tool", "llm", "optimizer", "validator"} <= kinds
    assert any("brief" in s["name"] for s in trace["steps"]) and any("scope" in s["name"] for s in trace["steps"])


def test_bad_override_and_bad_source_dropped(store, tmp_path):
    llm = _client(tmp_path, make_responder(store, bad_override=True, bad_source=True))
    row = plan_case("case_01", store, llm, run_id="t", traces_dir=tmp_path)
    trace = json.loads((tmp_path / "case_01.json").read_text(encoding="utf-8"))
    assert trace["overrides_applied"] == {}
    assert trace["overrides_dropped"][0]["reason"].startswith("unknown scope")
    assert all(r.get("source_id") != "video-segment_99999" for r in row["creative_recommendations"])
    assert all(r["source_id"] != "outcome-report_99999" for r in row["evidence_refs"])
    assert "video-segment_99999" not in json.dumps(row)


def test_llm_failure_falls_back_offline(store, tmp_path):
    def boom(call):
        raise ValueError("no")

    llm = _client(tmp_path, boom)
    row = plan_case("case_16", store, llm, run_id="t", traces_dir=tmp_path)
    exp = store.sample_output["case_16"]
    assert abs(row["unallocated"] - float(exp["unallocated_budget_usd"])) < 0.01
    t = json.loads((tmp_path / "case_16.json").read_text(encoding="utf-8"))
    assert any(s["type"] == "fallback" for s in t["steps"])


def test_closed_scope_override_excludes_scope(store):
    req = store.request("case_01")
    boston = _scope_by_region(store, "case_01", "Boston")
    raw = {"excluded_scopes": [{"id": boston["scope_id"], "reason": "Boston closed", "source_id": "case_01"}]}
    ov, applied, dropped = validate_overrides(store, req, raw)
    assert boston["scope_id"] in ov.excluded_scopes and not dropped and applied
    base = allocate(store, req)
    res = allocate(store, req, overrides=ov)
    assert any(a["scope_id"] == boston["scope_id"] for a in base.allocations)
    assert all(a["scope_id"] != boston["scope_id"] for a in res.allocations)


def test_override_grounding_rules(store):
    req = store.request("case_12")
    ad = next(a for a in {d["ad_id"] for s in store.scopes_for_case("case_12") for d in store.deliveries_for_scope(s["scope_id"])})
    q = replace(req, question=req.question + " Value the ad at $22 per qualifying unit.")
    ok, _, dropped = validate_overrides(store, q, {"value_per_unit": {ad: 22}, "value_per_unit_source_id": q.case_id})
    assert ok.value_per_unit == {ad: 22.0} and not dropped
    bad, _, dropped = validate_overrides(store, q, {"value_per_unit": {ad: 31}, "value_per_unit_source_id": q.case_id})
    assert not bad.value_per_unit and "question" in dropped[0]["reason"]
    none, _, dropped = validate_overrides(store, q, {"min_confirmed_outcomes": 10, "min_confirmed_outcomes_source_id": None})
    assert none.min_confirmed_outcomes is None and dropped
    fut, _, dropped = validate_overrides(store, q, {"apply_future_limits": True})
    assert not fut.apply_future_limits and dropped


def test_value_per_unit_changes_ranking(store):
    req = store.request("case_12")
    base = allocate(store, req)
    ads = [a["ad_id"] for a in base.allocations]
    assert ads
    others = {p.ad_id for p in [a["pair"] for a in base.allocations]}
    target = ads[-1]
    res = allocate(store, req, overrides=Overrides(value_per_unit={target: 1e6}))
    assert res.allocations[0]["ad_id"] == target
    assert base.allocations[0]["ad_id"] != target or len(others) == 1


def test_trace_compact_and_aware_timestamps():
    t = CaseTrace("case_x", "r")
    t.add("tool", "get_brief", output_summary="x" * 1000)
    assert len(t.steps[0]["output_summary"]) <= 240
    assert t.data["started_at"].endswith("+00:00")
