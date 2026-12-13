"""Deterministic (no LLM) plan builder: allocations, metrics, analyzed comparisons, refs, rationale."""

from __future__ import annotations

import re

from .ab_validity import classify_comparison, exclusion_sentence
from .data import DataStore, Request
from .metrics import PairMetrics, all_pair_metrics, pool_deliveries
from .optimizer import AllocationResult, Overrides, allocate


def fmt(x: float | int | None) -> str:
    if x is None:
        return "n/a"
    x = round(float(x), 2)
    return str(int(x)) if x == int(x) else f"{x:.2f}"


def money(x: float | int | None) -> str:
    return "n/a" if x is None else f"${fmt(x)}"


def scope_label(store: DataStore, scope_id: str) -> str:
    s = store.scope(scope_id) or {}
    return s.get("region") or s.get("country") or scope_id


def _words(metric: str) -> str:
    return metric.replace("_", " ")


# ---- A/B comparisons -------------------------------------------------------------------
def _split_list(text: str) -> list[str]:
    parts = re.split(r",\s*(?:and\s+)?|\s+and\s+", text.strip().rstrip("."))
    return [p.strip() for p in parts if p.strip()]


def held_fixed_items(text: str) -> list[str]:
    first = re.split(r"(?<=[a-z\)])\.\s", text.strip(), maxsplit=1)[0]
    m = re.search(r"\bshared\s+(.*)", first)
    if m:
        return _split_list(m.group(1))
    m = re.match(r"(?:Design controls and observed settings:|Same)\s*(.*)", first)
    if m:
        return _split_list(m.group(1))
    return [first.rstrip(".")]


_SKIP_VARIED = re.compile(r"^(This is the|The caption opens with|The button reads|Arm [AB] )", re.I)
# "Use the ad catalog and the delivery playback window to verify the treatment." is an instruction, not a difference
_INSTRUCTION = re.compile(r"^\W*(?:use|check|verify|inspect|compare|consult|refer to|look at|review|see)\b", re.I)
_INSTRUCTION_HINT = re.compile(r"\b(?:catalog|playback|export|verify|treatment|delivery|served|window)\b", re.I)
_GENERIC_CHANGE = re.compile(r"^The planned comparison changed the presentation$", re.I)
FULL_CUT = "presentation (full cut)"


def is_instruction(sentence: str) -> bool:
    """Imperative guidance copied from the dataset text (Use/Check/Verify ... the catalog or window)."""
    s = sentence.strip()
    return bool(_INSTRUCTION.match(s) and _INSTRUCTION_HINT.search(s))


def varied_items(text: str) -> list[str]:
    # mask periods inside curly quotes so quoted copy is not split into sentences
    masked = re.sub(r"“[^”]*”", lambda m: m.group(0).replace(".", "\x00"), text.strip())
    sentences = [s.strip() for s in re.split(r"\.\s+", masked) if s.strip()]
    keep = [s.rstrip(".").replace("\x00", ".") for s in sentences if not _SKIP_VARIED.match(s)] or [text.strip().rstrip(".")]
    keep = [FULL_CUT if _GENERIC_CHANGE.match(s) else s for s in keep if not is_instruction(s)]
    return list(dict.fromkeys(keep)) or [FULL_CUT]


def _arm_summary(req: Request, arm: str, pm: PairMetrics, store: DataStore) -> str:
    where = scope_label(store, pm.scope_id)
    if pm.primary_status != "confirmed":
        head = f"{arm} ({pm.ad_id}, {where}): {req.objective.replace('_', ' ')} is {pm.primary_status}"
    elif req.objective == "cost_per_outcome":
        head = f"{arm} ({pm.ad_id}, {where}) cost {money(pm.cost_per_outcome)} per outcome ({pm.qualifying_outcomes} outcomes on {money(pm.spend_usd)})"
    elif req.objective == "net_value":
        nv = pm.net_value(req.outcome_value_usd, req.incentive_cost_usd)
        head = f"{arm} ({pm.ad_id}, {where}) net value {money(nv)} ({pm.qualifying_outcomes} outcomes on {money(pm.spend_usd)})"
    else:
        head = f"{arm} ({pm.ad_id}, {where}) had {pm.qualifying_outcomes} outcomes on {money(pm.spend_usd)}"
    name = _words(req.secondary_metric)
    if pm.secondary_status == "confirmed":
        verdict = "meets" if pm.meets_limit else "misses"
        sec = f"{name} {fmt(pm.secondary_value)}% ({pm.numerator}/{pm.denominator}), which {verdict} the {req.secondary_operator} {fmt(req.secondary_limit_pct)}% limit"
    else:
        sec = f"{name} is {pm.secondary_status}"
    return f"{head}; {sec}."


def _randomized_verdict(req: Request, clean: dict[str, PairMetrics]) -> str:
    """What the clean (randomized) blocks show, with no new figures; credit stays unproven either way."""
    if len(clean) == 2:
        (ca, a), (cb, b) = sorted(clean.items())
        va = a.primary_value(req.objective, req.outcome_value_usd, req.incentive_cost_usd)
        vb = b.primary_value(req.objective, req.outcome_value_usd, req.incentive_cost_usd)
        if va is not None and vb is not None:
            better = vb < va if req.objective == "cost_per_outcome" else vb > va
            if better:
                return (
                    f"On the randomized blocks alone {cb} is ahead of {ca}, but one clean block per arm is not enough to credit the "
                    "changed element or promote it; rerun with random assignment from the original assignment roster."
                )
            return (
                f"On the randomized blocks alone {cb} is not ahead of {ca}, so no lift shows; do not credit the changed "
                "element or promote it, and rerun with random assignment from the original assignment roster (no audience expansion)."
            )
    return "The randomized blocks do not support crediting the changed element; rerun with random assignment from the original assignment roster."


def analyzed_comparisons(store: DataStore, req: Request) -> tuple[list[dict], list[PairMetrics]]:
    scope_ids = {s["scope_id"] for s in store.scopes_for_case(req.case_id)}
    out: list[dict] = []
    arm_pools: list[PairMetrics] = []
    for comp_id in store.comparison_ids_for_scopes(scope_ids):
        if not store.comparison_visible(comp_id, req.as_of):
            continue
        rows = store.ab_comparison(comp_id)
        cls = classify_comparison(store, comp_id)
        bad = {e["delivery_id"] for e in cls["excluded"]}
        arms: dict[str, list[dict]] = {}
        for r in rows:
            arms.setdefault(r["arm_id"], []).append(r)
        arm_ids = sorted(arms)
        summaries, pending, clean = [], [], {}
        for arm in arm_ids:
            dels = [
                store.deliveries[r["delivery_id"]] for r in arms[arm] if r["delivery_id"] in store.deliveries
            ]
            if not dels:
                continue
            ad = dels[0]["ad_id"]
            sid = dels[0]["scope_id"]
            pm = pool_deliveries(store, req, ad, sid, dels)
            arm_pools.append(pm)
            if bad:  # report the randomized blocks only; the pooled arm would include the refill
                ok = [d for d in dels if d["delivery_id"] not in bad]
                if not ok:
                    continue
                pm = pool_deliveries(store, req, ok[0]["ad_id"], ok[0]["scope_id"], ok)
                clean[arm] = pm
            summaries.append(_arm_summary(req, arm, pm, store))
            if pm.primary_status != "confirmed" or pm.secondary_status != "confirmed":
                pending.append(arm)
        # the treatment arm's text lists the change; the control text lists the shared setup
        change_text = (
            " ".join(r["changed_element"] for a in arm_ids[1:] for r in arms[a][:1])
            or rows[0]["changed_element"]
        )
        held_text = rows[-1]["held_fixed"]
        finding = " ".join(summaries)
        if bad:
            finding = "Randomized blocks only: " + finding + " " + exclusion_sentence(cls) + " " + _randomized_verdict(req, clean)
        if pending:
            finding += f" Pending or unavailable results: {', '.join(pending)}."
        out.append(
            {
                "status": "analyzed",
                "comparison_id": comp_id,
                "arms": arm_ids,
                "varied": varied_items(change_text),
                "held_fixed": held_fixed_items(held_text),
                "finding": finding,
            }
        )
    return out, arm_pools


# ---- evidence references ---------------------------------------------------------------
def build_evidence_refs(
    store: DataStore,
    req: Request,
    pairs: list[PairMetrics],
    result: AllocationResult,
    comparisons: list[dict],
    arm_pools: list[PairMetrics],
) -> list[dict]:
    refs: list[dict] = []
    seen: set[str] = set()

    def add(source_id: str, detail: str) -> None:
        if source_id not in seen:
            seen.add(source_id)
            refs.append({"source_id": source_id, "detail": detail})

    add(
        req.case_id,
        f"Budget {money(req.budget_usd)}, objective {_words(req.objective)}, cutoff {req.as_of}; "
        f"{_words(req.secondary_metric)} must be {req.secondary_operator} {fmt(req.secondary_limit_pct)}%.",
    )
    for s in store.scopes_for_case(req.case_id, eligible_only=True):
        cap = s["max_spend_usd"]
        add(
            s["scope_id"],
            f"Eligible placement in {scope_label(store, s['scope_id'])}. Spend cap {money(cap)}.",
        )
    funded = {(a["ad_id"], a["scope_id"]) for a in result.allocations}
    ordered = sorted(pairs, key=lambda p: ((p.ad_id, p.scope_id) not in funded,))
    for pm in ordered + arm_pools:
        where = scope_label(store, pm.scope_id)
        for rid in pm.outcome_report_ids:
            rep = store.outcome_reports[rid]
            if rep["count"] is None:
                add(
                    rid,
                    f"{where} qualifying outcome for {pm.ad_id} is pending (settles {rep['settles_on']}).",
                )
            else:
                add(rid, f"{where} qualifying outcome report for {pm.ad_id}: {rep['count']} outcomes.")
        for rid in pm.secondary_report_ids:
            rep = store.secondary_reports[rid]
            name = _words(rep["metric"])
            if rep["numerator"] is None:
                add(
                    rid,
                    f"{name.capitalize()} for {pm.ad_id} in {where} is pending. Expected {rep['settles_on']}.",
                )
            else:
                add(
                    rid,
                    f"{name.capitalize()} was {rep['numerator']} of {rep['denominator']} over {rep['window_days']} days "
                    f"({pm.ad_id}, {where}).",
                )
        if (pm.ad_id, pm.scope_id) in funded:
            for did in pm.delivery_ids:
                d = store.deliveries[did]
                add(
                    did,
                    f"{pm.ad_id} ran in {where} on {d['delivery_date']}. {money(d['spend_usd'])} spent, "
                    f"{d['impressions']:,} impressions, {d['clicks']:,} clicks.",
                )
    for (ad, sid), info in result.ad_caps.items():
        for lim in store.visible_ad_limits(sid, ad, req.as_of):
            if lim.limit_id in (info["limit_id"], info.get("skipped_future")):
                note = f"{ad} in {scope_label(store, sid)} is capped at {money(lim.max_spend_usd)}."
                if lim.future_effective:
                    note += f" Effective {lim.effective_on}, after the cutoff, so not applied."
                add(lim.limit_id, note)
    for c in comparisons:
        add(c["comparison_id"], f"Completed comparison of {', '.join(c['arms'])}: {c['varied'][0]}.")
    return refs


# ---- rationale -------------------------------------------------------------------------
def build_rationale(
    store: DataStore, req: Request, pairs: list[PairMetrics], result: AllocationResult, comps: list[dict]
) -> str:
    if result.allocations:
        parts = [
            f"{a['ad_id']} in {scope_label(store, a['scope_id'])} ({money(a['amount'])})"
            for a in result.allocations
        ]
        text = (
            f"For {_words(req.objective)} with {_words(req.secondary_metric)} {req.secondary_operator} {fmt(req.secondary_limit_pct)}%, fund "
            + "; ".join(parts)
            + "."
        )
    else:
        text = (
            f"No ad passes the {_words(req.secondary_metric)} limit ({req.secondary_operator} {fmt(req.secondary_limit_pct)}%) "
            "on confirmed results at the cutoff, so nothing is funded."
        )
    misses = sum(1 for p in pairs if p.meets_limit is False)
    pend = sum(1 for p in pairs if p.primary_status == "confirmed" and p.meets_limit is None)
    notes = []
    if misses:
        notes.append(f"{misses} ad-placement pair(s) miss the limit")
    if pend:
        notes.append(f"{pend} have a pending or unavailable secondary result")
    if notes:
        text += " " + "; ".join(notes) + ", so they are not funded."
    if result.unallocated > 0:
        text += f" {money(result.unallocated)} stays unallocated because no other eligible, limit-passing pair has room under its ad and placement caps."
    if comps:
        text += f" A completed comparison ({', '.join(c['comparison_id'] for c in comps)}) is summarized in the comparisons."
    return text


# ---- public entry ----------------------------------------------------------------------
def build_row(
    store: DataStore, req: Request, overrides: Overrides | None = None
) -> tuple[dict, AllocationResult]:
    pairs = all_pair_metrics(store, req)
    result = allocate(store, req, pairs, overrides)
    vmap = (overrides.value_per_unit if overrides else {}) or {}
    metrics = [p.to_decision_metric(req, vmap.get(p.ad_id)) for p in pairs if p.delivery_ids]
    comparisons, arm_pools = analyzed_comparisons(store, req)
    row = {
        "case_id": req.case_id,
        "allocations": result.to_json(),
        "unallocated": result.unallocated,
        "decision_metrics": metrics,
        "creative_recommendations": [],
        "comparisons": comparisons,
        "evidence_refs": build_evidence_refs(store, req, pairs, result, comparisons, arm_pools),
        "rationale": build_rationale(store, req, pairs, result, comparisons),
    }
    return row, result


def offline_planner(store: DataStore, req: Request) -> dict:
    return build_row(store, req)[0]
