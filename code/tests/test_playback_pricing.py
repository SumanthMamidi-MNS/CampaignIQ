"""Played-window reasoning, record-sourced test pricing and feasibility arithmetic, and --redo parsing (mock LLM, no network)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main  # noqa: E402
from agent import planner as _planner  # noqa: E402
from agent.compose_merge import merge_compose  # noqa: E402
from agent.config import Settings  # noqa: E402
from agent.llm import LLMClient  # noqa: E402
from agent.pipeline_offline import build_row, varied_items  # noqa: E402
from agent.planner import _ground_pricing, plan_case, quote_records  # noqa: E402
from agent.playback import ad_playback, parse_ts, timestamp_problems, window_content  # noqa: E402
from agent.signals import parse_test_pricing  # noqa: E402
from agent.tools import ToolContext, estimate_test_cost  # noqa: E402
from agent.trace import CaseTrace  # noqa: E402
from agent.validator import validate_row  # noqa: E402


def _client(tmp_path, responder):
    s = Settings(llm_cache_path=tmp_path / "c.sqlite", usage_ledger_path=tmp_path / "u.jsonl")
    return LLMClient(s, mode="mock", responder=responder)


# ---- GAP 1: played window ------------------------------------------------------------------
def test_played_window_and_catalog_filtering(store):
    ctx = ToolContext(store, store.request("case_71"))
    by_ad = {v["ad_id"]: v for v in ctx.call("get_video_segments")}
    v = by_ad["ad_201"]
    assert v["played_window"]["start"] == "00:31.7" and v["played_window"]["end"] == "00:35.8"
    assert (v["played_window"]["start_s"], v["played_window"]["end_s"]) == (31.7, 35.8)
    assert v["video_duration"]["seconds"] == 53.94
    spans = [(s["start"], s["end"]) for s in v["shots_in_window"]]
    assert spans == [("00:30", "00:34"), ("00:34", "00:36")]  # only shots overlapping 31.7-35.8
    assert not v.get("on_screen_text_in_window")  # the catalogued text appears at 00:00 and 00:12
    assert by_ad["ad_200"]["played_window"]["start_s"] < 1  # the other arm played the opening


def test_window_content_filters_shots_and_text():
    item = {"description": {
        "shots": [{"start": "00:00", "end": "00:04", "description": "a"}, {"start": "00:04", "end": "00:10", "description": "b"},
                  {"start": "00:10", "end": "00:20", "description": "c"}],
        "on_screen_text": [{"text": "early", "time": "00:01"}, {"text": "mid", "time": "00:06"}, {"text": "late", "time": "00:15"}],
    }}
    shots, texts = window_content(item, 5.0, 12.0)
    assert [s["description"] for s in shots] == ["b", "c"]
    assert [t["text"] for t in texts] == ["mid"]
    assert parse_ts("01:05.5") == 65.5 and parse_ts("1:05") == 65 and parse_ts("nope") is None


def test_ab_arms_say_what_viewers_saw(store):
    ctx = ToolContext(store, store.request("case_71"))
    test = ctx.call("get_ab_tests")[0]
    seen = {a["ad_id"]: a["what_viewers_saw"] for a in test["arms"]}
    assert seen["ad_201"]["played_window"]["start"] == "00:31.7" and seen["ad_201"]["media_file"].endswith(".mp4")
    assert seen["ad_201"]["shots_in_window"]
    assert "full cut" in test["viewers_saw_note"]


def test_timestamp_problems_window_and_duration(store):
    info = ad_playback(store, store.request("case_71"))["ad_201"]
    assert timestamp_problems("see 00:32-00:35", [("ad_201", info)]) == []
    assert timestamp_problems("see 00:31.7-00:35.8", [("ad_201", info)]) == []
    assert timestamp_problems("see 00:00-00:04", [("ad_201", info)])
    assert timestamp_problems("see 01:30", [("ad_201", info)])  # beyond the 00:53.9 video


def _case71_responder(rec, repair_rec=None, calls=None):
    seg = "video-segment_558"

    def respond(call):
        if calls is not None:
            calls.append(call["task"])
        if call["task"] == "interpret":
            return {"overrides": {}, "needs": {"propose_test": False}, "test_pricing": None, "question_intent": "x", "notes": []}
        r = repair_rec if (call["task"] == "compose_repair" and repair_rec) else rec
        return {"creative_recommendations": [{**r, "source_id": seg}], "comparisons": [], "evidence_ref_details": {}, "rationale": "Plain rationale."}

    return respond


def test_out_of_window_timestamp_triggers_repair_then_removal(store, tmp_path):
    bad = {"ad_variant_id": "ad_201", "element": "opening shot", "reference": "00:00-00:04", "proposed_change": "Open on the product shot."}
    calls: list[str] = []
    row = plan_case("case_71", store, _client(tmp_path, _case71_responder(bad, calls=calls)), run_id="t", traces_dir=tmp_path)
    assert "compose_repair" in calls
    assert not any(r.get("reference") == "00:00-00:04" for r in row["creative_recommendations"])
    assert validate_row(store, store.request("case_71"), row) == []


def test_repair_with_in_window_reference_is_kept(store, tmp_path):
    bad = {"ad_variant_id": "ad_201", "element": "opening shot", "reference": "00:00-00:04", "proposed_change": "Open on the product shot."}
    good = {**bad, "reference": "00:31.7-00:33.0"}
    row = plan_case("case_71", store, _client(tmp_path, _case71_responder(bad, good)), run_id="t", traces_dir=tmp_path)
    assert any(r.get("reference") == "00:31.7-00:33.0" for r in row["creative_recommendations"])


def test_merge_drops_out_of_window_finding_sentence_and_timestamps_beyond_duration(store):
    req = store.request("case_71")
    base, _ = build_row(store, req)
    playback = ad_playback(store, req)
    comp = base["comparisons"][0]
    raw = {"comparisons": [{"status": "analyzed", "comparison_id": comp["comparison_id"], "arms": comp["arms"],
                            "finding": "ad_201 won because of its 00:00-00:04 opening. ad_201 cost less per outcome."}],
           "rationale": "ok"}
    row, issues, dropped = merge_compose(store, req, base, raw, {0.0, 4.0, 201.0}, None, None, playback)
    assert "00:00" not in row["comparisons"][0]["finding"] and "cost less per outcome" in row["comparisons"][0]["finding"]
    assert any("outside what viewers saw" in i for i in issues)
    raw2 = {"creative_recommendations": [{"ad_variant_id": "ad_201", "element": "x", "reference": "02:10", "proposed_change": "y",
                                           "source_id": "video-segment_558"}], "rationale": "ok"}
    row2, issues2, _ = merge_compose(store, req, base, raw2, {2.0, 10.0}, None, None, playback)
    assert row2["creative_recommendations"] == [] and issues2


def test_varied_strips_instruction_sentences():
    assert varied_items("The planned comparison changed the presentation. Use the ad catalog and the delivery playback window to verify the treatment.") == ["presentation (full cut)"]
    assert varied_items("The planned comparison changed the presentation. The traffic handoff also reports a CTA difference. Use the served ad catalog and export to verify the treatment.") == [
        "presentation (full cut)", "The traffic handoff also reports a CTA difference"]
    assert varied_items("Use the ad catalog to verify the treatment.") == ["presentation (full cut)"]
    assert varied_items("Check availability at a store. The button reads “Shop Now”.") == ["Check availability at a store"]


def test_offline_case71_varied_has_no_instruction_text(store):
    row, _ = build_row(store, store.request("case_71"))
    assert all("Use the ad catalog" not in v for c in row["comparisons"] for v in c["varied"])
    assert row["comparisons"][0]["varied"] == ["presentation (full cut)"]


def test_llm_varied_instruction_text_is_ignored(store):
    req = store.request("case_71")
    base, _ = build_row(store, req)
    comp = base["comparisons"][0]
    raw = {"comparisons": [{"status": "analyzed", "comparison_id": comp["comparison_id"], "arms": comp["arms"],
                            "varied": ["Use the ad catalog and the delivery playback window to verify the treatment"]}], "rationale": "ok"}
    row, _, _ = merge_compose(store, req, base, raw, set(), None, None, {})
    assert row["comparisons"][0]["varied"] == ["presentation (full cut)"]


# ---- GAP 2: record-sourced pricing ---------------------------------------------------------
Q50 = "Use the signed New York placement quote to price the test and decide whether both arms can report by January 31."
PRICING50 = {"per_arm_usd": 22, "fees_usd": 6, "arms": 2, "start_date": "2026-01-28", "sample_per_arm": 15, "available_per_arm": 34,
             "daily_per_arm": 18, "review_days": 2, "result_needed_by": "2026-01-31", "source_id": "ad-limit_10"}


def test_record_pricing_accepted_when_numbers_are_in_the_record(store):
    rec = store.ad_limit_rows["ad-limit_10"]["reason"]
    got = _ground_pricing(Q50, PRICING50, rec, "ad-limit_10")
    assert got and got["per_arm_usd"] == 22 and got["fees_usd"] == 6 and got["reporting_days"] == 2
    assert got["sample_per_arm"] == 15 and got["daily_per_arm"] == 18 and got["start_date"] == "2026-01-28"
    assert _ground_pricing(Q50, PRICING50, None, None) is None  # without the record the numbers are ungrounded


def test_record_pricing_rejected_when_numbers_are_not_in_the_record(store):
    rec = store.ad_limit_rows["ad-limit_10"]["reason"]
    assert _ground_pricing(Q50, {**PRICING50, "per_arm_usd": 30}, rec, "ad-limit_10") is None
    got = _ground_pricing(Q50, {**PRICING50, "sample_per_arm": 16, "start_date": "2026-01-29"}, rec, "ad-limit_10")
    assert got["sample_per_arm"] is None and got["start_date"] is None  # unsupported details are dropped


def test_record_pricing_rejected_end_to_end_for_unrelated_record(store, tmp_path):
    req = store.request("case_01")
    other = next(i for i, r in store.ad_limit_rows.items() if "arm" not in r["reason"].lower())
    tr = CaseTrace("case_01", "t")
    assert _planner.test_cost_from_pricing(req, {**PRICING50, "source_id": other}, 100.0, tr, store) is None


def test_case50_feasibility_arithmetic_from_the_record(store):
    req = store.request("case_50")
    tr = CaseTrace("case_50", "t")
    c = _planner.test_cost_from_pricing(req, PRICING50, 120.0, tr, store)
    assert c["estimated_cost_usd"] == 50 and c["available_for_test_usd"] == 120 and c["fits_budget"] is True
    assert c["delivery_days"] == 1 and c["review_days"] == 2 and c["start_date"] == "2026-01-28"
    assert c["result_date"] == "2026-01-31" and c["fits_deadline"] is True and c["fits_sample"] is True
    assert c["source_id"] == "ad-limit_10"
    tight = _planner.test_cost_from_pricing(req, PRICING50, 40.0, tr, store)
    assert tight["fits_budget"] is False and tight["shortfall_usd"] == 10


def test_case50_regex_backup_reads_the_record(store):
    req = store.request("case_50")
    recs = quote_records(store, req)
    assert recs and recs[0][0] == "ad-limit_10"
    p = parse_test_pricing(req.question, recs, req.as_of)
    assert (p["per_arm_usd"], p["fees_usd"], p["sample_per_arm"], p["available_per_arm"], p["daily_per_arm"]) == (22, 6, 15, 34, 18)
    assert (p["review_days"], p["start_date"], p["result_needed_by"], p["source_id"]) == (2, "2026-01-28", "2026-01-31", "ad-limit_10")
    c = _planner.test_cost_from_pricing(req, None, 120.0, CaseTrace("case_50", "t"), store)  # the LLM gave nothing
    assert c["estimated_cost_usd"] == 50 and c["result_date"] == "2026-01-31" and c["fits_deadline"] is True


def test_case138_deadline_from_question_and_record(store):
    req = store.request("case_138")
    c = _planner.test_cost_from_pricing(req, None, 200.0, CaseTrace("case_138", "t"), store)
    assert c["estimated_cost_usd"] == 46 and c["delivery_days"] == 1 and c["result_date"] == "2026-12-13" and c["fits_deadline"] is True


def test_estimate_test_cost_sample_and_deadline_rules():
    c = estimate_test_cost(22, 2, 6, 100, None, 2, "2026-01-27", "2026-01-30", start_date="2026-01-28",
                           sample_per_arm=40, available_per_arm=34, daily_per_arm=18)
    assert c["delivery_days"] == 3 and c["result_date"] == "2026-02-02" and c["fits_deadline"] is False and c["fits_sample"] is False
    # no result date wanted: fits_deadline stays unset
    assert estimate_test_cost(22, 2, 0, 100, 1, 2, "2026-01-27", None)["fits_deadline"] is None
    # the question's price and counts still work as before
    c2 = estimate_test_cost(25, 2, 0, 30, None, None, "2026-01-10", None)
    assert c2["fits_budget"] is False and "result_date" not in c2


def test_case50_plan_cites_the_quote_record(store, tmp_path):
    def respond(call):
        if call["task"] == "interpret":
            return {"overrides": {}, "needs": {"propose_test": True}, "test_pricing": PRICING50, "question_intent": "x", "notes": []}
        return {"creative_recommendations": [], "comparisons": [], "evidence_ref_details": {}, "rationale": "Plain rationale."}

    row = plan_case("case_50", store, _client(tmp_path, respond), run_id="t", traces_dir=tmp_path)
    prop = [c for c in row["comparisons"] if c.get("status") == "proposed"][0]
    assert prop["estimated_cost_usd"] == 50 and prop["fits_budget"] is True and prop["fits_deadline"] is True
    assert (prop["sample_per_arm"], prop["delivery_days"], prop["review_days"], prop["result_date"]) == (15, 1, 2, "2026-01-31")
    assert "ad-limit_10" in {r["source_id"] for r in row["evidence_refs"]}
    assert validate_row(store, store.request("case_50"), row) == []


# ---- --redo ----------------------------------------------------------------------------------
def test_parse_case_list(tmp_path):
    assert main.parse_case_list(None) == set()
    assert main.parse_case_list("case_1, case_2,,case_3") == {"case_1", "case_2", "case_3"}
    f = tmp_path / "redo.txt"
    f.write_text("case_5\n\n# note\ncase_6  # trailing\n", encoding="utf-8")
    assert main.parse_case_list(f"@{f}") == {"case_5", "case_6"}
    with pytest.raises(OSError):
        main.parse_case_list(f"@{tmp_path / 'missing.txt'}")


def test_redo_replans_listed_cases_and_combines_with_redo_fallbacks(store, tmp_path):
    for cid, degraded in (("case_01", False), ("case_02", False), ("case_03", True)):
        req = store.request(cid)
        row = build_row(store, req)[0]
        tr = CaseTrace(cid, "run-x", {})
        if degraded:
            tr.add("fallback", "compose", output_summary="quota")
        tr.finish(row)
        tr.save(tmp_path)
    partial: dict = {}
    r1, r2, r3 = (store.request(c) for c in ("case_01", "case_02", "case_03"))
    assert main._resume_row(store, r1, partial, tmp_path) is not None
    assert main._resume_row(store, r1, partial, tmp_path, redo={"case_01"}) is None
    assert main._resume_row(store, r2, partial, tmp_path, redo={"case_01"}) is not None
    assert main._resume_row(store, r3, partial, tmp_path, redo_fallbacks=True, redo={"case_01"}) is None
    assert main._resume_row(store, r2, partial, tmp_path, redo_fallbacks=True, redo={"case_01"}) is not None


def test_redo_cli_rejects_unknown_ids(capsys):
    assert main.main(["--offline", "--sample", "--redo", "case_999999"]) == 2
    assert "Unknown --redo" in capsys.readouterr().err
