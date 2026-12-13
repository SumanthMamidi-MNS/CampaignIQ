"""Per-case checks: evidence, reasoning and decision, plus the verdict.

Each check returns a ``Check`` with status pass | warn | fail | skip. The verdict is FAIL if any
check fails, WARN if any warns, else PASS. Metrics, caps and eligibility are recomputed from the
dataset through the agent's own DataStore, metrics and optimizer modules, not copied from the row.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from agent.ab_validity import MENTION_RE, asks_about_assignment, case_assignment_issues, classify_comparison
from agent.data import DataStore, Request
from agent.metrics import PairMetrics, all_pair_metrics, pair_metrics
from agent.optimizer import Overrides, _ad_cap, _skip_reason, score_pair
from agent.playback import catalog_video
from agent.required_outputs import zero_count_condition
from agent.validator import validate_row

PASS, WARN, FAIL, SKIP = "pass", "warn", "fail", "skip"
TOL = 0.011


@dataclass
class Check:
    group: str  # evidence | reasoning | decision
    name: str
    status: str
    msg: str = ""


@dataclass
class CaseResult:
    case_id: str
    verdict: str
    reason: str
    steps: str
    checks: list[Check] = field(default_factory=list)
    judge: dict | None = None


# ---- trace helpers -----------------------------------------------------------------------
def trace_steps(trace: dict | None) -> list[dict]:
    steps = (trace or {}).get("steps") or []
    return [s for s in steps if isinstance(s, dict)]


def _count(trace: dict | None, key: str) -> int:
    v = (trace or {}).get(key)
    return len(v) if isinstance(v, (list, dict)) else 0


def steps_summary(trace: dict | None) -> str:
    if not trace:
        return "no trace"
    steps = trace_steps(trace)
    tools = Counter(s.get("name") or "?" for s in steps if s.get("type") == "tool")
    llm = [s for s in steps if s.get("type") == "llm"]
    hits = sum(1 for s in llm if s.get("cache_hit"))
    fallbacks = sum(1 for s in steps if s.get("type") == "fallback")
    tool_txt = ", ".join(f"{n}x{c}" if c > 1 else n for n, c in sorted(tools.items())) or "none"
    return (
        f"tools: {tool_txt}; llm calls: {len(llm)} ({hits} cached); overrides applied "
        f"{_count(trace, 'overrides_applied')}/dropped {_count(trace, 'overrides_dropped')}; "
        f"fallbacks: {fallbacks}"
    )


# ---- helpers -------------------------------------------------------------------------------
def cited_ids(row: dict) -> list[str]:
    out: list[str] = []
    for r in row.get("evidence_refs") or []:
        if isinstance(r, dict) and r.get("source_id"):
            out.append(r["source_id"])
    for c in row.get("creative_recommendations") or []:
        if isinstance(c, dict) and c.get("source_id"):
            out.append(c["source_id"])
    for c in row.get("comparisons") or []:
        if isinstance(c, dict) and c.get("comparison_id"):
            out.append(c["comparison_id"])
    return out


def _scope_of_record(store: DataStore, kind: str, sid: str) -> tuple[str | None, str | None]:
    """(scope_id, ad_id) behind a record, where applicable."""
    if kind == "delivery":
        d = store.deliveries[sid]
        return d["scope_id"], d["ad_id"]
    if kind in ("outcome-report", "secondary-report"):
        rep = (store.outcome_reports if kind == "outcome-report" else store.secondary_reports)[sid]
        d = store.deliveries.get(rep["delivery_id"])
        return (d["scope_id"], d["ad_id"]) if d else (None, None)
    if kind == "video-segment":
        d = store.deliveries.get(store.video_segments_by_id[sid]["delivery_id"])
        return (d["scope_id"], d["ad_id"]) if d else (None, None)
    if kind == "ad-limit":
        r = store.ad_limit_rows[sid]
        return r["scope_id"], r["ad_id"]
    return None, None


def foreign_reason(store: DataStore, req: Request, sid: str, case_scopes: set[str]) -> str | None:
    """Why a cited record does not belong to this case, or None when it does."""
    resolved = store.resolve_source(sid)
    if resolved is None:
        return None
    kind = resolved[0]
    if kind == "case":
        return None if sid == req.case_id else "is another case's request"
    if kind == "scope":
        owner = store.scopes[sid]["case_id"]
        return None if owner in (req.case_id, None) else f"is a scope of {owner}"
    if kind == "ad":
        return None if store.ads[sid]["campaign_id"] == req.campaign_id else "is an ad of another campaign"
    if kind == "ab-test":
        scopes = {
            store.deliveries[r["delivery_id"]]["scope_id"]
            for r in store.ab_comparison(sid)
            if r["delivery_id"] in store.deliveries
        }
        return None if scopes & case_scopes else "has no delivery in this case's scopes"
    scope_id, ad_id = _scope_of_record(store, kind, sid)
    if scope_id is None:
        return None
    if scope_id in case_scopes:
        return None
    owner = store.scopes[scope_id]["case_id"] if scope_id in store.scopes else "?"
    if owner is None:  # peer benchmark scope: fine for the same campaign's ads
        if ad_id and store.ads.get(ad_id, {}).get("campaign_id") == req.campaign_id:
            return None
        return "is a peer record of another campaign"
    return f"belongs to scope {scope_id} of {owner}"


def _num_close(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return abs(float(a) - float(b)) <= TOL
    except (TypeError, ValueError):
        return False


def _funded(row: dict) -> dict[tuple[str, str], float]:
    out: dict[tuple[str, str], float] = {}
    for a in row.get("allocations") or []:
        ad = a.get("ad_variant_id")
        sid = (a.get("scope") or {}).get("scope_id")
        amt = a.get("allocation_usd")
        if ad and sid and isinstance(amt, (int, float)):
            out[(ad, sid)] = out.get((ad, sid), 0.0) + float(amt)
    return out


def _agg(checks: list[Check], group: str, name: str, fails: list[str], warns: list[str], ok: str = "ok"):
    if fails:
        checks.append(Check(group, name, FAIL, "; ".join(fails[:3])))
    elif warns:
        checks.append(Check(group, name, WARN, "; ".join(warns[:3])))
    else:
        checks.append(Check(group, name, PASS, ok))


# ---- evidence ------------------------------------------------------------------------------
def check_evidence(
    store: DataStore, req: Request, row: dict, trace: dict | None, have_traces: bool
) -> list[Check]:
    g = "evidence"
    checks: list[Check] = []
    case_scopes = {s["scope_id"] for s in store.scopes_for_case(req.case_id)}

    # retrieval in the trace
    if trace is None:
        msg = "no trace for this case" if have_traces else "no traces supplied (offline or not yet generated)"
        checks.append(Check(g, "retrieval_traced", WARN if have_traces else SKIP, msg))
    else:
        tool_text = " ".join(
            f"{s.get('name', '')} {s.get('input_summary', '')}".lower()
            for s in trace_steps(trace)
            if s.get("type") in ("tool", "optimizer")
        )
        miss = []
        if "brief" not in tool_text:
            miss.append("brief")
        if "scope" not in tool_text:
            miss.append("case scopes")
        if miss:
            checks.append(Check(g, "retrieval_traced", WARN, f"trace shows no retrieval of: {', '.join(miss)}"))
        else:
            checks.append(Check(g, "retrieval_traced", PASS, "brief and scopes retrieved"))

    ids = cited_ids(row)
    unknown, late, foreign = [], [], []
    for sid in dict.fromkeys(ids):
        resolved = store.resolve_source(sid)
        if resolved is None:
            unknown.append(sid)
            continue
        if resolved[1] is not None and resolved[1] > req.as_of:
            late.append(f"{sid} ({resolved[1]})")
        why = foreign_reason(store, req, sid, case_scopes)
        if why:
            foreign.append(f"{sid} {why}")
    checks.append(
        Check(g, "sources_exist", FAIL, f"unknown source_id: {', '.join(unknown[:4])}")
        if unknown
        else Check(g, "sources_exist", PASS if ids else WARN, f"{len(set(ids))} cited" if ids else "no citations")
    )
    checks.append(
        Check(g, "visible_by_as_of", FAIL, f"cited after cutoff {req.as_of}: {', '.join(late[:4])}")
        if late
        else Check(g, "visible_by_as_of", PASS, "all citations dated on or before as_of")
    )
    checks.append(
        Check(g, "records_in_case", FAIL, "; ".join(foreign[:3]))
        if foreign
        else Check(g, "records_in_case", PASS, "all citations belong to the case")
    )

    # key reports behind funded pairs
    cited = set(ids)
    fails, warns = [], []
    for (ad, sid), _amt in _funded(row).items():
        if sid not in case_scopes:
            continue
        pm = pair_metrics(store, req, ad, sid)
        outs = set(pm.outcome_report_ids)
        secs = set(pm.secondary_report_ids)
        if outs and not (outs & cited):
            fails.append(f"{ad}/{sid} cites none of its outcome reports")
        elif outs - cited:
            warns.append(f"{ad}/{sid} omits {len(outs - cited)} outcome report(s)")
        if secs and not (secs & cited):
            warns.append(f"{ad}/{sid} cites none of its secondary reports")
    _agg(checks, g, "funded_pairs_cite_reports", fails, warns, "funded pairs cite their reports")
    return checks


# ---- reasoning -----------------------------------------------------------------------------
_CREDIT_RE = re.compile(
    r"\b(because|due to|driven by|caused by|thanks to|attributable|credit(?:ed)? to|the (?:video|text|image|caption|"
    r"opening|headline|cta|copy) (?:lifted|reduced|improved|raised|lowered|drove))\b",
    re.I,
)
_MULTI_RE = re.compile(r"\balso\b|\bdifference\b|\bplus\b", re.I)
_TS_RE = re.compile(r"(\d{1,2}):(\d{2})")


def _ts_ms(text: str) -> list[int]:
    return [(int(m) * 60 + int(s)) * 1000 for m, s in _TS_RE.findall(text or "")]


def expected_metric(req: Request, pm: PairMetrics):
    """(value or None, comparable) for the request's primary objective."""
    if pm.primary_status != "confirmed":
        return None, True
    if req.objective == "cost_per_outcome":
        return pm.cost_per_outcome, True
    if req.objective == "max_confirmed_outcomes":
        return pm.qualifying_outcomes, True
    if req.objective == "net_value":
        if req.outcome_value_usd is None:
            return None, False  # value per unit comes from the question text
        return pm.net_value(req.outcome_value_usd, req.incentive_cost_usd), True
    return None, False


def check_metrics(store: DataStore, req: Request, row: dict, trace: dict | None) -> list[Check]:
    g = "reasoning"
    case_scopes = {s["scope_id"] for s in store.scopes_for_case(req.case_id)}
    overridden = _count(trace, "overrides_applied") > 0
    val_fail, val_warn, st_fail, st_warn = [], [], [], []
    seen: set[tuple[str, str]] = set()
    for dm in row.get("decision_metrics") or []:
        ad = dm.get("ad_variant_id")
        sid = (dm.get("scope") or {}).get("scope_id")
        tag = f"{ad}/{sid}"
        if not ad or not sid or sid not in case_scopes:
            val_fail.append(f"{tag}: metric for a scope outside the case")
            continue
        seen.add((ad, sid))
        pm = pair_metrics(store, req, ad, sid)
        prim, sec = dm.get("primary") or {}, dm.get("secondary") or {}
        # primary value
        exp, comparable = expected_metric(req, pm)
        if comparable and not _num_close(prim.get("value"), exp):
            bucket = val_warn if (overridden and req.objective == "net_value") else val_fail
            bucket.append(f"{tag}: primary {prim.get('value')} vs recomputed {exp}")
        # secondary value, operator, limit
        if not _num_close(sec.get("value"), pm.secondary_value):
            val_fail.append(f"{tag}: secondary {sec.get('value')} vs recomputed {pm.secondary_value}")
        if sec.get("operator") != req.secondary_operator or not _num_close(sec.get("limit"), req.secondary_limit_pct):
            val_fail.append(f"{tag}: limit {sec.get('operator')} {sec.get('limit')} differs from the request")
        # internal consistency of meets_limit
        mv, lim, op = sec.get("value"), sec.get("limit"), sec.get("operator")
        if isinstance(mv, (int, float)) and isinstance(lim, (int, float)) and sec.get("meets_limit") is not None:
            calc = mv <= lim if op == "<=" else mv >= lim
            if calc != sec["meets_limit"] and abs(mv - lim) > 0.011:
                val_fail.append(f"{tag}: meets_limit contradicts value {mv} vs limit {lim}")
        # statuses
        for label, rep, expected in (
            ("primary", prim.get("status"), pm.primary_status if (exp is not None or not comparable) else "unavailable"),
            ("secondary", sec.get("status"), pm.secondary_status),
        ):
            if rep == "confirmed" and expected != "confirmed":
                st_fail.append(f"{tag}: {label} reported confirmed but is {expected}")
            elif rep in ("pending", "unavailable") and expected == "confirmed" and (label == "secondary" or comparable):
                st_warn.append(f"{tag}: {label} reported {rep} but is confirmed")
        ml = sec.get("meets_limit")
        if ml is True and pm.meets_limit is not True:
            st_fail.append(f"{tag}: meets_limit true but recomputed {pm.meets_limit}")
        elif ml is False and pm.meets_limit is True:
            st_fail.append(f"{tag}: meets_limit false but recomputed true")
    # every funded pair needs a metrics entry
    for pair in _funded(row):
        if pair[1] in case_scopes and pair not in seen:
            val_fail.append(f"{pair[0]}/{pair[1]}: funded but no decision_metrics entry")
    checks: list[Check] = []
    _agg(checks, g, "metrics_recomputed", val_fail, val_warn, f"{len(seen)} metric entries match the records")
    _agg(checks, g, "statuses_correct", st_fail, st_warn, "statuses and meets_limit agree with the records")
    return checks


def check_comparisons(store: DataStore, req: Request, row: dict) -> list[Check]:
    g = "reasoning"
    case_scopes = {s["scope_id"] for s in store.scopes_for_case(req.case_id)}
    available = [
        c for c in store.comparison_ids_for_scopes(case_scopes) if store.comparison_visible(c, req.as_of)
    ]
    fails, warns, credit_warns, analyzed = [], [], [], set()
    for c in row.get("comparisons") or []:
        if c.get("status") != "analyzed":
            continue
        cid = c.get("comparison_id")
        if not cid:
            fails.append("analyzed comparison without comparison_id")
            continue
        analyzed.add(cid)
        rows = store.ab_comparison(cid)
        if not rows:
            fails.append(f"{cid}: unknown comparison")
            continue
        if not store.comparison_visible(cid, req.as_of):
            fails.append(f"{cid}: not reported by {req.as_of}")
        if cid not in available and store.comparison_visible(cid, req.as_of):
            fails.append(f"{cid}: deliveries are not in this case's scopes")
        real_arms = {r["arm_id"] for r in rows}
        arms = c.get("arms") or []
        if len(set(arms)) < 2:
            fails.append(f"{cid}: fewer than two arms reported")
        elif not set(arms) <= real_arms:
            fails.append(f"{cid}: arms {sorted(set(arms) - real_arms)} are not recorded arms")
        elif real_arms - set(arms):
            warns.append(f"{cid}: arm(s) {sorted(real_arms - set(arms))} not reported")
        # single-element credit while the design changes several things
        finding = c.get("finding") or ""
        varied = c.get("varied") or []
        data_multi = any(_MULTI_RE.search(r["changed_element"] or "") for r in rows)
        if _CREDIT_RE.search(finding) and (len(varied) > 1 or data_multi):
            credit_warns.append(f"{cid}: finding credits one element but the arms differ in several ways")
    for cid in sorted(analyzed):
        cls = classify_comparison(store, cid)
        if not cls["excluded"]:
            continue
        text = next((c.get("finding") or "" for c in row["comparisons"] if c.get("comparison_id") == cid), "")
        if not (any(e["delivery_id"] in text for e in cls["excluded"]) or MENTION_RE.search(text)):
            warns.append(f"{cid}: finding does not mention the excluded non-randomized delivery ({', '.join(e['delivery_id'] for e in cls['excluded'])})")
    missing = [c for c in available if c not in analyzed]
    if missing:
        warns.append(f"visible comparison(s) not analyzed: {', '.join(missing[:3])}")
    checks: list[Check] = []
    _agg(checks, g, "comparisons_valid", fails, warns, f"{len(analyzed)} analyzed comparison(s) valid")
    _agg(checks, g, "single_element_credit", [], credit_warns, "no over-credited single elements")
    return checks


_DEADLINE_KEY = re.compile(r"\bby\b|deadline|\breport|review|settle|result", re.I)
_CONCRETE_DATE = re.compile(
    r"\d{4}-\d{2}-\d{2}|\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+\d{1,2}(?:st|nd|rd|th)?\b",
    re.I,
)
_TIMING_RECORD = re.compile(r"test slot|result date|results? (?:by|on)|days? after delivery|review (?:date|days?|window)|settles?\b", re.I)


def states_deadline(store: DataStore | None, req: Request) -> bool:
    """A concrete date (month-name or ISO) near a by/deadline/report/review/settle word in the question,
    or a visible ad-limit record of this case whose reason gives a test slot, result date or review timing."""
    q = req.question
    for m in _CONCRETE_DATE.finditer(q):
        if _DEADLINE_KEY.search(q[max(0, m.start() - 60) : m.end() + 30]):
            return True
    if store is not None:
        scopes = {sc["scope_id"] for sc in store.scopes_for_case(req.case_id)}
        for r in store.ad_limit_rows.values():
            if r["scope_id"] in scopes and r["reported_on"] <= req.as_of and _TIMING_RECORD.search(r["reason"] or ""):
                return True
    return False


def check_proposed_tests(req: Request, row: dict, store: DataStore | None = None) -> list[Check]:
    g = "reasoning"
    q = req.question
    priced = bool(re.search(r"per arm|setup fee|one-time|\bquote\b|test price|per (?:delivery|click|day)", q, re.I))
    deadline = states_deadline(store, req)
    proposed = [c for c in row.get("comparisons") or [] if c.get("status") == "proposed"]
    fails, warns = [], []
    wants_test = bool(re.search(r"(propose|recommend|follow-up|next|assess).{0,50}(\btest\b|a/b)", q, re.I))
    cond = zero_count_condition(store, req) if store is not None else None
    if cond:  # "only if ... settled count of zero": the evidence at as_of decides
        wants_test = cond["met"]
        if not cond["met"] and proposed:
            fails.append(f"a test is proposed although the condition is not met (latest report {cond['report_id']} is {cond['status']})")
    if store is not None and not wants_test and asks_about_assignment(q) and case_assignment_issues(store, req):
        wants_test = True  # a non-randomized refill contaminates the comparison: a clean rerun is expected
    if wants_test and not proposed:
        warns.append("the request asks about a test but none is proposed")
    for i, c in enumerate(proposed, 1):
        tag = f"proposed test {i}"
        if len([a for a in (c.get("arms") or []) if a]) < 2:
            fails.append(f"{tag}: needs two arms")
        for key in ("varied", "held_fixed", "decision_rule"):
            if not c.get(key):
                fails.append(f"{tag}: missing {key}")
        if c.get("comparison_id") is not None:
            fails.append(f"{tag}: proposed test must have a null comparison_id")
        if priced:
            for key in ("estimated_cost_usd", "available_for_test_usd", "fits_budget"):
                if key not in c:
                    fails.append(f"{tag}: request gives prices but {key} is missing")
            est, avail = c.get("estimated_cost_usd"), c.get("available_for_test_usd")
            if isinstance(avail, (int, float)) and abs(avail - row["unallocated"]) > TOL:
                fails.append(f"{tag}: available_for_test_usd {avail} != unallocated {row['unallocated']}")
            if isinstance(est, (int, float)) and isinstance(avail, (int, float)) and "fits_budget" in c:
                if bool(c["fits_budget"]) != (est <= avail + 0.005):
                    fails.append(f"{tag}: fits_budget contradicts cost {est} vs available {avail}")
        if deadline and "fits_deadline" not in c:
            warns.append(f"{tag}: request states a deadline but fits_deadline is missing")
    checks: list[Check] = []
    if not proposed and not wants_test and not fails:
        checks.append(Check(g, "proposed_tests_complete", SKIP, "no proposed test expected"))
    else:
        _agg(checks, g, "proposed_tests_complete", fails, warns, f"{len(proposed)} proposed test(s) complete")
    return checks


def check_timestamps(store: DataStore, req: Request, row: dict, catalog: dict | None) -> list[Check]:
    g = "reasoning"
    fails, warns, checked = [], [], 0
    for c in row.get("creative_recommendations") or []:
        ref = str(c.get("reference") or "")
        stamps = _ts_ms(ref)
        if not stamps:
            continue
        checked += 1
        ad = c.get("ad_variant_id")
        if not ad:
            continue
        # Only this case's deliveries of the ad count: they are what this client's viewers saw.
        case_dels = [
            d
            for sc in store.scopes_for_case(req.case_id)
            for d in store.deliveries_for_scope(sc["scope_id"], req.as_of)
            if d["ad_id"] == ad
        ]
        segs = [s for d in case_dels for s in store.video_segments(d["delivery_id"])]
        segs = [s for s in segs if s["reported_on"] <= req.as_of]
        if segs:
            lo = min(s["segment_start_ms"] for s in segs)
            hi = max(s["segment_end_ms"] for s in segs)
            # A whole-second mm:ss citation may round the window outward (floor start, ceil end).
            lo_ok, hi_ok = (lo // 1000) * 1000, -(-hi // 1000) * 1000
            if not all(lo_ok <= t <= hi_ok for t in stamps):
                fails.append(f"{ad}: {ref} is outside the played window ({lo / 1000:g}s-{hi / 1000:g}s)")
        else:
            video = catalog_video(store.ad(ad))
            dur = (video or {}).get("duration_s")
            if dur:
                if not all(0 <= t <= -(-int(dur * 1000) // 1000) * 1000 for t in stamps):
                    fails.append(f"{ad}: {ref} is beyond the video duration ({dur:g}s)")
            else:
                warns.append(f"{ad}: timestamp {ref} cannot be verified (no segment data or catalog video)")
        sid = c.get("source_id")
        if sid and sid in store.video_segments_by_id:
            seg = store.video_segments_by_id[sid]
            d = store.deliveries.get(seg["delivery_id"])
            if d and d["ad_id"] != ad:
                fails.append(f"{sid} is a segment of {d['ad_id']}, not {ad}")
    checks: list[Check] = []
    if checked == 0:
        checks.append(Check(g, "timestamps_exist", SKIP, "no timestamps cited"))
    else:
        _agg(checks, g, "timestamps_exist", fails, warns, f"{checked} timestamp reference(s) verified")
    return checks


# ---- decision ------------------------------------------------------------------------------
def check_decision(store: DataStore, req: Request, row: dict, trace: dict | None) -> list[Check]:
    g = "decision"
    issues = validate_row(store, req, row)
    buckets: dict[str, list[str]] = {"eligible_scopes": [], "caps_respected": [], "budget_reconciles": [], "funded_pass_limit": [], "output_contract": []}
    for msg in issues:
        low = msg.lower()
        if "source_id" in low or "cutoff" in low:
            continue  # reported by the evidence checks
        if "not an eligible scope" in low or "unknown ad" in low:
            buckets["eligible_scopes"].append(msg)
        elif "exceeds" in low and "cap" in low:
            buckets["caps_respected"].append(msg)
        elif "!= budget" in low or "unallocated" in low:
            buckets["budget_reconciles"].append(msg)
        elif "meets_limit=" in low:
            buckets["funded_pass_limit"].append(msg)
        else:
            buckets["output_contract"].append(msg)
    ok_text = {
        "eligible_scopes": "allocations use eligible scopes of this case only",
        "caps_respected": "scope and ad caps respected",
        "budget_reconciles": f"allocations + unallocated = ${req.budget_usd:g}",
        "funded_pass_limit": "every funded pair is confirmed and meets the secondary limit",
        "output_contract": "row follows the output contract",
    }
    checks = [Check(g, n, FAIL, "; ".join(m[:3])) if m else Check(g, n, PASS, ok_text[n]) for n, m in buckets.items()]
    if buckets["output_contract"] and any("array" in m or "mismatch" in m for m in buckets["output_contract"]):
        return checks  # structure is broken; deeper checks are unreliable

    # the row's own metrics for funded pairs must show a passing, confirmed secondary
    own_fail = []
    entries = {(d.get("ad_variant_id"), (d.get("scope") or {}).get("scope_id")): d for d in row["decision_metrics"]}
    for pair in _funded(row):
        d = entries.get(pair)
        if d and ((d.get("secondary") or {}).get("meets_limit") is not True or (d.get("secondary") or {}).get("status") != "confirmed"):
            own_fail.append(f"{pair[0]}/{pair[1]}: plan funds it but its own metrics do not show a confirmed pass")
    if own_fail:
        checks.append(Check(g, "plan_consistent_with_metrics", FAIL, "; ".join(own_fail[:3])))
    else:
        checks.append(Check(g, "plan_consistent_with_metrics", PASS, "funded pairs pass in the plan's own metrics"))

    # ranking sanity
    overridden = _count(trace, "overrides_applied") > 0
    funded = _funded(row)
    case_ids = {s["scope_id"] for s in store.scopes_for_case(req.case_id, eligible_only=True)}
    if any(sid not in case_ids for _, sid in funded):
        checks.append(Check(g, "ranking_sane", SKIP, "skipped: funds an ineligible scope"))
        return checks
    ov = Overrides()
    pairs = all_pair_metrics(store, req)
    scores: dict[tuple[str, str], float] = {}
    for pm in pairs:
        if _skip_reason(pm, store.scope(pm.scope_id), req, ov) is None:
            sc = score_pair(pm, req, ov)
            if sc is not None:
                scores[(pm.ad_id, pm.scope_id)] = sc
    used: dict[str, float] = {}
    for (_ad, sid), amt in funded.items():
        used[sid] = used.get(sid, 0.0) + amt
    dominated = []
    for (ad, sid), sc in scores.items():
        if (ad, sid) in funded:
            continue
        cap = _ad_cap(store, req, ad, sid, ov)["cap"]
        scope_cap = store.scope(sid)["max_spend_usd"]
        room = (scope_cap if scope_cap is not None else float("inf")) - used.get(sid, 0.0)
        if cap <= 0 or room <= 0.005:
            continue
        worse = [f"{fa}/{fs}" for (fa, fs) in funded if (fa, fs) in scores and scores[(fa, fs)] < sc - 1e-9]
        if worse:
            dominated.append(f"{ad}/{sid} ranks above funded {worse[0]} and has spare cap")
    if dominated and overridden:
        checks.append(Check(g, "ranking_sane", PASS, "a dominating pair is unfunded, explained by applied overrides"))
    elif dominated:
        checks.append(Check(g, "ranking_sane", WARN, "; ".join(dominated[:2])))
    else:
        checks.append(Check(g, "ranking_sane", PASS, "no funded pair is dominated by an eligible passing pair"))
    return checks


# ---- verdict -------------------------------------------------------------------------------
def verdict_of(checks: list[Check]) -> tuple[str, str]:
    fails = [c for c in checks if c.status == FAIL]
    warns = [c for c in checks if c.status == WARN]
    if fails:
        return "FAIL", "; ".join(f"{c.name}: {c.msg}" for c in fails[:2])
    if warns:
        return "WARN", "; ".join(f"{c.name}: {c.msg}" for c in warns[:2])
    return "PASS", "all checks passed"


def evaluate_case(
    store: DataStore,
    req: Request,
    row: dict | None,
    trace: dict | None,
    have_traces: bool = False,
    catalog: dict | None = None,
) -> CaseResult:
    if row is None:
        return CaseResult(
            req.case_id, "FAIL", "missing row in output.csv", steps_summary(trace),
            [Check("decision", "row_present", FAIL, "missing row")],
        )
    checks: list[Check] = []
    groups = (
        ("evidence", lambda: check_evidence(store, req, row, trace, have_traces)),
        ("reasoning", lambda: check_metrics(store, req, row, trace)),
        ("reasoning", lambda: check_comparisons(store, req, row)),
        ("reasoning", lambda: check_proposed_tests(req, row, store)),
        ("reasoning", lambda: check_timestamps(store, req, row, catalog)),
        ("decision", lambda: check_decision(store, req, row, trace)),
    )
    for group, fn in groups:
        try:
            checks.extend(fn())
        except Exception as exc:  # noqa: BLE001 - a malformed row must yield a FAIL, not a crash
            checks.append(Check(group, "check_error", FAIL, f"{type(exc).__name__}: {exc}"))
    verdict, reason = verdict_of(checks)
    return CaseResult(req.case_id, verdict, reason, steps_summary(trace), checks)
