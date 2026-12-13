"""Evaluator tests on synthetic rows built from the offline pipeline's correct output."""

import copy
import json

from agent.config import Settings
from agent.pipeline_offline import build_row
from evaluation import usage
from evaluation.checks import evaluate_case
from evaluation.sample_scoring import score_sample


def _row(store, case="case_01"):
    return build_row(store, store.request(case))[0]


def _names(res, status):
    return {c.name for c in res.checks if c.status == status}


def test_correct_row_passes(store):
    req = store.request("case_01")
    res = evaluate_case(store, req, _row(store), None)
    assert res.verdict in ("PASS", "WARN")
    assert not _names(res, "fail")


def test_over_budget_row_fails(store):
    req = store.request("case_01")
    row = _row(store)
    row["unallocated"] += 50
    res = evaluate_case(store, req, row, None)
    assert res.verdict == "FAIL"
    assert "budget_reconciles" in _names(res, "fail")


def test_ineligible_scope_fails(store):
    req = store.request("case_01")
    row = _row(store)
    row["allocations"][0]["scope"]["scope_id"] = "scope_01"  # another case's scope
    res = evaluate_case(store, req, row, None)
    assert res.verdict == "FAIL"
    assert "eligible_scopes" in _names(res, "fail")


def test_future_citation_fails(store):
    req = store.request("case_01")
    late = next(r for r in store.outcome_reports.values() if r["reported_on"] > req.as_of)["report_id"]
    row = _row(store)
    row["evidence_refs"].append({"source_id": late, "detail": "published after the cutoff"})
    res = evaluate_case(store, req, row, None)
    assert res.verdict == "FAIL"
    assert "visible_by_as_of" in _names(res, "fail")


def test_foreign_record_fails(store):
    req = store.request("case_01")
    other = next(d["delivery_id"] for d in store.deliveries.values() if store.scopes[d["scope_id"]]["case_id"] == "case_05")
    row = _row(store)
    row["evidence_refs"].append({"source_id": other, "detail": "wrong case"})
    res = evaluate_case(store, req, row, None)
    assert "records_in_case" in _names(res, "fail")


def test_wrong_metric_and_pending_as_confirmed_fail(store):
    req = store.request("case_01")
    row = _row(store)
    dm = next(d for d in row["decision_metrics"] if d["secondary"]["status"] == "pending")
    dm["secondary"]["status"] = "confirmed"
    bad = copy.deepcopy(row)
    bad["decision_metrics"][0]["primary"]["value"] = 999
    res = evaluate_case(store, req, row, None)
    assert "statuses_correct" in _names(res, "fail")
    res2 = evaluate_case(store, req, bad, None)
    assert "metrics_recomputed" in _names(res2, "fail")


def test_missing_case_fails(store):
    res = evaluate_case(store, store.request("case_01"), None, None)
    assert res.verdict == "FAIL" and "missing" in res.reason


def test_bad_comparison_id_fails(store):
    req = store.request("case_01")
    row = _row(store)
    row["comparisons"].append(
        {"status": "analyzed", "comparison_id": "ab-test_9999", "arms": ["arm_01", "arm_02"], "varied": ["x"], "held_fixed": ["y"], "finding": "z"}
    )
    res = evaluate_case(store, req, row, None)
    assert "comparisons_valid" in _names(res, "fail")


def test_incomplete_proposed_test_fails(store):
    req = store.request("case_01")
    row = _row(store)
    row["comparisons"].append({"status": "proposed", "comparison_id": None, "arms": ["a"], "varied": []})
    res = evaluate_case(store, req, row, None)
    assert "proposed_tests_complete" in _names(res, "fail")


def test_trace_missing_is_warning_only_when_traces_exist(store):
    req = store.request("case_01")
    row = _row(store)
    assert "retrieval_traced" in _names(evaluate_case(store, req, row, None, have_traces=False), "skip")
    assert "retrieval_traced" in _names(evaluate_case(store, req, row, None, have_traces=True), "warn")
    trace = {"steps": [{"type": "tool", "name": "get_brief"}, {"type": "tool", "name": "list_scopes"}]}
    assert "retrieval_traced" in _names(evaluate_case(store, req, row, trace, have_traces=True), "pass")


def test_sample_scoring_perfect_for_offline_rows(store):
    rows = [build_row(store, r)[0] for r in store.sample_requests[:5]]
    c = score_sample(store, rows)
    assert c["scored"] == 5 and c["alloc_ok"] == 5 and c["metric_found"] == c["metric_exp"]


def test_usage_report_math():
    rows = [
        {"provider": "gemini", "model": "g-flash", "task": "compose", "input_tokens": 1000, "output_tokens": 500, "cache_hit": False},
        {"provider": "gemini", "model": "g-flash", "task": "compose", "input_tokens": 0, "output_tokens": 0, "cache_hit": True},
        {"provider": "groq", "model": "llama", "task": "interpret", "input_tokens": 2000, "output_tokens": 1000, "cache_hit": False},
    ]
    s = Settings(
        gemini_input_price_per_m=1.0, gemini_output_price_per_m=2.0,
        gemini_list_input_price_per_m=0.3, gemini_list_output_price_per_m=2.5,
        groq_list_input_price_per_m=0.5, groq_list_output_price_per_m=1.0,
    )
    out = usage.summarize(rows, s, 10)
    t = out["total"]
    assert (t["calls"], t["live"], t["cache_hits"]) == (3, 2, 1)
    assert t["input"] == 3000 and t["output"] == 1500 and t["total"] == 4500
    assert out["avg_total"] == 450
    assert abs(t["actual_cost"] - (1000 * 1 + 500 * 2) / 1e6) < 1e-12
    assert abs(t["list_cost"] - ((1000 * 0.3 + 500 * 2.5) + (2000 * 0.5 + 1000 * 1.0)) / 1e6) < 1e-12
    assert abs(out["list_per_request"] - t["list_cost"] / 10) < 1e-12
    md = usage.render(out, s, "test", None)
    assert "g-flash" in md and "llama" in md and "No LLM calls" not in md
    assert "No LLM calls were recorded" in usage.render(usage.summarize([], s, 10), s, "test", None)


def test_ledger_filter_by_run(tmp_path):
    p = tmp_path / "l.jsonl"
    p.write_text(
        "\n".join(
            json.dumps(r)
            for r in (
                {"timestamp": "2026-12-01T00:00:00+00:00", "run_id": "a"},
                {"timestamp": "2026-12-02T00:00:00+00:00", "run_id": "b"},
            )
        ),
        encoding="utf-8",
    )
    rows = usage.load_ledger(p)
    assert len(usage.filter_run(rows, {"run_id": "b"})[0]) == 1
    old = [{"timestamp": "2026-12-01T00:00:00+00:00"}, {"timestamp": "2026-12-03T00:00:00+00:00"}]
    assert len(usage.filter_run(old, {"started_at": "2026-12-02T00:00:00+00:00"})[0]) == 1
