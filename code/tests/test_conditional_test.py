"""The "follow-up test for ad_X only if ... settled count of zero" rule and the matching evaluator checks."""

import json

from agent.config import Settings
from agent.llm import LLMClient
from agent.pipeline_offline import build_row
from agent.planner import plan_case
from agent.required_outputs import drop_proposed_tests, zero_count_condition
from agent.signals import parse_zero_count_condition
from evaluation.checks import check_proposed_tests, evaluate_case, states_deadline


def _client(tmp_path, responder):
    s = Settings(llm_cache_path=tmp_path / "c.sqlite", usage_ledger_path=tmp_path / "u.jsonl")
    return LLMClient(s, mode="mock", responder=responder)


def test_parse_condition():
    q = "Account note: Recommend a follow-up creative test for ad_46 only if the current cohort has a settled count of zero."
    assert parse_zero_count_condition(q) == "ad_46"
    assert parse_zero_count_condition("Recommend a follow-up test for ad_46.") is None
    assert parse_zero_count_condition("Propose a test for ad_9 only if the cohort has a settled count of 0 yet.") == "ad_9"


def test_condition_met_case_55(store):
    c = zero_count_condition(store, store.request("case_55"))
    assert c["met"] and c["ad_id"] == "ad_46" and c["report_id"] == "outcome-report_1661" and c["count"] == 0
    assert c["scope_id"] == "scope_338"  # eligible scope; the ineligible scope's 10 is ignored


def test_condition_not_met_pending_case_83(store):
    c = zero_count_condition(store, store.request("case_83"))
    assert not c["met"] and c["status"] == "pending" and c["report_id"] == "outcome-report_1724"
    assert c["settles_on"] == "2026-04-27" and "2026-04-27" in c["note"] and "outcome-report_1724" in c["note"]


def test_no_condition_elsewhere(store):
    assert zero_count_condition(store, store.request("case_01")) is None


def test_all_twenty_conditional_cases_evaluate(store):
    reqs = [r for r in store.requests if parse_zero_count_condition(r.question)]
    assert len(reqs) == 20
    met = [r.case_id for r in reqs if zero_count_condition(store, r)["met"]]
    assert {"case_55", "case_109", "case_281"} <= set(met) and "case_83" not in met


def _responder(propose: bool):
    def respond(call):
        pack = json.loads(call["user"])
        if call["task"] == "interpret":
            return {"overrides": {}, "needs": {"propose_test": propose}, "test_pricing": None, "question_intent": "x", "notes": []}
        out = {"creative_recommendations": [], "comparisons": [], "evidence_ref_details": {}, "rationale": "LLM rationale."}
        if propose and call["task"] == "compose":
            out["comparisons"] = [{"status": "proposed", "comparison_id": None, "arms": ["a", "b"], "varied": ["copy"], "held_fixed": ["audience"], "decision_rule": "Switch if better."}]
        if call["task"] == "compose_missing":
            assert pack["conditional_test"]["met"] is True
        return out

    return respond


def test_planner_not_met_strips_llm_test(store, tmp_path):
    row = plan_case("case_83", store, _client(tmp_path, _responder(True)), run_id="t", traces_dir=tmp_path)
    assert not [c for c in row["comparisons"] if c.get("status") == "proposed"]
    assert any(r["source_id"] == "outcome-report_1724" for r in row["evidence_refs"])
    t = json.loads((tmp_path / "case_83.json").read_text(encoding="utf-8"))
    assert t["conditional_test"]["met"] is False
    assert any(s["name"] == "conditional_test" for s in t["steps"])


def test_planner_met_llm_omits_test_gets_fallback(store, tmp_path):
    row = plan_case("case_55", store, _client(tmp_path, _responder(False)), run_id="t", traces_dir=tmp_path)
    proposed = [c for c in row["comparisons"] if c.get("status") == "proposed"]
    assert len(proposed) == 1 and "ad_46" in " ".join(proposed[0]["arms"])
    assert any(r["source_id"] == "outcome-report_1661" for r in row["evidence_refs"])
    t = json.loads((tmp_path / "case_55.json").read_text(encoding="utf-8"))
    assert t["required_outputs"]["proposed_test"] is True and t["conditional_test"]["met"] is True


def test_planner_met_keeps_llm_test(store, tmp_path):
    row = plan_case("case_55", store, _client(tmp_path, _responder(True)), run_id="t", traces_dir=tmp_path)
    assert len([c for c in row["comparisons"] if c.get("status") == "proposed"]) == 1


def _proposed():
    return {"status": "proposed", "comparison_id": None, "arms": ["a", "b"], "varied": ["copy"], "held_fixed": ["audience"], "decision_rule": "r"}


def _status(checks, name="proposed_tests_complete"):
    return next(c.status for c in checks if c.name == name)


def test_evaluator_conditional_met_warns_when_missing(store):
    req = store.request("case_55")
    row = build_row(store, req)[0]
    assert _status(check_proposed_tests(req, row, store)) == "warn"
    row["comparisons"].append(_proposed())
    assert _status(check_proposed_tests(req, row, store)) == "pass"


def test_evaluator_conditional_not_met(store):
    req = store.request("case_83")
    row = build_row(store, req)[0]
    drop_proposed_tests(row)
    assert _status(check_proposed_tests(req, row, store)) == "skip"
    row["comparisons"].append(_proposed())
    assert _status(check_proposed_tests(req, row, store)) == "fail"
    assert evaluate_case(store, req, row, None).verdict == "FAIL"


def test_deadline_needs_a_concrete_date(store):
    for cid in ("case_91", "case_113"):
        req = store.request(cid)
        assert not states_deadline(None, req), cid
    req = store.request("case_91")
    from dataclasses import replace

    dated = replace(req, question=req.question + " The result must be reported by January 31.")
    assert states_deadline(None, dated)
    iso = replace(req, question="Results should settle by 2026-02-10.")
    assert states_deadline(None, iso)
    assert not states_deadline(None, replace(req, question="Whether the budget and any stated review date support it."))


def test_deadline_from_limit_record(store):
    req = store.request("case_50")  # the signed quote lives in a visible ad-limit record with timing
    assert states_deadline(store, req)


def test_missing_fits_deadline_warns_only_with_date(store):
    from dataclasses import replace

    req = replace(store.request("case_91"), question="Recommend a text-only A/B test for the workspace prompt.")
    row = build_row(store, req)[0]
    row["comparisons"].append(_proposed())
    assert _status(check_proposed_tests(req, row)) == "pass"
    dated = replace(req, question=req.question + " Results must be reported by January 31.")
    assert _status(check_proposed_tests(dated, row)) == "warn"
