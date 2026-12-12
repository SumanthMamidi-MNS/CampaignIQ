"""Sanitize the LLM compose output and merge it into the deterministic row.

Nothing numeric or structural comes from the LLM: allocations, metrics and test costs stay
deterministic. LLM text is accepted only when its ids resolve (and are visible at the cutoff) and
every number it states also appears in the evidence pack.
"""

from __future__ import annotations

import copy
import re

from .data import DataStore, Request
from .overrides import check_source
from .tools import case_ad_ids, fmt_ms

_NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
MAX_TEXT = 700


def numbers(text: str) -> set[float]:
    out = set()
    for m in _NUM_RE.finditer(text):
        try:
            out.add(float(m.group(0).rstrip(",.").replace(",", "")))
        except ValueError:
            continue
    return out


def ungrounded(text: str, allowed: set[float]) -> list[str]:
    bad = []
    for m in _NUM_RE.finditer(text):
        tok = m.group(0).rstrip(",.")
        try:
            v = float(tok.replace(",", ""))
        except ValueError:
            continue
        if v in allowed:
            continue
        around = text[max(0, m.start() - 1) : m.end() + 1]
        if v == int(v) and v <= 3 and "$" not in around and "%" not in around:
            continue  # "two arms", "1 of 3": harmless small counts
        bad.append(tok)
    return bad


def _text(x) -> str | None:
    return x.strip() if isinstance(x, str) and x.strip() and len(x) <= MAX_TEXT else None


def _str_list(x) -> list[str] | None:
    if isinstance(x, list) and x and all(isinstance(i, str) and i.strip() for i in x):
        return [i.strip() for i in x][:12]
    return None


def default_detail(store: DataStore, req: Request, source_id: str) -> str | None:
    kind = (store.resolve_source(source_id) or ("", None))[0]
    if kind == "video-segment":
        s = store.video_segments_by_id[source_id]
        ad = store.deliveries[s["delivery_id"]]["ad_id"]
        return (
            f"{ad} segment {fmt_ms(s['segment_start_ms'])}–{fmt_ms(s['segment_end_ms'])}: "
            f"{s['playbacks_at_start']} playbacks at start, {s['playbacks_at_end']} at end, {s['cta_clicks']} CTA clicks."
        )
    if kind == "ad":
        a = store.ad(source_id)
        return f"{a['brand']} creative: {a['ad_copy'][:140]}"
    if kind == "ab-test":
        return "Completed comparison cited in the plan."
    return None


def merge_compose(
    store: DataStore,
    req: Request,
    base_row: dict,
    raw,
    allowed_numbers: set[float],
    test_cost: dict | None,
) -> tuple[dict, list[str], list[dict]]:
    """Return (merged row, issues worth a repair re-prompt, dropped items for the trace)."""
    row = copy.deepcopy(base_row)
    issues: list[str] = []
    dropped: list[dict] = []
    if not isinstance(raw, dict):
        return row, ["compose output is not a JSON object"], dropped
    case_ads = set(case_ad_ids(store, req)) | {a["ad_id"] for a in store.ads_for_campaign(req.campaign_id)}

    def drop(where: str, item, why: str, issue: bool = True) -> None:
        dropped.append({"field": where, "item": item, "reason": why})
        if issue:
            issues.append(f"{where}: {why}")

    def clean_text(where: str, value, item=None) -> str | None:
        t = _text(value)
        if t is None:
            return None
        bad = ungrounded(t, allowed_numbers)
        if bad:
            drop(where, item if item is not None else t[:80], f"numbers not in the evidence pack: {bad[:4]}")
            return None
        return t

    cited: dict[str, None] = {}

    # ---- creative recommendations
    recs = []
    for r in raw.get("creative_recommendations") or []:
        if not isinstance(r, dict):
            continue
        ad = r.get("ad_variant_id")
        element = _text(r.get("element"))
        change = clean_text("creative_recommendations.proposed_change", r.get("proposed_change"), r)
        if not element or not change:
            drop("creative_recommendations", r, "missing element or acceptable proposed_change", issue=bool(element))
            continue
        if ad is not None and ad not in case_ads:
            drop("creative_recommendations", r, f"unknown ad_variant_id {ad}")
            continue
        sid = r.get("source_id")
        if sid:
            problem = check_source(store, req, sid)
            if problem:
                drop("creative_recommendations", r, problem)
                continue
        out = {"ad_variant_id": ad, "element": element}
        ref = r.get("reference")
        if ref is not None:
            ref_t = clean_text("creative_recommendations.reference", str(ref), r)
            if ref_t:
                out["reference"] = ref_t
        out["proposed_change"] = change
        reason = clean_text("creative_recommendations.reason", r.get("reason"), r) if r.get("reason") else None
        if reason:
            out["reason"] = reason
        if sid:
            out["source_id"] = sid
            cited[sid] = None
        recs.append(out)
    row["creative_recommendations"] = recs[:6]

    # ---- comparisons: analyzed (merge onto deterministic entries) then proposed
    det = {c["comparison_id"]: c for c in row["comparisons"] if c.get("status") == "analyzed"}
    proposed = []
    for c in raw.get("comparisons") or []:
        if not isinstance(c, dict):
            continue
        if c.get("status") == "analyzed":
            base = det.get(c.get("comparison_id"))
            if base is None:
                drop("comparisons", c, f"unknown comparison_id {c.get('comparison_id')}")
                continue
            finding = clean_text("comparisons.finding", c.get("finding"), c.get("comparison_id"))
            if finding:
                base["finding"] = finding
            for key in ("varied", "held_fixed"):
                items = _str_list(c.get(key))
                if items and not any(ungrounded(i, allowed_numbers) for i in items):
                    base[key] = items
        elif c.get("status") == "proposed":
            arms, varied, held = _str_list(c.get("arms")), _str_list(c.get("varied")), _str_list(c.get("held_fixed"))
            rule = clean_text("comparisons.decision_rule", c.get("decision_rule"), c)
            if not (arms and len(arms) >= 2 and varied and held and rule):
                drop("comparisons", c, "proposed comparison is incomplete or has ungrounded numbers", issue=False)
                continue
            entry = {
                "status": "proposed",
                "comparison_id": None,
                "arms": arms,
                "varied": varied,
                "held_fixed": held,
            }
            if test_cost:
                entry["estimated_cost_usd"] = test_cost["estimated_cost_usd"]
                entry["available_for_test_usd"] = test_cost["available_for_test_usd"]
                entry["fits_budget"] = test_cost["fits_budget"]
                if test_cost.get("fits_deadline") is not None:
                    entry["fits_deadline"] = test_cost["fits_deadline"]
            entry["decision_rule"] = rule
            proposed.append(entry)
    row["comparisons"] = [c for c in row["comparisons"] if c.get("status") == "analyzed"] + proposed[:2]

    # ---- rationale
    rationale = clean_text("rationale", raw.get("rationale"))
    if rationale:
        row["rationale"] = rationale

    # ---- evidence refs
    refs = row["evidence_refs"]
    by_id = {r["source_id"]: r for r in refs}
    details = raw.get("evidence_ref_details")
    if isinstance(details, dict):
        for sid, detail in details.items():
            problem = check_source(store, req, sid)
            if problem:
                drop("evidence_ref_details", sid, problem)
                continue
            text = clean_text("evidence_ref_details", detail, sid)
            if not text:
                continue
            if sid in by_id:
                by_id[sid]["detail"] = text
            else:
                by_id[sid] = {"source_id": sid, "detail": text}
                refs.append(by_id[sid])
    for sid in cited:
        if sid not in by_id:
            d = default_detail(store, req, sid)
            if d:
                by_id[sid] = {"source_id": sid, "detail": d}
                refs.append(by_id[sid])
    return row, issues, dropped
