"""Validation of LLM-proposed constraint overrides: drop anything unknown, ineligible, uncited or ungrounded."""

from __future__ import annotations

import re

from .data import DataStore, Request
from .optimizer import Overrides
from .tools import case_ad_ids

NUMBER_WORDS = {
    w: i
    for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen twenty".split()
    )
}


def check_source(store: DataStore, req: Request, source_id) -> str | None:
    """None when ``source_id`` exists, is visible at the cutoff and belongs to this case; else the problem."""
    if not isinstance(source_id, str) or not source_id.strip():
        return "missing source_id"
    resolved = store.resolve_source(source_id)
    if resolved is None:
        return f"unknown source_id {source_id}"
    kind, visible_from = resolved
    if kind == "case" and source_id != req.case_id:
        return f"source_id {source_id} is another case"
    if visible_from is not None and visible_from > req.as_of:
        return f"source_id {source_id} is dated {visible_from}, after the cutoff {req.as_of}"
    scope_id = None
    if kind == "scope":
        scope_id = source_id
    elif kind == "delivery":
        scope_id = store.deliveries[source_id]["scope_id"]
    elif kind == "outcome-report":
        scope_id = store.deliveries.get(store.outcome_reports[source_id]["delivery_id"], {}).get("scope_id")
    elif kind == "secondary-report":
        scope_id = store.deliveries.get(store.secondary_reports[source_id]["delivery_id"], {}).get("scope_id")
    elif kind == "ad-limit":
        scope_id = store.ad_limit_rows[source_id]["scope_id"]
    elif kind == "video-segment":
        scope_id = store.deliveries.get(store.video_segments_by_id[source_id]["delivery_id"], {}).get("scope_id")
    elif kind == "ab-test":
        scopes = {s["scope_id"] for s in store.scopes_for_case(req.case_id)}
        if source_id not in store.comparison_ids_for_scopes(scopes):
            return f"source_id {source_id} belongs to another case"
    elif kind == "ad":
        ad = store.ad(source_id)
        if ad["campaign_id"] != req.campaign_id:
            return f"source_id {source_id} belongs to another campaign"
    if scope_id is not None:
        sc = store.scope(scope_id)
        if sc is None or sc["case_id"] not in (None, req.case_id):
            return f"source_id {source_id} belongs to another case"
    return None


def _num_in_question(question: str, value: float) -> bool:
    text = question.lower()
    forms = {f"{value:g}"}
    if float(value).is_integer():
        forms.add(str(int(value)))
        word = next((w for w, i in NUMBER_WORDS.items() if i == int(value)), None)
        if word:
            forms.add(word)
    forms.add(f"{value:.2f}")
    return any(re.search(rf"(?<![\d.]){re.escape(f)}(?![\d]|\.\d)", text) for f in forms)


def _region_grounded(store: DataStore, req: Request, scope_id: str) -> bool:
    sc = store.scope(scope_id) or {}
    region = (sc.get("region") or "").lower()
    if not region:
        return True
    q = req.question.lower()
    return any(tok in q for tok in re.split(r"[^a-z0-9]+", region) if len(tok) >= 3) or region in q


def validate_overrides(store: DataStore, req: Request, raw) -> tuple[Overrides, dict, list[dict]]:
    """Return (Overrides to apply, JSON-able applied dict, dropped items with the reason)."""
    ov = Overrides()
    applied: dict = {}
    dropped: list[dict] = []
    raw = raw if isinstance(raw, dict) else {}
    case_scopes = {s["scope_id"]: s for s in store.scopes_for_case(req.case_id)}
    eligible = {sid for sid, s in case_scopes.items() if s["eligible"] == 1}
    ads = set(case_ad_ids(store, req))

    def drop(field: str, item, why: str) -> None:
        dropped.append({"field": field, "item": item, "reason": why})

    def sourced(field: str, item: dict, key: str = "source_id") -> bool:
        problem = check_source(store, req, item.get(key))
        if problem:
            drop(field, item, problem)
            return False
        return True

    def listed(field: str) -> list:
        v = raw.get(field)
        if v in (None, [], {}):
            return []
        if not isinstance(v, list):
            drop(field, v, "expected a list")
            return []
        out = []
        for it in v:
            if isinstance(it, dict):
                out.append(it)
            else:
                drop(field, it, "expected an object")
        return out

    for it in listed("excluded_scopes"):
        sid = it.get("id")
        if sid not in case_scopes:
            drop("excluded_scopes", it, "unknown scope for this case")
        elif sid not in eligible:
            drop("excluded_scopes", it, "scope is already ineligible (no effect)")
        elif sourced("excluded_scopes", it):
            if it["source_id"] == req.case_id and not _region_grounded(store, req, sid):
                drop("excluded_scopes", it, "region is not mentioned in the question text")
                continue
            ov.excluded_scopes.add(sid)
            applied.setdefault("excluded_scopes", []).append(it)

    for it in listed("excluded_ads"):
        ad = it.get("id")
        if ad not in ads:
            drop("excluded_ads", it, "unknown ad for this case")
        elif sourced("excluded_ads", it):
            ov.excluded_ads.add(ad)
            applied.setdefault("excluded_ads", []).append(it)

    for it in listed("excluded_pairs"):
        ad, sid = it.get("ad_id"), it.get("scope_id")
        if ad not in ads or sid not in case_scopes:
            drop("excluded_pairs", it, "unknown ad or scope for this case")
        elif sid not in eligible:
            drop("excluded_pairs", it, "scope is already ineligible (no effect)")
        elif sourced("excluded_pairs", it):
            ov.excluded_pairs.add((ad, sid))
            applied.setdefault("excluded_pairs", []).append(it)

    allowed = raw.get("allowed_ads")
    if allowed:
        if not isinstance(allowed, list):
            drop("allowed_ads", allowed, "expected a list")
        else:
            known = [a for a in allowed if a in ads]
            for a in allowed:
                if a not in ads:
                    drop("allowed_ads", a, "unknown ad for this case")
            holder = {"source_id": raw.get("allowed_ads_source_id")}
            if not known:
                drop("allowed_ads", allowed, "no known ads remain")
            elif not str(raw.get("allowed_ads_reason") or "").strip():
                drop("allowed_ads", allowed, "missing reason")
            elif sourced("allowed_ads", holder):
                ov.allowed_ads = set(known)
                applied["allowed_ads"] = {
                    "ads": known,
                    "reason": raw["allowed_ads_reason"],
                    "source_id": holder["source_id"],
                }

    vpu = raw.get("value_per_unit")
    if vpu:
        holder = {"source_id": raw.get("value_per_unit_source_id")}
        if not isinstance(vpu, dict):
            drop("value_per_unit", vpu, "expected an object")
        elif req.objective != "net_value":
            drop("value_per_unit", vpu, "objective is not net_value, so unit value has no effect")
        elif sourced("value_per_unit", holder):
            good = {}
            for ad, v in vpu.items():
                if ad not in ads:
                    drop("value_per_unit", {ad: v}, "unknown ad for this case")
                elif isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
                    drop("value_per_unit", {ad: v}, "value must be a positive number")
                elif holder["source_id"] == req.case_id and not _num_in_question(req.question, float(v)):
                    drop("value_per_unit", {ad: v}, "value does not appear in the question text")
                else:
                    good[ad] = float(v)
            if good:
                ov.value_per_unit = good
                applied["value_per_unit"] = {"values": good, "source_id": holder["source_id"]}

    mco = raw.get("min_confirmed_outcomes")
    if mco is not None:
        holder = {"source_id": raw.get("min_confirmed_outcomes_source_id")}
        if isinstance(mco, bool) or not isinstance(mco, int) or mco < 1:
            drop("min_confirmed_outcomes", mco, "expected a positive integer")
        elif sourced("min_confirmed_outcomes", holder):
            if holder["source_id"] == req.case_id and not _num_in_question(req.question, float(mco)):
                drop("min_confirmed_outcomes", mco, "number does not appear in the question text")
            else:
                ov.min_confirmed_outcomes = mco
                applied["min_confirmed_outcomes"] = {"value": mco, "source_id": holder["source_id"]}

    for it in listed("extra_caps"):
        ad, sid, usd = it.get("ad_id"), it.get("scope_id"), it.get("usd")
        if ad not in ads or sid not in case_scopes:
            drop("extra_caps", it, "unknown ad or scope for this case")
        elif sid not in eligible:
            drop("extra_caps", it, "scope is ineligible")
        elif isinstance(usd, bool) or not isinstance(usd, (int, float)) or usd < 0:
            drop("extra_caps", it, "usd must be a non-negative number")
        elif not str(it.get("reason") or "").strip():
            drop("extra_caps", it, "missing reason")
        elif sourced("extra_caps", it):
            if it["source_id"] == req.case_id and not _num_in_question(req.question, float(usd)):
                drop("extra_caps", it, "amount does not appear in the question text")
                continue
            ov.extra_caps[(ad, sid)] = float(usd)
            applied.setdefault("extra_caps", []).append(it)

    if raw.get("apply_future_limits"):
        drop(
            "apply_future_limits",
            True,
            "future-effective limits are never applied (they take effect after the decision deadline)",
        )
    return ov, applied, dropped
