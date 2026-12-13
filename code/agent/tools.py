"""Agent tools: plain functions with JSON-serializable outputs, a registry, and trace recording.

Every function takes a ``ToolContext`` first (except ``estimate_test_cost``, which is pure). All
retrieval respects the request cutoff ``as_of``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from math import ceil
from pathlib import Path

from .ab_validity import classify_comparison
from .creative import describe_ad
from .data import DataStore, Request
from .metrics import PairMetrics, all_pair_metrics, pool_deliveries, round2
from .playback import arm_viewed, fmt_ms, playback_info, viewers_saw_note
from .trace import CaseTrace, clip

_ID_RE = re.compile(
    r"\b(?:case_\d+|scope_\d+|delivery_\d+|outcome-report_\d+|secondary-report_\d+|ad-limit_\d+"
    r"|ab-test_\d+|video-segment_\d+|ad_\d+)\b"
)


# ---- shared helpers ---------------------------------------------------------------------
def scope_region(store: DataStore, scope_id: str) -> str:
    s = store.scope(scope_id) or {}
    return s.get("region") or s.get("country") or scope_id


def case_ad_ids(store: DataStore, req: Request) -> list[str]:
    ids = {d["ad_id"] for s in store.scopes_for_case(req.case_id) for d in store.deliveries_for_scope(s["scope_id"])}
    return sorted(ids, key=lambda a: int(a.split("_")[-1]))


def pair_dict(store: DataStore, req: Request, pm: PairMetrics) -> dict:
    return {
        "ad_id": pm.ad_id,
        "scope_id": pm.scope_id,
        "region": scope_region(store, pm.scope_id),
        "delivery_ids": pm.delivery_ids,
        "spend_usd": round2(pm.spend_usd if pm.primary_status == "confirmed" else pm.total_spend_usd),
        "qualifying_outcomes": pm.qualifying_outcomes,
        "primary_status": pm.primary_status,
        "cost_per_outcome": pm.cost_per_outcome,
        "pending_outcome_deliveries": pm.pending_outcome_deliveries,
        "missing_outcome_deliveries": pm.missing_outcome_deliveries,
        "secondary": {
            "name": req.secondary_metric,
            "value": pm.secondary_value,
            "numerator": pm.numerator,
            "denominator": pm.denominator,
            "status": pm.secondary_status,
            "window_days": pm.secondary_window_days,
            "limit": req.secondary_limit_pct,
            "operator": req.secondary_operator,
            "meets_limit": pm.meets_limit,
        },
        "outcome_report_ids": pm.outcome_report_ids,
        "secondary_report_ids": pm.secondary_report_ids,
    }


def compact_creative(entry: dict | None, max_shots: int = 10) -> dict | None:
    """Trim a catalog entry to the details a model needs (timestamps, on-screen text, scene)."""
    if not entry:
        return None
    out = []
    for it in entry.get("items", []):
        d = dict(it.get("description") or {})
        if it.get("kind") == "video":
            d["shots"] = [
                {"start": s.get("start"), "end": s.get("end"), "description": clip(s.get("description", ""), 140)}
                for s in (d.get("shots") or [])[:max_shots]
            ]
            d["on_screen_text"] = (d.get("on_screen_text") or [])[:10]
        out.append({"file": it.get("file"), "kind": it.get("kind"), **d})
    return {"items": out}


# ---- tools -------------------------------------------------------------------------------
@dataclass
class ToolContext:
    store: DataStore
    req: Request
    trace: CaseTrace | None = None
    catalog_path: Path | str | None = None

    def call(self, name: str, **kwargs):
        tool = TOOLS[name]
        result = tool.fn(self, **kwargs) if tool.needs_ctx else tool.fn(**kwargs)
        if self.trace is not None:
            ids = list(dict.fromkeys(_ID_RE.findall(json.dumps(result, ensure_ascii=False, default=str))))[:40]
            self.trace.add(
                "tool",
                name,
                input_summary=json.dumps(kwargs, ensure_ascii=False, default=str),
                output_summary=summarize(result),
                source_ids=ids,
            )
        return result


def summarize(result) -> str:
    if isinstance(result, list):
        return f"{len(result)} items"
    if isinstance(result, dict):
        parts = [f"{k}={len(v)} items" if isinstance(v, list) else k for k, v in list(result.items())[:8]]
        return clip(", ".join(parts), 160)
    return clip(result, 160)


def get_request(ctx: ToolContext) -> dict:
    return asdict(ctx.req)


def get_brief(ctx: ToolContext) -> dict:
    return {"campaign_id": ctx.req.campaign_id, "text": ctx.store.brief(ctx.req.campaign_id)}


def list_case_scopes(ctx: ToolContext) -> list[dict]:
    keys = ("scope_id", "country", "region", "audience", "platform", "channel", "device", "os", "language", "age_band")
    return [
        {**{k: s[k] for k in keys}, "eligible": bool(s["eligible"]), "max_spend_usd": s["max_spend_usd"]}
        for s in ctx.store.scopes_for_case(ctx.req.case_id)
    ]


def get_scope_performance(ctx: ToolContext, scope_id: str | None = None, ad_id: str | None = None) -> list[dict]:
    """Pooled (ad, scope) metrics over deliveries visible at the cutoff, with statuses and limit checks."""
    pairs = all_pair_metrics(ctx.store, ctx.req, eligible_only=False)
    return [
        pair_dict(ctx.store, ctx.req, p)
        for p in pairs
        if (scope_id is None or p.scope_id == scope_id) and (ad_id is None or p.ad_id == ad_id)
    ]


def get_ad_limits(ctx: ToolContext, scope_id: str | None = None, ad_id: str | None = None) -> list[dict]:
    """Visible ad limits per (scope, ad), oldest first, with the future_effective flag."""
    store, req = ctx.store, ctx.req
    scopes = {s["scope_id"] for s in store.scopes_for_case(req.case_id)}
    pairs: dict[tuple[str, str], list] = {}
    for r in store.ad_limit_rows.values():
        if r["scope_id"] in scopes and (scope_id in (None, r["scope_id"])) and (ad_id in (None, r["ad_id"])):
            pairs.setdefault((r["scope_id"], r["ad_id"]), [])
    out = []
    for sid, ad in sorted(pairs):
        history = store.visible_ad_limits(sid, ad, req.as_of)
        if not history:
            continue
        in_force = [lim for lim in history if not lim.future_effective]
        out.append(
            {
                "scope_id": sid,
                "ad_id": ad,
                "region": scope_region(store, sid),
                "cap_in_force_usd": in_force[-1].max_spend_usd if in_force else None,
                "limit_in_force": in_force[-1].limit_id if in_force else None,
                "history": [
                    {
                        "limit_id": lim.limit_id,
                        "max_spend_usd": lim.max_spend_usd,
                        "remaining_capacity": lim.remaining_capacity,
                        "effective_on": lim.effective_on,
                        "reported_on": lim.reported_on,
                        "future_effective": lim.future_effective,
                        "reason": clip(lim.reason, 900),
                    }
                    for lim in history
                ],
            }
        )
    return out


def get_ab_tests(ctx: ToolContext, comparison_id: str | None = None) -> list[dict]:
    """Completed comparisons visible at the cutoff: both arms with pooled metrics and the design text."""
    store, req = ctx.store, ctx.req
    scope_ids = {s["scope_id"] for s in store.scopes_for_case(req.case_id)}
    out = []
    for cid in store.comparison_ids_for_scopes(scope_ids):
        if comparison_id and cid != comparison_id:
            continue
        if not store.comparison_visible(cid, req.as_of):
            continue
        rows = store.ab_comparison(cid)
        cls = classify_comparison(store, cid)
        excluded = {e["delivery_id"]: e for e in cls["excluded"]}
        arms: dict[str, list[dict]] = {}
        for r in rows:
            arms.setdefault(r["arm_id"], []).append(r)
        arm_out = []
        for arm_id in sorted(arms):
            dels = [store.deliveries[r["delivery_id"]] for r in arms[arm_id] if r["delivery_id"] in store.deliveries]
            if not dels:
                continue
            pm = pool_deliveries(store, req, dels[0]["ad_id"], dels[0]["scope_id"], dels)
            first = arms[arm_id][0]
            arm_out.append(
                {
                    **pair_dict(store, req, pm),
                    "arm_id": arm_id,
                    "assignment_method": first["assignment_method"],
                    "changed_element": first["changed_element"],
                    "held_fixed": first["held_fixed"],
                }
            )
            if excluded:
                arm_out[-1]["pooled_metrics_note"] = "pooled over ALL deliveries of the arm, including any non-randomized refill"
                arm_out[-1]["excluded_deliveries"] = [
                    {"delivery_id": d["delivery_id"], "reason": excluded[d["delivery_id"]]["reason"]}
                    for d in dels
                    if d["delivery_id"] in excluded
                ]
                ok = [d for d in dels if d["delivery_id"] not in excluded]
                if ok:
                    rpm = pool_deliveries(store, req, ok[0]["ad_id"], ok[0]["scope_id"], ok)
                    arm_out[-1]["randomized_only"] = pair_dict(store, req, rpm)
            viewed = arm_viewed(store, req, dels[0]["ad_id"], [d["delivery_id"] for d in dels], ctx.catalog_path)
            if viewed:
                arm_out[-1]["what_viewers_saw"] = viewed
        test = {"comparison_id": cid, "reported_on": max(r["reported_on"] for r in rows), "arms": arm_out}
        if excluded:
            test["assignment_issue"] = {
                "summary": cls["summary"],
                "main_scope": cls["main_scope"],
                "excluded_delivery_ids": sorted(excluded),
                "compare": "use each arm's randomized_only metrics; do not credit the changed element from the pooled lift",
            }
        note = viewers_saw_note([a.get("what_viewers_saw") for a in arm_out])
        if note:
            test["viewers_saw_note"] = note
        out.append(test)
    return out


def get_video_segments(ctx: ToolContext, ad_id: str | None = None, delivery_id: str | None = None) -> list[dict]:
    """Segments with timestamps measured from the start of the original video, plus the played window.

    Each delivery carries ``played_window`` (min start .. max end over its visible segments), the video's
    full duration and the catalogued shots and on-screen text that overlap that window.
    """
    store, req = ctx.store, ctx.req
    out = []
    for sc in store.scopes_for_case(req.case_id):
        for d in store.deliveries_for_scope(sc["scope_id"], req.as_of):
            if (ad_id and d["ad_id"] != ad_id) or (delivery_id and d["delivery_id"] != delivery_id):
                continue
            segs = store.video_segments(d["delivery_id"], req.as_of)
            if not segs:
                continue
            out.append(
                {
                    "ad_id": d["ad_id"],
                    "delivery_id": d["delivery_id"],
                    "scope_id": d["scope_id"],
                    "region": scope_region(store, d["scope_id"]),
                    **{k: v for k, v in playback_info(store.ad(d["ad_id"]), segs, ctx.catalog_path).items() if v not in (None, [], {})},
                    "segments": [
                        {
                            "segment_report_id": s["segment_report_id"],
                            "start": fmt_ms(s["segment_start_ms"]),
                            "end": fmt_ms(s["segment_end_ms"]),
                            "playbacks_at_start": s["playbacks_at_start"],
                            "playbacks_at_end": s["playbacks_at_end"],
                            "drop_off_pct": (
                                round2(100 * (s["playbacks_at_start"] - s["playbacks_at_end"]) / s["playbacks_at_start"])
                                if s["playbacks_at_start"]
                                else None
                            ),
                            "cta_clicks": s["cta_clicks"],
                            "cta_clicks_per_100_start_playbacks": (
                                round2(100 * s["cta_clicks"] / s["playbacks_at_start"]) if s["playbacks_at_start"] else None
                            ),
                        }
                        for s in segs
                    ],
                }
            )
    return out


def get_creative(ctx: ToolContext, ad_id: str, compact: bool = True) -> dict:
    """Ad copy, CTA and the catalogued media description (no LLM call)."""
    ad = ctx.store.ad(ad_id)
    if ad is None:
        return {"ad_id": ad_id, "error": "unknown ad"}
    d = describe_ad(ad, ctx.catalog_path)
    entry = d.pop("creative")
    d["ad_source"] = ad["ad_source"]
    d["creative_inspected"] = entry is not None
    d["creative"] = compact_creative(entry) if compact else entry
    return d


def get_peer_benchmarks(ctx: ToolContext, ad_id: str | None = None) -> list[dict]:
    """Peer (competitor) ads of the campaign with delivery/outcome metrics visible at the cutoff."""
    store, req = ctx.store, ctx.req
    case_countries = {s["country"] for s in store.scopes_for_case(req.case_id)}
    out = []
    for ad in store.ads_for_campaign(req.campaign_id, "peer"):
        if ad_id and ad["ad_id"] != ad_id:
            continue
        by_scope: dict[str, list[dict]] = {}
        for d in store.deliveries.values():
            if d["ad_id"] == ad["ad_id"] and d["delivery_date"] <= req.as_of:
                by_scope.setdefault(d["scope_id"], []).append(d)
        entry = {"ad_id": ad["ad_id"], "brand": ad["brand"], "ad_copy": ad["ad_copy"], "cta": ad["cta"], "runs": []}
        for sid, ds in sorted(by_scope.items()):
            ds.sort(key=lambda d: d["delivery_id"])
            pm = pool_deliveries(store, req, ad["ad_id"], sid, ds)
            events = sorted(
                {
                    r["event"]
                    for r in store.outcome_reports.values()
                    if r["delivery_id"] in pm.delivery_ids and r["reported_on"] <= req.as_of
                }
            )
            scope = store.scope(sid) or {}
            caveats = []
            if req.success_event not in events:
                caveats.append(f"peer reports {events or 'no outcome'}, not {req.success_event}")
            if scope.get("country") not in case_countries:
                caveats.append(f"peer ran in {scope.get('country')}, outside the case markets")
            if pm.secondary_status != "confirmed":
                caveats.append(f"secondary metric is {pm.secondary_status}")
            out_run = pair_dict(store, req, pm)
            out_run.update(
                events_reported=events,
                dates=[d["delivery_date"] for d in ds],
                audience=scope.get("audience"),
                comparable=not caveats,
                caveats=caveats,
            )
            entry["runs"].append(out_run)
        out.append(entry)
    return out


def estimate_test_cost(
    per_arm_cost: float,
    arms: int,
    fees: float | None,
    budget_left: float,
    days_delivery: int | None,
    days_reporting: int | None,
    as_of: str,
    deadline: str | None,
    start_date: str | None = None,
    sample_per_arm: int | None = None,
    available_per_arm: int | None = None,
    daily_per_arm: int | None = None,
) -> dict:
    """Deterministic test-feasibility arithmetic: cost against the budget left after rollout, sample and timing.

    The result date is the start date (day zero; ``as_of`` when none is given) plus the full delivery days
    plus the full review days. Delivery days are ceil(sample_per_arm / daily_per_arm) when both are known.
    """
    cost = round((per_arm_cost or 0.0) * arms + (fees or 0.0), 2)
    avail = round(budget_left, 2)
    out: dict = {
        "estimated_cost_usd": cost,
        "available_for_test_usd": avail,
        "fits_budget": cost <= avail + 1e-9,
        "shortfall_usd": round(max(0.0, cost - avail), 2),
        "room_after_test_usd": round(max(0.0, avail - cost), 2),
        "arms": arms,
        "per_arm_cost_usd": round(per_arm_cost or 0.0, 2),
        "per_arm_available_usd": round(max(0.0, avail) / arms, 2) if arms else None,
        "per_arm_affordable_usd": round(max(0.0, avail - (fees or 0.0)) / arms, 2) if arms else None,
        "per_arm_shortfall_usd": (
            round(max(0.0, (per_arm_cost or 0.0) - max(0.0, avail - (fees or 0.0)) / arms), 2) if arms else None
        ),
        "fits_deadline": None,
        "ready_by": None,
    }
    if sample_per_arm is not None:
        out["sample_per_arm"] = sample_per_arm
        if available_per_arm is not None:
            out["available_per_arm"] = available_per_arm
            out["fits_sample"] = sample_per_arm <= available_per_arm
        if daily_per_arm:
            out["daily_per_arm"] = daily_per_arm
            days_delivery = ceil(sample_per_arm / daily_per_arm)
    if days_delivery is not None:
        out["delivery_days"] = days_delivery
    if days_reporting is not None:
        out["review_days"] = days_reporting
    if days_delivery is not None or days_reporting is not None:
        start = date.fromisoformat(start_date or as_of)
        ready = start + timedelta(days=(days_delivery or 0) + (days_reporting or 0))
        out["start_date"] = start.isoformat()
        out["ready_by"] = out["result_date"] = ready.isoformat()
        if deadline:
            out["fits_deadline"] = ready <= date.fromisoformat(deadline)
    return out


@dataclass
class Tool:
    fn: Callable
    description: str
    needs_ctx: bool = True


TOOLS: dict[str, Tool] = {
    "get_request": Tool(get_request, "The request row: question, cutoff, deadline, budget, objective, secondary limit."),
    "get_brief": Tool(get_brief, "The campaign brief text (goal, audience, qualifying outcome, metrics)."),
    "list_case_scopes": Tool(list_case_scopes, "Case scopes with eligibility, spend cap, market, audience, language, platform."),
    "get_scope_performance": Tool(
        get_scope_performance,
        "Pooled per (ad, scope) spend, qualifying outcomes, cost, secondary rate with counts, statuses and limit check.",
    ),
    "get_ad_limits": Tool(get_ad_limits, "Visible ad spend limits per scope and ad, with limit history and future_effective flag."),
    "get_ab_tests": Tool(get_ab_tests, "Completed comparisons visible at the cutoff: both arms, pooled metrics, randomized-only metrics and excluded refill deliveries, changed and fixed elements."),
    "get_video_segments": Tool(get_video_segments, "Video segment engagement (drop-off %, CTA clicks) with mm:ss timestamps."),
    "get_creative": Tool(get_creative, "Ad copy, CTA and catalogued image/video description for an ad."),
    "get_peer_benchmarks": Tool(get_peer_benchmarks, "Peer ads with delivery and outcome metrics, flagged where not comparable."),
    "estimate_test_cost": Tool(estimate_test_cost, "Test cost, budget fit and deadline fit arithmetic.", needs_ctx=False),
}


def tool_descriptions() -> dict[str, str]:
    return {k: t.description for k, t in TOOLS.items()}
