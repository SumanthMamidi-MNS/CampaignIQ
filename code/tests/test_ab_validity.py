"""Non-randomized refill deliveries in A/B tests: classifier, randomized-only metrics, required rerun, evaluator."""

import json

from agent.ab_validity import case_assignment_issues, classify_comparison
from agent.config import Settings
from agent.llm import LLMClient
from agent.pipeline_offline import build_row
from agent.planner import plan_case
from agent.tools import ToolContext
from evaluation.checks import check_comparisons, check_proposed_tests

REFILL = {"ab-test_219": "delivery_541", "ab-test_52": "delivery_623", "ab-test_541": "delivery_713", "ab-test_596": "delivery_579"}
REFILL_CASES = ["case_52", "case_219", "case_541", "case_596"]


def _client(tmp_path, responder):
    s = Settings(llm_cache_path=tmp_path / "c.sqlite", usage_ledger_path=tmp_path / "u.jsonl")
    return LLMClient(s, mode="mock", responder=responder)


def test_classifier_flags_only_the_refill(store):
    c = classify_comparison(store, "ab-test_219")
    assert [e["delivery_id"] for e in c["excluded"]] == ["delivery_541"]
    assert c["valid"] == {"arm_01": ["delivery_539"], "arm_02": ["delivery_540"]}
    assert "audience expansion" in c["excluded"][0]["reason"] and "scope_139" in c["excluded"][0]["reason"]


def test_all_four_refill_tests_and_only_those(store):
    flagged = {cid: [e["delivery_id"] for e in classify_comparison(store, cid)["excluded"]] for cid in store._ab_by_comparison}
    assert {k: v for k, v in flagged.items() if v} == {k: [v] for k, v in REFILL.items()}


def test_multi_delivery_arms_that_are_valid_are_not_flagged(store):
    multi = [
        cid
        for cid, rows in store._ab_by_comparison.items()
        if any(sum(1 for r in rows if r["arm_id"] == a) > 1 for a in {r["arm_id"] for r in rows})
    ]
    assert len(multi) == 14
    clean = [c for c in multi if c not in REFILL]
    assert len(clean) == 10
    for cid in clean:
        c = classify_comparison(store, cid)
        assert not c["excluded"] and c["summary"] is None, cid


def test_get_ab_tests_randomized_only(store):
    ctx = ToolContext(store, store.request("case_219"))
    t = ctx.call("get_ab_tests")[0]
    assert t["assignment_issue"]["excluded_delivery_ids"] == ["delivery_541"]
    a1, a2 = t["arms"]
    assert a2["qualifying_outcomes"] == 192 and a2["delivery_ids"] == ["delivery_540", "delivery_541"]  # pooled, as before
    assert a2["randomized_only"]["delivery_ids"] == ["delivery_540"]
    assert (a2["randomized_only"]["qualifying_outcomes"], a2["randomized_only"]["cost_per_outcome"]) == (48, 11.0)
    assert a2["excluded_deliveries"][0]["delivery_id"] == "delivery_541"
    assert a1["randomized_only"]["cost_per_outcome"] == 8.46 and "excluded_deliveries" in a1 and not a1["excluded_deliveries"]


def test_clean_test_has_no_assignment_fields(store):
    ctx = ToolContext(store, store.request("case_01"))
    for t in ctx.call("get_ab_tests"):
        assert "assignment_issue" not in t and all("randomized_only" not in a for a in t["arms"])


def test_offline_finding_reports_randomized_blocks(store):
    f = build_row(store, store.request("case_219"))[0]["comparisons"][0]["finding"]
    assert "delivery_541" in f and "not randomly assigned" in f and "$11 per outcome" in f and "$4.58" not in f
    assert "do not credit" in f and "roster" in f


def _responder(propose: bool, mention: bool):
    def respond(call):
        if call["task"] == "interpret":
            return {"overrides": {}, "needs": {}, "test_pricing": None, "question_intent": "x", "notes": []}
        out = {"creative_recommendations": [], "comparisons": [], "evidence_ref_details": {}, "rationale": "LLM rationale."}
        pack = json.loads(call["user"])
        if call["task"] == "compose":
            t = pack["ab_tests"][0]
            assert t["assignment_issue"] and t["arms"][1]["randomized_only"]
            finding = "arm_02 looks better overall." + (" delivery_541 was a refill and is excluded." if mention else "")
            out["comparisons"] = [{"status": "analyzed", "comparison_id": t["comparison_id"], "arms": ["arm_01", "arm_02"], "varied": ["caption"], "held_fixed": ["offer"], "finding": finding}]
            if propose:
                out["comparisons"].append({"status": "proposed", "comparison_id": None, "arms": ["a", "b"], "varied": ["caption"], "held_fixed": ["audience"], "decision_rule": "Switch if better."})
        return out

    return respond


def test_planner_missing_test_gets_assignment_fallback(store, tmp_path):
    row = plan_case("case_219", store, _client(tmp_path, _responder(False, False)), run_id="t", traces_dir=tmp_path)
    proposed = [c for c in row["comparisons"] if c.get("status") == "proposed"]
    assert len(proposed) == 1
    assert proposed[0]["held_fixed"][0] == "random assignment from the original assignment roster (no audience expansion)"
    for h in ("audience", "placement", "offer", "spend per arm"):
        assert h in proposed[0]["held_fixed"]
    assert "caption" in " ".join(proposed[0]["varied"]).lower()
    analyzed = next(c for c in row["comparisons"] if c["status"] == "analyzed")
    assert "delivery_541" in analyzed["finding"]  # the exclusion is appended when the LLM omits it
    t = json.loads((tmp_path / "case_219.json").read_text(encoding="utf-8"))
    assert t["required_outputs"]["proposed_test"] is True
    assert any(s["name"] == "assignment_issue" for s in t["steps"])
    assert any(s["name"] == "required_proposed_test" for s in t["steps"])


def test_planner_llm_test_gets_roster_held_fixed(store, tmp_path):
    row = plan_case("case_219", store, _client(tmp_path, _responder(True, True)), run_id="t", traces_dir=tmp_path)
    proposed = [c for c in row["comparisons"] if c.get("status") == "proposed"]
    assert len(proposed) == 1 and proposed[0]["held_fixed"][0] == "random assignment from the original assignment roster (no audience expansion)"


def _status(checks, name):
    return next(c.status for c in checks if c.name == name)


def test_evaluator_exclusion_warning(store):
    req = store.request("case_219")
    row = build_row(store, req)[0]
    assert _status(check_comparisons(store, req, row), "comparisons_valid") == "pass"
    row["comparisons"][0]["finding"] = "arm_02 cost $4.58 per outcome, better than arm_01."
    checks = check_comparisons(store, req, row)
    assert _status(checks, "comparisons_valid") == "warn"
    assert "delivery_541" in next(c.msg for c in checks if c.name == "comparisons_valid")


def test_evaluator_missing_test_warning(store):
    req = store.request("case_219")
    row = build_row(store, req)[0]
    assert _status(check_proposed_tests(req, row, store), "proposed_tests_complete") == "warn"
    row["comparisons"].append({"status": "proposed", "comparison_id": None, "arms": ["a", "b"], "varied": ["c"], "held_fixed": ["x"], "decision_rule": "r"})
    assert _status(check_proposed_tests(req, row, store), "proposed_tests_complete") == "pass"


def test_assignment_issue_cases(store):
    got = {r.case_id for r in store.requests if case_assignment_issues(store, r)}
    assert set(REFILL_CASES) <= got
