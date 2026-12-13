"""Sanitize the LLM compose output and merge it into the deterministic row.

Nothing numeric or structural comes from the LLM: allocations, metrics and test costs stay
deterministic. LLM text is accepted only when its ids resolve (and are visible at the cutoff) and
every number it states also appears in the evidence pack.
"""

from __future__ import annotations

import copy
import re

from .ab_validity import MENTION_RE, classify_comparison, exclusion_sentence
from .data import DataStore, Request
from .overrides import check_source
from .pipeline_offline import is_instruction
from .playback import ads_in, timestamp_problems
from .required_outputs import default_decision_rule, proposed_entry
from .tools import case_ad_ids, fmt_ms

_NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
MAX_TEXT = 700


def _norm(v: float) -> float:
    """165, 165.0 and 165.00 (and "10%" / "10.0%") are the same value."""
    return round(v, 4)


def numbers(text: str) -> set[float]:
    out = set()
    for m in _NUM_RE.finditer(text):
        try:
            out.add(_norm(float(m.group(0).rstrip(",.").replace(",", ""))))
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
        if _norm(v) in allowed:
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


def comparison_ads(store: DataStore, comparison_id) -> list[str]:
    """Ad ids delivered in the arms of a recorded comparison."""
    rows = store.ab_comparison(comparison_id) if isinstance(comparison_id, str) else []
    return list(dict.fromkeys(store.deliveries[r["delivery_id"]]["ad_id"] for r in rows if r["delivery_id"] in store.deliveries))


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
    required: dict | None = None,
    playback: dict | None = None,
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

    def clean_text(where: str, value, item=None, issue: bool = True) -> str | None:
        """Keep grounded text; drop only the offending sentences (the whole field only if none survive)."""
        t = _text(value)
        if t is None:
            return None
        bad = ungrounded(t, allowed_numbers)
        if not bad:
            return t
        label = item if item is not None else t[:80]
        kept = [x for x in re.split(r"(?<=[.!?])\s+", t) if not ungrounded(x, allowed_numbers)]
        if kept:
            drop(where, label, f"sentence with numbers not in the evidence pack removed: {bad[:4]}", issue=False)
            return " ".join(kept)
        drop(where, label, f"numbers not in the evidence pack: {bad[:4]}", issue=issue)
        return None

    playback = playback or {}

    def ts_problems(text: str, ad_ids: list[str]) -> list[str]:
        """Timestamps in ``text`` outside the window the named ads played (or beyond their duration)."""
        ids = [a for a in ad_ids if a in playback]
        return timestamp_problems(text, [(a, playback[a]) for a in ids]) if ids else []

    def ts_sentences(where: str, text: str | None, fallback_ads: list[str], label) -> str | None:
        """Drop sentences whose timestamps fall outside what viewers saw; flag one issue for the repair re-prompt."""
        if not text:
            return text
        kept = []
        for sent in re.split(r"(?<=[.!?])\s+", text):
            problems = ts_problems(sent, ads_in(sent) or fallback_ads)
            if problems:
                drop(where, label, problems[0])
            else:
                kept.append(sent)
        return " ".join(kept) or None

    def no_instructions(items: list[str]) -> list[str]:
        return [i for i in items if not is_instruction(i)]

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
        if ad is not None:
            cited_text = " ".join(str(x) for x in (r.get("reference"), change, r.get("reason")) if x)
            problems = ts_problems(cited_text, [ad])
            if problems:
                drop("creative_recommendations", r, f"{ad}: {problems[0]}; cite original-video timestamps inside the played window")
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
            arm_ads = comparison_ads(store, c.get("comparison_id"))
            finding = ts_sentences("comparisons.finding", finding, arm_ads, c.get("comparison_id"))
            if finding:
                cls = classify_comparison(store, c.get("comparison_id"))
                if cls["excluded"] and not (
                    any(e["delivery_id"] in finding for e in cls["excluded"]) or MENTION_RE.search(finding)
                ):
                    finding = f"{finding} {exclusion_sentence(cls)}"  # the finding must name the excluded refill
                base["finding"] = finding
            for key in ("varied", "held_fixed"):
                items = no_instructions([i for i in (_str_list(c.get(key)) or []) if not ungrounded(i, allowed_numbers)])
                items = [i for i in items if not ts_problems(i, ads_in(i) or arm_ads)]
                if items:
                    base[key] = items
        elif c.get("status") == "proposed":
            def in_window(items: list[str]) -> list[str]:
                out = []
                for i in items:
                    problems = ts_problems(i, ads_in(i))
                    if problems:
                        drop("comparisons.proposed", i, problems[0])
                    else:
                        out.append(i)
                return out

            arms = in_window([i for i in (_str_list(c.get("arms")) or []) if not ungrounded(i, allowed_numbers)])
            varied = in_window(no_instructions([i for i in (_str_list(c.get("varied")) or []) if not ungrounded(i, allowed_numbers)]))
            held = in_window([i for i in (_str_list(c.get("held_fixed")) or []) if not ungrounded(i, allowed_numbers)])
            if not (len(arms) >= 2 and varied and held):
                drop("comparisons", c, "proposed comparison is missing arms, varied or held_fixed", issue=False)
                continue
            rule = clean_text("comparisons.decision_rule", c.get("decision_rule"), c, issue=False)
            if not rule:
                rule = default_decision_rule(req)
                drop("comparisons.decision_rule", c.get("comparison_id"), "replaced by the code-built decision rule", issue=False)
            proposed.append(proposed_entry(arms, varied, held, rule, test_cost))
    keep = 1 if (required or {}).get("proposed_test") else 2
    row["comparisons"] = [c for c in row["comparisons"] if c.get("status") == "analyzed"] + proposed[:keep]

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


def _rec_key(r: dict) -> tuple:
    return (r.get("ad_variant_id"), (r.get("element") or "").lower(), r.get("reference"))


def _proposed_key(c: dict) -> tuple:
    return tuple(c.get("arms") or [])


def keep_valid(first: dict, second: dict, base: dict) -> tuple[dict, list[str]]:
    """Merge a repair output (second) over the first compose output without losing valid first-output items.

    Both rows come from merge_compose, so every item in them already passed sanitizing. Anything the
    first row had that the repair dropped is restored; text the repair left at the deterministic
    default is replaced by the first row's LLM text.
    """
    out = copy.deepcopy(second)
    kept: list[str] = []
    have = {_rec_key(r) for r in out["creative_recommendations"]}
    for r in first["creative_recommendations"]:
        if _rec_key(r) not in have and len(out["creative_recommendations"]) < 6:
            out["creative_recommendations"].append(copy.deepcopy(r))
            kept.append(f"creative_recommendation {r.get('element')}")
    base_by_id = {c["comparison_id"]: c for c in base["comparisons"] if c.get("status") == "analyzed"}
    first_by_id = {c["comparison_id"]: c for c in first["comparisons"] if c.get("status") == "analyzed"}
    for i, c in enumerate(out["comparisons"]):
        cid = c.get("comparison_id")
        if c.get("status") == "analyzed" and cid in first_by_id and c == base_by_id.get(cid) and first_by_id[cid] != c:
            out["comparisons"][i] = copy.deepcopy(first_by_id[cid])
            kept.append(f"analyzed comparison {cid}")
    have_p = {_proposed_key(c) for c in out["comparisons"] if c.get("status") == "proposed"}
    for c in first["comparisons"]:
        if c.get("status") == "proposed" and _proposed_key(c) not in have_p and not have_p:
            out["comparisons"].append(copy.deepcopy(c))
            kept.append("proposed comparison")
    if out["rationale"] == base["rationale"] and first["rationale"] != base["rationale"]:
        out["rationale"] = first["rationale"]
        kept.append("rationale")
    base_refs = {r["source_id"]: r for r in base["evidence_refs"]}
    first_refs = {r["source_id"]: r for r in first["evidence_refs"]}
    seen = set()
    for r in out["evidence_refs"]:
        seen.add(r["source_id"])
        b, f = base_refs.get(r["source_id"]), first_refs.get(r["source_id"])
        if f and b and r == b and f != b:
            r["detail"] = f["detail"]
    for sid, r in first_refs.items():
        if sid not in seen:
            out["evidence_refs"].append(copy.deepcopy(r))
    return out, kept
