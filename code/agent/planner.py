"""Per-case orchestration: evidence -> interpret (LLM) -> validated overrides -> solve -> compose (LLM) -> validate.

Deterministic code owns every number; the LLM supplies constraint overrides (validated, cited) and text.
Any LLM failure degrades to the offline composition for that stage and is recorded in the trace.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from datetime import date
from fractions import Fraction
from pathlib import Path

from .ab_validity import asks_about_assignment
from .compose_merge import default_detail, keep_valid, merge_compose, numbers
from .data import DataStore, Request
from .llm import LLMConfigError, LLMError
from .metrics import PairMetrics, all_pair_metrics, meets
from .optimizer import AllocationResult
from .overrides import check_source, validate_overrides
from .pipeline_offline import build_row
from .playback import ad_playback, pack_playback
from .required_outputs import (
    derived_figures,
    drop_proposed_tests,
    ensure_roster_assignment,
    fallback_assignment_test,
    fallback_creative,
    fallback_test,
    missing_outputs,
    pick_element,
    required_outputs,
    target_ad,
    zero_count_condition,
)
from .signals import WORD_NUMBERS, detect_required_outputs, parse_test_pricing
from .tools import ToolContext, case_ad_ids, estimate_test_cost, pair_dict, scope_region
from .trace import TRACES_DIR, CaseTrace, clip
from .validator import validate_row

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
INTERPRET_SCHEMA = {"type": "object", "required": ["overrides", "needs"]}
COMPOSE_SCHEMA = {"type": "object", "required": ["rationale"]}
MAX_CREATIVE_ADS = 8
_VERSION_RE = re.compile(r"version:\s*(\S+?)\s*-->")


def load_prompt(name: str) -> tuple[str, str, str]:
    """(text, version, sha256) of prompts/<name>.md."""
    text = (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")
    m = _VERSION_RE.search(text)
    return text, (m.group(1) if m else "0"), hashlib.sha256(text.encode("utf-8")).hexdigest()


def prompt_versions() -> dict[str, dict]:
    out = {}
    for n in ("interpret", "compose"):
        _, v, sha = load_prompt(n)
        out[n] = {"version": v, "sha256": sha[:16]}
    return out


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str)


# ---- evidence packs ----------------------------------------------------------------------
def _step_lines(result: AllocationResult, limit: int = 40) -> list[str]:
    lines = []
    for s in result.steps[:limit]:
        if s["action"] == "funded":
            lines.append(f"{s['ad_id']}/{s['scope_id']} funded ${s['amount']:g} ({s['reason']})")
        else:
            lines.append(f"{s['ad_id']}/{s['scope_id']} skipped: {s['reason']}")
    return lines


def _gist(creative: dict | None) -> str | None:
    if not creative or not creative.get("items"):
        return None
    it = creative["items"][0]
    if it.get("kind") == "video":
        return clip(f"video; opening: {it.get('opening_scene')}; demo first at {it.get('demo_first_appears')}", 200)
    return clip(f"image; {it.get('scene')}; text: {it.get('on_image_text')}", 200)


def _alloc_lines(store: DataStore, result: AllocationResult) -> list[dict]:
    return [
        {"ad_id": a["ad_id"], "scope_id": a["scope_id"], "region": scope_region(store, a["scope_id"]), "usd": a["amount"]}
        for a in result.allocations
    ]


_QUOTE_LIKE = re.compile(r"\barm\b|\bquote\b|\bslot\b|\bset-?up\b|\bafter delivery\b|\breview days?\b", re.I)


def _limit_entry(h: dict) -> dict:
    """Limit history entry; the full reason text is included when it reads like a test quote."""
    out = {k: h[k] for k in ("limit_id", "max_spend_usd", "effective_on", "future_effective")}
    if h.get("reason") and _QUOTE_LIKE.search(h["reason"]):
        out["reason"] = h["reason"]
    return out


def interpret_pack(ctx: ToolContext, pairs: list[dict], limits: list[dict], ab: list[dict], default_row: dict, default_result: AllocationResult) -> dict:
    store, req = ctx.store, ctx.req
    brief = ctx.call("get_brief")["text"] or ""
    scopes = [
        {
            "id": s["scope_id"],
            "region": s["region"],
            "country": s["country"],
            "audience": clip(s["audience"], 90),
            "language": s["language"],
            "platform": s["platform"],
            "os": s["os"],
            "eligible": s["eligible"],
            "cap_usd": s["max_spend_usd"],
        }
        for s in ctx.call("list_case_scopes")
    ]
    creatives = []
    for ad_id in case_ad_ids(store, req):
        c = ctx.call("get_creative", ad_id=ad_id)
        creatives.append(
            {"ad_id": ad_id, "brand": c.get("brand"), "cta": c.get("cta"), "copy": clip(c.get("ad_copy"), 300), "gist": _gist(c.get("creative"))}
        )
    segs = ctx.call("get_video_segments")
    return {
        "request": {
            k: v
            for k, v in asdict(req).items()
            if k not in ("campaign_id",) and v is not None
        },
        "brief": clip(brief, 1500),
        "scopes": scopes,
        "pairs": [_compact_pair(p) for p in pairs],
        "limits": [
            {
                "ad_id": lim["ad_id"],
                "scope_id": lim["scope_id"],
                "cap_in_force_usd": lim["cap_in_force_usd"],
                "history": [_limit_entry(h) for h in lim["history"]],
            }
            for lim in limits
        ],
        "ab_tests": [
            {
                "comparison_id": t["comparison_id"],
                "arms": [
                    {
                        "arm_id": a["arm_id"],
                        "ad_id": a["ad_id"],
                        "region": a["region"],
                        "outcomes": a["qualifying_outcomes"],
                        "cost_per_outcome": a["cost_per_outcome"],
                        "secondary": _sec_short(a["secondary"]),
                        "changed": clip(a["changed_element"], 240),
                        "viewers_saw": _viewed_short(a.get("what_viewers_saw")),
                    }
                    for a in t["arms"]
                ],
            }
            for t in ab
        ],
        "segments": [
            {
                "ad_id": s["ad_id"],
                "delivery_id": s["delivery_id"],
                "segments": len(s["segments"]),
                "played_window": _window_short(s.get("played_window")),
                "video_duration": (s.get("video_duration") or {}).get("mmss"),
            }
            for s in segs
        ],
        "creatives": creatives,
        "peer_ads": [
            {"ad_id": a["ad_id"], "brand": a["brand"], "copy": clip(a["ad_copy"], 160)}
            for a in ctx.store.ads_for_campaign(req.campaign_id, "peer")
        ],
        "default_plan": {
            "allocations": _alloc_lines(store, default_result),
            "unallocated": default_row["unallocated"],
            "steps": _step_lines(default_result),
        },
    }


def _window_short(w: dict | None) -> str | None:
    return f"{w['start']}-{w['end']}" if w else None


def _viewed_short(v: dict | None) -> dict | None:
    if not v:
        return None
    return {"played_window": _window_short(v.get("played_window")), "video_duration": (v.get("video_duration") or {}).get("mmss")}


def _sec_short(s: dict) -> dict:
    return {k: s[k] for k in ("value", "numerator", "denominator", "status", "meets_limit")}


def _compact_pair(p: dict) -> dict:
    return {
        "ad_id": p["ad_id"],
        "scope_id": p["scope_id"],
        "region": p["region"],
        "spend": p["spend_usd"],
        "outcomes": p["qualifying_outcomes"],
        "cost_per_outcome": p["cost_per_outcome"],
        "primary_status": p["primary_status"],
        "secondary": _sec_short(p["secondary"]),
    }


def _metric_extras(pm: PairMetrics, req: Request, value_per_unit: float | None) -> dict:
    """Deterministic derived figures the writer may quote (cushion, plus-one stress test, thresholds)."""
    out: dict = {}
    if pm.primary_status == "confirmed" and pm.qualifying_outcomes and pm.spend_usd:
        out["outcomes_per_100_usd"] = round(100 * pm.qualifying_outcomes / pm.spend_usd, 2)
    if req.objective == "net_value":
        out["net_value_usd"] = pm.net_value(value_per_unit if value_per_unit is not None else req.outcome_value_usd, req.incentive_cost_usd)
    if pm.secondary_status == "confirmed" and pm.denominator:
        num, den, op, lim = pm.numerator, pm.denominator, req.secondary_operator, req.secondary_limit_pct
        rate = 100 * num / den
        out["secondary_cushion_pp"] = round((lim - rate) if op == "<=" else (rate - lim), 2)
        out["secondary_rate_if_one_more_event"] = round(100 * (num + 1) / den, 2)
        out["meets_limit_if_one_more_event"] = meets(num + 1, den, op, lim)
        out["secondary_rate_if_one_fewer_event"] = round(100 * max(num - 1, 0) / den, 2)
        threshold = Fraction(str(lim)) * den / 100
        out["secondary_count_threshold"] = (
            {"max_allowed_count": int(threshold // 1)} if op == "<=" else {"min_required_count": -int(-threshold // 1)}
        )
    return out


def _arm_deltas(ab: list[dict]) -> dict[str, dict]:
    out = {}
    for t in ab:
        flagged = bool(t.get("assignment_issue"))  # randomized blocks only; never the pooled arm with the refill
        arms = [{**((a.get("randomized_only") if flagged else a) or {"primary_status": None}), "arm_id": a["arm_id"]} for a in t["arms"]]
        arms = [a for a in arms if a["primary_status"] == "confirmed"]
        if len(arms) == 2 and all(a["qualifying_outcomes"] for a in arms):
            a, b = arms
            d = {
                "outcomes_difference_b_minus_a": b["qualifying_outcomes"] - a["qualifying_outcomes"],
                "outcomes_lift_pct_b_vs_a": round(100 * (b["qualifying_outcomes"] / a["qualifying_outcomes"] - 1), 2),
            }
            if a["cost_per_outcome"] is not None and b["cost_per_outcome"] is not None:
                d["cost_per_outcome_difference_b_minus_a"] = round(b["cost_per_outcome"] - a["cost_per_outcome"], 2)
            out[t["comparison_id"]] = {"arm_a": a["arm_id"], "arm_b": b["arm_id"], **d}
            if flagged:
                out[t["comparison_id"]]["basis"] = "randomized blocks only"
    return out


def compose_pack(
    ctx: ToolContext,
    pairs: list[PairMetrics],
    result: AllocationResult,
    row: dict,
    ab: list[dict],
    creatives: list[dict],
    segments: list[dict],
    peers: list[dict],
    test_cost: dict | None,
    applied: dict,
    interpret_out: dict,
    required: dict | None = None,
    figures: dict | None = None,
    played_windows: dict | None = None,
) -> dict:
    store, req = ctx.store, ctx.req
    funded = {(a["ad_id"], a["scope_id"]): a["amount"] for a in result.allocations}
    vmap = {}
    for key in ("value_per_unit",):
        vmap = (applied.get(key) or {}).get("values", {})
    metrics = []
    for pm in pairs:
        if not pm.delivery_ids:
            continue
        d = pair_dict(store, req, pm)
        m = _compact_pair(d)
        m["funded_usd"] = funded.get((pm.ad_id, pm.scope_id))
        m["refs"] = pm.outcome_report_ids + pm.secondary_report_ids
        m.update(_metric_extras(pm, req, vmap.get(pm.ad_id)))
        metrics.append(m)
    return {
        "request": {k: v for k, v in asdict(req).items() if v is not None},
        "question_intent": interpret_out.get("question_intent"),
        "needs": interpret_out.get("needs"),
        "required_outputs": required,
        "derived_figures": figures,
        "allocation": _alloc_lines(store, result),
        "unallocated": result.unallocated,
        "step_log": _step_lines(result),
        "metrics": metrics,
        "ab_tests": ab,
        "arm_deltas": _arm_deltas(ab),
        "segments": segments,
        "played_windows": played_windows or {},
        "creatives": creatives,
        "peers": peers,
        "test_cost": test_cost,
        "overrides_applied": applied,
        "evidence_refs": row["evidence_refs"],
        "draft_comparisons": [c for c in row["comparisons"] if c.get("status") == "analyzed"],
    }


# ---- LLM stage helper --------------------------------------------------------------------
def _llm_stage(trace: CaseTrace, llm, task: str, prompt: tuple[str, str, str], user: str, schema: dict, max_tokens: int):
    """Run one JSON LLM call, record it in the trace. Returns the dict, or None after recording a fallback."""
    system, version, _ = prompt
    sha = hashlib.sha256((system + user).encode("utf-8")).hexdigest()
    try:
        data, meta = llm.complete_json(task, system, user, schema=schema, max_output_tokens=max_tokens)
    except LLMConfigError:
        raise
    except (LLMError, ValueError) as exc:
        trace.add("fallback", task, input_summary=f"{task} LLM stage failed", output_summary=clip(f"{type(exc).__name__}: {exc}", 300))
        return None
    trace.add(
        "llm",
        task,
        input_summary=f"prompt {task}-v{version} sha256={sha[:16]} chars={len(system) + len(user)}",
        output_summary=", ".join(data.keys()) if isinstance(data, dict) else type(data).__name__,
        provider=meta["provider"],
        model=meta["model"],
        input_tokens=meta["input_tokens"],
        output_tokens=meta["output_tokens"],
        cache_hit=meta["cache_hit"],
        latency_ms=meta["latency_ms"],
        prompt_sha256=sha,
    )
    return data if isinstance(data, dict) else None


# ---- test pricing ------------------------------------------------------------------------
def _num(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 else None


def _int(x) -> int | None:
    return x if isinstance(x, int) and not isinstance(x, bool) and x >= 0 else None


def _price_in_question(question: str, value: float) -> bool:
    forms = {f"{value:g}", f"{value:.2f}"}
    return any(re.search(rf"(?<![\d.]){re.escape(f)}(?!\d|\.\d)", question) for f in forms)


_EXTRA_WORDS = {1: ("once", "one-time", "single"), 2: ("twice", "both", "pair")}


def _count_in_question(question: str, n: int) -> bool:
    """An integer (arms, days, sample) must be stated as a digit or a number word in the text."""
    words = [w for w, v in WORD_NUMBERS.items() if v == n] + list(_EXTRA_WORDS.get(n, ()))
    return bool(re.search(rf"(?<![\d.]){n}(?!\d)", question)) or any(re.search(rf"\b{w}\b", question, re.I) for w in words)


def _date_in_text(text: str, iso: str) -> bool:
    """The month and day of an ISO date appear in the text (as 2026-01-28, 'January 28' or 'Jan 28th')."""
    if iso in text:
        return True
    try:
        d = date.fromisoformat(iso)
    except (TypeError, ValueError):
        return False
    month = d.strftime("%B")
    return bool(re.search(rf"\b(?:{month}|{month[:3]})\.?\s+0?{d.day}(?!\d)", text, re.I))


def record_text(store: DataStore, req: Request, source_id) -> str | None:
    """Text of a visible record in this case (a limit reason, comparison text, ad copy, or the question)."""
    if check_source(store, req, source_id) is not None:
        return None
    kind = (store.resolve_source(source_id) or ("", None))[0]
    if kind == "ad-limit":
        return store.ad_limit_rows[source_id]["reason"]
    if kind == "ab-test":
        return " ".join(f"{r['assignment_method']} {r['changed_element']} {r['held_fixed']}" for r in store.ab_comparison(source_id))
    if kind == "ad":
        ad = store.ad(source_id)
        return f"{ad['ad_copy']} {ad['cta']}"
    if kind == "case":
        return req.question
    return None


def quote_records(store: DataStore, req: Request) -> list[tuple[str, str]]:
    """(limit id, reason) of visible ad-limit records that quote test prices per arm, newest first."""
    scopes = {s["scope_id"] for s in store.scopes_for_case(req.case_id)}
    rows = [
        r
        for r in store.ad_limit_rows.values()
        if r["scope_id"] in scopes
        and r["reported_on"] <= req.as_of
        and re.search(r"\barm\b", r["reason"], re.I)
        and not re.search(r"\bprovisional\b|too late|not a per-arm", r["reason"], re.I)
    ]
    rows.sort(key=lambda r: (r["reported_on"], r["limit_id"]), reverse=True)
    return [(r["limit_id"], r["reason"]) for r in rows]


def _ground_pricing(question: str, pricing, record: str | None = None, source_id: str | None = None) -> dict | None:
    """Validated pricing dict, or None. Every number must appear in the question or in the cited record."""
    if not isinstance(pricing, dict):
        return None
    text = f"{question}\n{record}" if record else question
    per_arm, fees = _num(pricing.get("per_arm_usd")), _num(pricing.get("fees_usd")) or 0.0
    if per_arm is None or (per_arm and not _price_in_question(text, per_arm)) or (fees and not _price_in_question(text, fees)):
        return None
    if per_arm == 0 and not fees:
        return None
    arms = pricing.get("arms")
    arms = arms if isinstance(arms, int) and not isinstance(arms, bool) and 1 <= arms <= 6 and _count_in_question(text, arms) else 2

    def counted(key: str, *aliases: str) -> int | None:
        for k in (key, *aliases):
            v = _int(pricing.get(k))
            if v is not None and _count_in_question(text, v):
                return v
        return None

    start = pricing.get("start_date")
    start = start if isinstance(start, str) and _date_in_text(text, start) else None
    return {
        "per_arm_usd": per_arm,
        "fees_usd": fees,
        "arms": arms,
        "delivery_days": counted("delivery_days"),
        "reporting_days": counted("reporting_days", "review_days"),
        "start_date": start,
        "sample_per_arm": counted("sample_per_arm"),
        "available_per_arm": counted("available_per_arm"),
        "daily_per_arm": counted("daily_per_arm"),
        "result_needed_by": pricing.get("result_needed_by"),
        "source_id": source_id,
    }


def test_cost_from_pricing(req: Request, pricing, unallocated: float, trace: CaseTrace, store: DataStore | None = None) -> dict | None:
    """Prices come from the LLM (or the regex backup). Each number must appear in the question or in the
    record the pricing cites (``source_id``, e.g. a visible ad-limit quote). Arithmetic is code."""
    source_id, record = None, None
    if store is not None and isinstance(pricing, dict) and pricing.get("source_id"):
        record = record_text(store, req, pricing["source_id"])
        source_id = pricing["source_id"] if record else None
    grounded = _ground_pricing(req.question, pricing, record, source_id)
    if grounded is None:
        if pricing:
            trace.add("fallback", "test_pricing", output_summary=f"pricing ignored: not grounded in the question or cited record: {clip(pricing, 160)}")
        records = quote_records(store, req) if store is not None else []
        backup = parse_test_pricing(req.question, records, req.as_of)
        b_source = (backup or {}).get("source_id")
        b_record = dict(records).get(b_source) if b_source else None
        grounded = _ground_pricing(req.question, backup, b_record, b_source)
        if grounded is None:
            return None
        trace.add("fallback", "test_pricing", output_summary=f"pricing parsed from the request text/records: {clip(grounded, 240)}", source_ids=[b_source] if b_source else [])
    needed_by = grounded["result_needed_by"]
    try:
        if needed_by:
            date.fromisoformat(needed_by)
    except (TypeError, ValueError):
        needed_by = None
    dd, rd = grounded["delivery_days"], grounded["reporting_days"]
    sample, daily = grounded["sample_per_arm"], grounded["daily_per_arm"]
    has_timing = dd is not None or rd is not None or (sample is not None and daily)
    cost = estimate_test_cost(
        grounded["per_arm_usd"], grounded["arms"], grounded["fees_usd"], unallocated, dd, rd, req.as_of,
        needed_by if has_timing else None,
        start_date=grounded["start_date"], sample_per_arm=sample,
        available_per_arm=grounded["available_per_arm"], daily_per_arm=daily,
    )
    if grounded["source_id"]:
        cost["source_id"] = grounded["source_id"]
    return cost


def quote_ref(test_cost: dict | None) -> dict | None:
    """Evidence reference (code-built detail) for the record a test quote came from."""
    if not test_cost or not test_cost.get("source_id"):
        return None
    bits = [f"${test_cost['per_arm_cost_usd']:g} per arm for {test_cost['arms']} arms (estimated ${test_cost['estimated_cost_usd']:g} with fees)"]
    if test_cost.get("sample_per_arm") is not None:
        bits.append(f"{test_cost['sample_per_arm']} per arm needed" + (f", {test_cost['available_per_arm']} available" if test_cost.get("available_per_arm") is not None else ""))
    if test_cost.get("result_date"):
        bits.append(f"result date {test_cost['result_date']}")
    return {"source_id": test_cost["source_id"], "detail": "Test quote: " + "; ".join(bits) + "."}


def _ensure_quote_ref(row: dict, test_cost: dict | None) -> None:
    ref = quote_ref(test_cost)
    if ref and all(r["source_id"] != ref["source_id"] for r in row["evidence_refs"]):
        row["evidence_refs"].append(ref)


def _ensure_condition_ref(row: dict, cond: dict | None) -> None:
    """Cite the outcome report that decides a stated "only if ... settled count of zero" condition."""
    if not cond or not cond.get("report_id") or any(r["source_id"] == cond["report_id"] for r in row["evidence_refs"]):
        return
    if cond["status"] == "pending":
        what = f"pending (settles {cond['settles_on']}), reported {cond['reported_on']}"
    else:
        what = f"settled count {cond['count']}, reported {cond['reported_on']}"
    row["evidence_refs"].append({"source_id": cond["report_id"], "detail": f"Latest visible outcome report for {cond['ad_id']} ({cond['delivery_id']}): {what}."})


# ---- the case plan -----------------------------------------------------------------------
def plan_case(
    case_id: str,
    store: DataStore,
    llm,
    trace: CaseTrace | None = None,
    run_id: str = "adhoc",
    traces_dir: Path | str | None = TRACES_DIR,
) -> dict:
    req = store.request(case_id)
    trace = trace or CaseTrace(case_id, run_id, asdict(req))
    try:
        row = _plan(ctx=ToolContext(store, req, trace), llm=llm, trace=trace)
    except LLMConfigError:
        raise
    except Exception as exc:  # noqa: BLE001 - never lose a case; degrade to the offline plan
        trace.add("fallback", "plan_case", output_summary=clip(f"{type(exc).__name__}: {exc}", 300))
        row = build_row(store, req)[0]
        trace.data["validator_issues"] = validate_row(store, req, row)
    trace.finish(row)
    if traces_dir is not None:
        trace.save(traces_dir)
    return row


def _plan(ctx: ToolContext, llm, trace: CaseTrace) -> dict:
    store, req = ctx.store, ctx.req
    stats = trace.data
    # 1. deterministic evidence
    ctx.call("get_request")
    perf = ctx.call("get_scope_performance")
    limits = ctx.call("get_ad_limits")
    ab = ctx.call("get_ab_tests")
    default_row, default_result = build_row(store, req)
    trace.add(
        "optimizer",
        "default_plan",
        output_summary=f"{len(default_result.allocations)} funded, unallocated {default_result.unallocated}",
        source_ids=[a["scope_id"] for a in default_result.allocations],
    )

    # 2. interpret
    interpret = load_prompt("interpret")
    pack = interpret_pack(ctx, perf, limits, ab, default_row, default_result)
    out = _llm_stage(trace, llm, "interpret", interpret, dumps(pack), INTERPRET_SCHEMA, 2500) or {}
    stats["overrides_proposed"] = out.get("overrides")
    ov, applied, dropped = validate_overrides(store, req, out.get("overrides"))
    stats["overrides_applied"], stats["overrides_dropped"] = applied, dropped
    if dropped:
        trace.add("validator", "overrides", output_summary=f"dropped {len(dropped)}: {clip(dropped, 400)}")

    # 3. solve with validated overrides
    pairs = all_pair_metrics(store, req)
    row, result = build_row(store, req, ov)
    trace.add(
        "optimizer",
        "allocate",
        input_summary=clip(applied, 200),
        output_summary=f"{len(result.allocations)} funded, unallocated {result.unallocated}",
        source_ids=[a["scope_id"] for a in result.allocations],
    )

    # 4. evidence the write-up needs
    needs = out.get("needs") if isinstance(out.get("needs"), dict) else {}
    required = required_outputs(req.question, needs)
    stats["interpret_needs"], stats["required_outputs"] = needs, required
    trace.add(
        "validator",
        "required_outputs",
        input_summary=f"interpret needs: {clip(needs, 200)}",
        output_summary=f"required: {clip(required, 200)}; signals from the question: {clip(detect_required_outputs(req.question), 200)}",
    )
    cond = zero_count_condition(store, req)
    if cond:
        required["proposed_test"] = cond["met"]  # the stated condition decides, not the interpret stage
        stats["required_outputs"], stats["conditional_test"] = required, cond
        trace.add(
            "validator",
            "conditional_test",
            input_summary=f"follow-up test for {cond['ad_id']} only if the current cohort has a settled count of zero",
            output_summary=clip(f"met={cond['met']} status={cond['status']} count={cond['count']} report={cond['report_id']}: {cond['note']}", 400),
            source_ids=[cond["report_id"]] if cond["report_id"] else [],
        )
    issue_tests = [t for t in ab if t.get("assignment_issue")]
    assign_test = bool(issue_tests) and asks_about_assignment(req.question)
    if assign_test:
        required["proposed_test"] = True  # a contaminated arm: the clean rerun is part of the answer
        stats["required_outputs"], stats["assignment_issue"] = required, [t["assignment_issue"] for t in issue_tests]
        trace.add(
            "validator",
            "assignment_issue",
            input_summary=f"non-randomized delivery in {', '.join(t['comparison_id'] for t in issue_tests)}",
            output_summary=clip(issue_tests[0]["assignment_issue"]["summary"], 300) + " Rerun with random roster assignment is required.",
            source_ids=[t["comparison_id"] for t in issue_tests] + [i for t in issue_tests for i in t["assignment_issue"]["excluded_delivery_ids"]],
        )
    case_ads = set(case_ad_ids(store, req))
    campaign_ads = {a["ad_id"]: a for a in store.ads_for_campaign(req.campaign_id)}
    want = [a for a in (needs.get("creative_inspection") or []) if isinstance(a, str) and (a in campaign_ads)]
    funded_ads = list(dict.fromkeys(a["ad_id"] for a in result.allocations))
    cond_ad = [cond["ad_id"]] if cond and cond["met"] else []
    creative_ads = list(dict.fromkeys(want + funded_ads + cond_ad))[:MAX_CREATIVE_ADS]
    creatives = [ctx.call("get_creative", ad_id=a) for a in creative_ads]
    need_segments = needs.get("propose_test") or needs.get("new_creative_brief") or required["proposed_test"] or required["creative_recommendation"]
    seg_ads = [a for a in want if a in case_ads] + (funded_ads if need_segments else []) + cond_ad
    segments = []
    for a in dict.fromkeys(seg_ads):
        segments.extend(ctx.call("get_video_segments", ad_id=a))
    peer_ids = [a for a in want if campaign_ads[a]["ad_source"] == "peer"]
    peers = []
    if peer_ids:
        for pid in peer_ids:
            peers.extend(ctx.call("get_peer_benchmarks", ad_id=pid))
    test_cost = test_cost_from_pricing(req, out.get("test_pricing"), result.unallocated, trace, store)
    if test_cost and test_cost.get("source_id") and not required["proposed_test"]:
        required["proposed_test"] = True  # a signed test quote in the records means a test is being priced
        stats["required_outputs"] = required
    if cond:
        required["proposed_test"] = cond["met"]
        stats["required_outputs"] = required
    if test_cost:
        trace.add("tool", "estimate_test_cost", input_summary=clip(out.get("test_pricing"), 200), output_summary=clip(test_cost, 300))

    # 5. compose
    base_row = row
    _ensure_quote_ref(base_row, test_cost)
    _ensure_condition_ref(base_row, cond)
    playback = ad_playback(store, req, ctx.catalog_path)
    shown_ads = case_ads | set(creative_ads) | {a["ad_id"] for t in ab for a in t["arms"]}
    played_windows = {a: pack_playback(playback[a]) for a in sorted(shown_ads) if a in playback}
    compose = load_prompt("compose")
    figures = derived_figures(store, req, result.allocations, result.unallocated, limits, test_cost)
    cpack = compose_pack(
        ctx, pairs, result, base_row, ab, [_trim_creative(c) for c in creatives], segments, peers, test_cost, applied, out, required, figures,
        played_windows,
    )
    if cond:
        cpack["conditional_test"] = {k: v for k, v in cond.items() if v is not None and k != "applies"}
    cpack_json = dumps(cpack)
    allowed = numbers(cpack_json) | numbers(req.question)
    raw = _llm_stage(trace, llm, "compose", compose, cpack_json, COMPOSE_SCHEMA, 4500)
    issues: list[str] = []
    if raw is not None:
        row, issues, drops = merge_compose(store, req, base_row, raw, allowed, test_cost, required, playback)
        if drops:
            trace.add("validator", "compose_sanitize", output_summary=clip(drops, 400))
    else:
        row = base_row
    repaired = False

    def repair(problems: list[str], previous, keep_first: bool) -> None:
        nonlocal row, issues, repaired
        repaired = True
        user = dumps({**cpack, "issues_to_fix": problems[:8], "previous_output": previous})
        raw2 = _llm_stage(trace, llm, "compose_repair", compose, user, COMPOSE_SCHEMA, 4500)
        if raw2 is not None:
            row2, issues, drops2 = merge_compose(store, req, base_row, raw2, allowed, test_cost, required, playback)
            if drops2:
                trace.add("validator", "compose_sanitize", output_summary=clip(drops2, 400))
            if keep_first:
                row, kept = keep_valid(row, row2, base_row)
                if kept:
                    trace.add("validator", "keep_valid_items", output_summary=f"repair dropped valid items; kept from the first output: {clip(kept, 300)}")
            else:
                row = row2

    if issues and raw is not None:
        repair(issues, raw, keep_first=True)

    funded_by_amount = list(dict.fromkeys(a["ad_id"] for a in sorted(result.allocations, key=lambda x: -x["amount"])))
    order = funded_by_amount + [a for a in sorted(case_ads) if a not in funded_by_amount]
    ads = {a: store.ad(a) for a in order}
    if cond and cond["met"]:
        ads.setdefault(cond["ad_id"], store.ad(cond["ad_id"]))

    def enforce_condition() -> None:
        """A stated "only if" condition that is not met means no proposed test is output."""
        if cond and not cond["met"]:
            n = drop_proposed_tests(row)
            if n:
                trace.add("validator", "conditional_test_strip", output_summary=f"removed {n} proposed test(s): {clip(cond['note'], 240)}")

    def fill_required(allow_llm: bool) -> None:
        """One targeted re-prompt for missing required items, then deterministic fallbacks. All recorded."""
        nonlocal row
        miss = missing_outputs(row, required)
        if not miss:
            return
        trace.add("validator", "required_outputs_missing", output_summary=f"missing after compose: {miss}")
        if allow_llm and raw is not None:
            note = [f"required output missing: {m}; return only that item" for m in miss]
            raw3 = _llm_stage(trace, llm, "compose_missing", compose, dumps({**cpack, "only_return": miss, "issues_to_fix": note}), COMPOSE_SCHEMA, 3000)
            if raw3 is not None:
                row3, _, drops3 = merge_compose(store, req, base_row, raw3, allowed, test_cost, required, playback)
                if drops3:
                    trace.add("validator", "compose_sanitize", output_summary=clip(drops3, 400))
                if "proposed_test" in miss:
                    row["comparisons"] = row["comparisons"] + [c for c in row3["comparisons"] if c.get("status") == "proposed"][:1]
                if "creative_recommendation" in miss:
                    row["creative_recommendations"] = row3["creative_recommendations"]
                have = {r["source_id"] for r in row["evidence_refs"]}
                row["evidence_refs"] += [r for r in row3["evidence_refs"] if r["source_id"] not in have]
            miss = missing_outputs(row, required)
            trace.add("validator", "required_outputs_after_reprompt", output_summary=f"still missing: {miss}")
        target, _ = target_ad(order, segments, pick_element(req.question))
        if "proposed_test" in miss:
            entry, target = fallback_test(req, req.question, cond_ad or order, segments, ads, test_cost)
            if assign_test:
                entry = fallback_assignment_test(req, issue_tests[0], test_cost) or entry
            if entry:
                row["comparisons"].append(entry)
                trace.add("fallback", "required_proposed_test", output_summary=clip(entry, 400))
        if "creative_recommendation" in miss:
            rec = fallback_creative(target, req.question, segments, ads, required["new_creative_brief"], required["proposed_test"])
            if rec:
                row["creative_recommendations"].append(rec)
                have = {r["source_id"] for r in row["evidence_refs"]}
                if rec["source_id"] not in have and (detail := default_detail(store, req, rec["source_id"])):
                    row["evidence_refs"].append({"source_id": rec["source_id"], "detail": detail})
                trace.add("fallback", "required_creative_recommendation", output_summary=clip(rec, 400), source_ids=[rec["source_id"]])
        still = missing_outputs(row, required)
        if still:
            trace.add("fallback", "required_outputs_unmet", output_summary=f"could not build: {still}")

    fill_required(allow_llm=True)
    if assign_test:
        for c in row["comparisons"]:
            if c.get("status") == "proposed":
                ensure_roster_assignment(c)
    enforce_condition()
    _ensure_quote_ref(row, test_cost)
    _ensure_condition_ref(row, cond)

    # 6. validate (+ one repair, then offline fallback for the failing fields)
    final_issues = validate_row(store, req, row)
    trace.add("validator", "validate_row", output_summary=f"{len(final_issues)} issues: {clip(final_issues, 300)}")
    if final_issues and raw is not None and not repaired:
        repair(final_issues, raw, keep_first=False)
        fill_required(allow_llm=False)
        final_issues = validate_row(store, req, row)
        trace.add("validator", "validate_row", output_summary=f"after repair: {len(final_issues)} issues: {clip(final_issues, 300)}")
    if final_issues:
        for field in ("creative_recommendations", "evidence_refs", "comparisons", "rationale"):
            if not final_issues:
                break
            row[field] = base_row[field]
            trace.add("fallback", f"offline_{field}", output_summary="restored offline composition after validator issues")
            final_issues = validate_row(store, req, row)
        fill_required(allow_llm=False)
        final_issues = validate_row(store, req, row)
        if final_issues and applied:
            trace.add("fallback", "drop_overrides", output_summary=clip(final_issues, 300))
            row = build_row(store, req)[0]
            final_issues = validate_row(store, req, row)
    enforce_condition()
    _ensure_quote_ref(row, test_cost)
    _ensure_condition_ref(row, cond)
    final_issues = validate_row(store, req, row)
    stats["required_outputs_missing"] = missing_outputs(row, required)
    stats["validator_issues"] = final_issues
    return row


def _trim_creative(c: dict) -> dict:
    return {
        "ad_id": c.get("ad_id"),
        "brand": c.get("brand"),
        "ad_source": c.get("ad_source"),
        "ad_copy": c.get("ad_copy"),
        "cta": c.get("cta"),
        "creative_inspected": c.get("creative_inspected"),
        "creative": c.get("creative"),
    }
