"""Required outputs: which items a request needs, and deterministic builders used when the LLM omits them.

All builders use only code-computed figures and ids that resolve in the dataset; no free text is
invented beyond templated sentences over the request and the evidence pack.
"""

from __future__ import annotations

import re

from .data import Request
from .pipeline_offline import varied_items
from .signals import detect_required_outputs, parse_zero_count_condition

_ELEMENT_WORDS = [
    ("opening", re.compile(r"\bopening\b|\bfirst[- ]shot\b|\btimestamp\b|\bfirst (?:few )?seconds\b", re.I)),
    ("cta", re.compile(r"\bcta\b|\bcall to action\b|\bbutton\b", re.I)),
    ("image", re.compile(r"\bstill\b|\bimage\b|\bframing\b|\brender\b|\bcup\b|\bartwork\b|\bphoto\b", re.I)),
    ("copy", re.compile(r"\bsentence\b|\bcopy\b|\bheadline\b|\bwording\b|\bmessag\w+|\bline\b|\bcaption\b", re.I)),
]
_ELEMENT_LABEL = {
    "opening": ("opening shot", "opening scene"),
    "copy": ("copy", "primary copy"),
    "cta": ("call to action", "call to action"),
    "image": ("image", "image framing"),
}


def required_outputs(question: str, needs: dict | None) -> dict[str, bool]:
    """Required = interpret `needs` OR explicit request signals."""
    needs = needs if isinstance(needs, dict) else {}
    sig = detect_required_outputs(question)
    brief = bool(needs.get("new_creative_brief")) or sig["new_creative_brief"]
    return {
        "proposed_test": bool(needs.get("propose_test")) or sig["proposed_test"],
        "creative_recommendation": sig["creative_recommendation"] or brief,
        "new_creative_brief": brief,
    }


def _idnum(value: str) -> int:
    m = re.search(r"(\d+)$", value or "")
    return int(m.group(1)) if m else 0


def zero_count_condition(store, req: Request) -> dict | None:
    """Evaluate "follow-up test for ad_X only if the current cohort has a settled count of zero".

    The cohort is the ad's deliveries in this case's scopes (eligible scopes first); the deciding report is
    the latest outcome report for the request's success event visible at as_of. Met only when that report
    is a settled count of 0. Returns None when the question has no such condition.
    """
    ad_id = parse_zero_count_condition(req.question)
    if not ad_id:
        return None
    scopes = store.scopes_for_case(req.case_id)
    found: list[tuple] = []
    for group in ([s for s in scopes if s["eligible"] == 1], scopes):
        for s in group:
            for d in store.deliveries_for_pair(s["scope_id"], ad_id, req.as_of):
                rv = store.outcome(d["delivery_id"], req.success_event, req.as_of)
                if rv.report_id:
                    found.append((rv, d["delivery_id"], s["scope_id"]))
        if found:
            break
    out = {"applies": True, "ad_id": ad_id, "met": False, "status": "missing", "count": None, "report_id": None,
           "delivery_id": None, "scope_id": None, "reported_on": None, "settles_on": None}
    event = req.success_event.replace("_", " ")
    if not found:
        out["note"] = f"Condition not met: no outcome report for {ad_id} is visible by {req.as_of}, so a settled count of zero cannot be confirmed; do not propose a test."
        return out
    rv, delivery_id, scope_id = max(found, key=lambda t: (t[0].reported_on, _idnum(t[0].report_id)))
    out.update(report_id=rv.report_id, delivery_id=delivery_id, scope_id=scope_id, reported_on=rv.reported_on, settles_on=rv.settles_on, count=rv.count)
    if rv.status == "pending":
        out["status"] = "pending"
        out["note"] = (
            f"Condition not met: the latest visible report {rv.report_id} for {event} on {ad_id} is pending"
            f" (settles {rv.settles_on}), so a settled count of zero cannot be confirmed by {req.as_of}; do not propose a test."
        )
    elif rv.count == 0:
        out.update(status="settled", met=True)
        out["note"] = (
            f"Condition met: the latest visible report {rv.report_id} for {event} on {ad_id} (delivery {delivery_id}, {scope_id})"
            f" is a settled count of 0 as of {req.as_of}; include one follow-up creative test for {ad_id} that varies a single creative element."
        )
    else:
        out["status"] = "settled"
        out["note"] = (
            f"Condition not met: the latest visible report {rv.report_id} for {event} on {ad_id} is a settled count of {rv.count}, not zero;"
            " do not propose a test."
        )
    return out


def drop_proposed_tests(row: dict) -> int:
    """Remove proposed comparisons from a row; returns how many were removed."""
    kept = [c for c in row["comparisons"] if c.get("status") != "proposed"]
    n = len(row["comparisons"]) - len(kept)
    row["comparisons"] = kept
    return n


def missing_outputs(row: dict, required: dict) -> list[str]:
    out = []
    if required.get("proposed_test") and not any(c.get("status") == "proposed" for c in row["comparisons"]):
        out.append("proposed_test")
    if required.get("creative_recommendation") and not row["creative_recommendations"]:
        out.append("creative_recommendation")
    return out


# ---- decision rule and proposed-comparison entries -----------------------------------------
def _readable(name: str) -> str:
    return (name or "").replace("_", " ").strip()


def default_decision_rule(req: Request) -> str:
    event = _readable(req.success_event)
    primary = {
        "cost_per_outcome": f"cost per {event}",
        "net_value": f"net value per dollar for {event}",
        "max_confirmed_outcomes": f"confirmed {event} count",
    }.get(req.objective, f"{_readable(req.objective)} for {event}")
    stays = "stays at or below" if req.secondary_operator == "<=" else "stays at or above"
    return (
        f"Switch to the variant if {primary} improves and {_readable(req.secondary_metric)} "
        f"{stays} {req.secondary_limit_pct:g}% after both arms settle; otherwise keep the current ad."
    )


def proposed_entry(arms: list[str], varied: list[str], held: list[str], rule: str, test_cost: dict | None) -> dict:
    entry = {"status": "proposed", "comparison_id": None, "arms": arms, "varied": varied, "held_fixed": held}
    if test_cost:
        entry["estimated_cost_usd"] = test_cost["estimated_cost_usd"]
        entry["available_for_test_usd"] = test_cost["available_for_test_usd"]
        entry["fits_budget"] = test_cost["fits_budget"]
        if test_cost.get("fits_deadline") is not None:
            entry["fits_deadline"] = test_cost["fits_deadline"]
        for key in ("sample_per_arm", "fits_sample", "delivery_days", "review_days", "result_date"):
            if test_cost.get(key) is not None:
                entry[key] = test_cost[key]
    entry["decision_rule"] = rule
    return entry


# ---- derived figures the writer may quote ---------------------------------------------------
def derived_figures(store, req: Request, allocations: list[dict], unallocated: float, limits: list[dict], test_cost: dict | None) -> dict:
    by_scope: dict[str, float] = {}
    for a in allocations:
        by_scope[a["scope_id"]] = round(by_scope.get(a["scope_id"], 0.0) + a["amount"], 2)
    caps = {s["scope_id"]: s["max_spend_usd"] for s in store.scopes_for_case(req.case_id, eligible_only=True) if s["max_spend_usd"] is not None}
    funded_pairs = {(a["ad_id"], a["scope_id"]) for a in allocations}
    ad_caps = {
        f"{lim['ad_id']}/{lim['scope_id']}": lim["cap_in_force_usd"]
        for lim in limits
        if (lim["ad_id"], lim["scope_id"]) in funded_pairs and lim.get("cap_in_force_usd") is not None
    }
    out = {
        "budget_usd": req.budget_usd,
        "total_allocated_usd": round(sum(a["amount"] for a in allocations), 2),
        "unallocated_usd": unallocated,
        "allocated_by_scope_usd": by_scope,
        "scope_caps_usd": caps,
        "ad_caps_usd": ad_caps,
        "funded_usd": {f"{a['ad_id']}/{a['scope_id']}": a["amount"] for a in allocations},
    }
    if test_cost:
        out["test"] = {k: v for k, v in test_cost.items() if v is not None and not isinstance(v, bool)}
    return out


# ---- deterministic fallbacks -------------------------------------------------------------
def pick_element(question: str) -> str | None:
    for name, pat in _ELEMENT_WORDS:
        if pat.search(question or ""):
            return name
    return None


def _segments_for(segments: list[dict], ad_id: str) -> list[dict]:
    return [s for d in segments if d["ad_id"] == ad_id for s in d["segments"] if s.get("playbacks_at_start")]


def target_ad(funded_ads: list[str], segments: list[dict], element: str | None) -> tuple[str | None, bool]:
    """(ad id, has_video_segments). Prefer a funded video ad when the element is the opening."""
    with_video = [a for a in funded_ads if _segments_for(segments, a)]
    if element in (None, "opening") and with_video:
        return with_video[0], True
    if funded_ads:
        return funded_ads[0], bool(_segments_for(segments, funded_ads[0]))
    ads = [d["ad_id"] for d in segments]
    return (ads[0], True) if ads else (None, False)


def best_engagement_segment(segments: list[dict], ad_id: str) -> dict | None:
    segs = [s for s in _segments_for(segments, ad_id) if s.get("cta_clicks_per_100_start_playbacks") is not None]
    return max(segs, key=lambda s: (s["cta_clicks_per_100_start_playbacks"], s["cta_clicks"]), default=None)


def steepest_drop_segment(segments: list[dict], ad_id: str) -> dict | None:
    segs = [s for s in _segments_for(segments, ad_id) if s.get("drop_off_pct") is not None]
    return max(segs, key=lambda s: s["drop_off_pct"], default=None)


def _copy_line(ad: dict | None) -> str:
    text = (ad or {}).get("ad_copy") or ""
    first = re.split(r"(?<=[.!?])\s+", text.strip())[0] if text.strip() else ""
    return first[:200]


def fallback_test(
    req: Request,
    question: str,
    funded_ads: list[str],
    segments: list[dict],
    ads: dict[str, dict],
    test_cost: dict | None,
) -> tuple[dict | None, str | None]:
    """One proposed comparison: current funded ad vs a single-element variant. Returns (entry, target ad id)."""
    element = pick_element(question)
    ad_id, has_video = target_ad(funded_ads, segments, element)
    if ad_id is None:
        return None, None
    if element is None:
        element = "opening" if has_video else "copy"
    if element == "opening" and not has_video:
        element = "copy"
    label, varied = _ELEMENT_LABEL[element]
    arms = [f"Current {ad_id} {label}", f"{ad_id} with a revised {label}"]
    if element == "opening":
        best, drop = best_engagement_segment(segments, ad_id), steepest_drop_segment(segments, ad_id)
        if best:
            arms[1] = f"{ad_id} opening re-cut to start at the {best['start']}–{best['end']} segment"
        if drop:
            varied = f"opening scene (steepest drop-off at {drop['start']}–{drop['end']})"
    base_held = ["audience", "placement", "offer", "call to action", "spend per arm"]
    held = [h for h in base_held if h not in varied and h != label]
    if element == "opening":
        held.insert(0, "copy")
    elif element in ("copy", "cta", "image"):
        held.insert(0, "video" if has_video else "creative media")
    return proposed_entry(arms, [varied], held, default_decision_rule(req), test_cost), ad_id


ROSTER_HELD = "random assignment from the original assignment roster (no audience expansion)"


def fallback_assignment_test(req: Request, ab_test: dict, test_cost: dict | None) -> dict | None:
    """Clean rerun of a comparison whose treatment arm was contaminated by a non-randomized refill.

    Varies the same element the original test changed, with randomized roster assignment and no audience expansion.
    """
    arms = sorted(ab_test["arms"], key=lambda a: a["arm_id"])
    if len(arms) < 2:
        return None
    ctrl, treat = arms[0], arms[1]
    varied = varied_items(treat.get("changed_element") or "")[0]
    held = [ROSTER_HELD, "audience", "placement", "offer", "spend per arm"]
    entry = proposed_entry(
        [f"Control {ctrl['ad_id']} (current)", f"Treatment {treat['ad_id']} with the tested change"],
        [varied],
        held,
        default_decision_rule(req),
        test_cost,
    )
    return entry


def ensure_roster_assignment(entry: dict) -> None:
    """A rerun proposed because of an assignment problem always states the random roster assignment."""
    held = [h for h in (entry.get("held_fixed") or []) if not re.search(r"roster|audience expansion", h, re.I)]
    entry["held_fixed"] = [ROSTER_HELD, *held]


def fallback_creative(
    ad_id: str | None,
    question: str,
    segments: list[dict],
    ads: dict[str, dict],
    brief: bool,
    test_present: bool,
) -> dict | None:
    """Best-engagement segment for a funded video ad, or the ad's copy line for image/text ads."""
    if ad_id is None:
        return None
    ad = ads.get(ad_id) or {}
    element = pick_element(question)
    seg = None if element in ("copy", "cta", "image") else best_engagement_segment(segments, ad_id)
    cta = ad.get("cta")
    if seg:
        change = (
            f"Lead the next variant with the {seg['start']}–{seg['end']} segment: it drew {seg['cta_clicks']} CTA clicks "
            f"from {seg['playbacks_at_start']} starting playbacks, the best engagement in this ad."
        )
        if brief:
            line = _copy_line(ad)
            change += f" Brief: open on that scene, keep the line “{line}”" + (f" and the {cta} call to action." if cta else ".")
        if test_present:
            change += " Run it as the single changed element in the proposed test."
        return {
            "ad_variant_id": ad_id,
            "element": "opening shot",
            "reference": f"{seg['start']}–{seg['end']}",
            "proposed_change": change,
            "reason": f"Highest CTA clicks per 100 starting playbacks ({seg['cta_clicks_per_100_start_playbacks']:g}) of the segments reported by the cutoff.",
            "source_id": seg["segment_report_id"],
        }
    line = _copy_line(ad)
    if not line:
        return None
    change = "Keep this line visible and make it the one element the next variant changes." if test_present else "Keep this line visible in the next variant."
    if brief:
        change = f"Brief: keep the line “{line}”" + (f" with the {cta} call to action" if cta else "") + " and change only the opening visual."
    return {
        "ad_variant_id": ad_id,
        "element": "copy line",
        "reference": line,
        "proposed_change": change,
        "reason": "This is the funded ad's own copy line, so the test isolates one change against a known baseline.",
        "source_id": ad_id,
    }
