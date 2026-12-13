"""Score a run on the sample requests against dataset/sample_output.csv."""

from __future__ import annotations

import json

from agent.data import DataStore

TOL = 0.011


def _alloc(items) -> list[tuple]:
    return sorted(
        (a["ad_variant_id"], a["scope"]["scope_id"], round(float(a["allocation_usd"]), 2)) for a in items
    )


def _close(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return abs(float(a) - float(b)) <= TOL
    except (TypeError, ValueError):
        return False


def _ratio(n: int, d: int) -> float | None:
    return None if d == 0 else n / d


def score_sample(store: DataStore, rows: list[dict]) -> dict:
    """rows: parsed run rows (writer.read_output shape). Returns counts and rates."""
    got_by_id = {r["case_id"]: r for r in rows}
    c = dict.fromkeys(
        (
            "cases", "scored", "alloc_ok", "unalloc_ok", "alloc_and_unalloc_ok",
            "metric_exp", "metric_found", "metric_primary_value", "metric_primary_status",
            "metric_sec_value", "metric_sec_status", "metric_meets_limit", "metric_all",
            "cmp_exp", "cmp_got", "cmp_hit", "proposed_exp", "proposed_ok",
            "creative_exp", "creative_ok", "creative_got", "creative_extra",
            "ref_exp", "ref_got", "ref_hit", "ref_case_recall_sum", "ref_case_n",
            "cases_all_metrics",
        ),
        0,
    )
    for cid, exp in store.sample_output.items():
        c["cases"] += 1
        got = got_by_id.get(cid)
        if got is None:
            continue
        c["scored"] += 1
        a_ok = _alloc(json.loads(exp["allocations_json"])) == _alloc(got["allocations"])
        u_ok = _close(exp["unallocated_budget_usd"], got["unallocated"])
        c["alloc_ok"] += a_ok
        c["unalloc_ok"] += u_ok
        c["alloc_and_unalloc_ok"] += a_ok and u_ok

        # decision metrics, matched on (ad, scope)
        gm = {(d["ad_variant_id"], d["scope"]["scope_id"]): d for d in got["decision_metrics"]}
        case_all = True
        for e in json.loads(exp["decision_metrics_json"]):
            key = (e["ad_variant_id"], e["scope"]["scope_id"])
            c["metric_exp"] += 1
            g = gm.get(key)
            if g is None:
                case_all = False
                continue
            c["metric_found"] += 1
            ep, gp, es, gs = e["primary"], g.get("primary") or {}, e["secondary"], g.get("secondary") or {}
            checks = (
                ("metric_primary_value", _close(ep.get("value"), gp.get("value"))),
                ("metric_primary_status", ep.get("status") == gp.get("status")),
                ("metric_sec_value", _close(es.get("value"), gs.get("value"))),
                ("metric_sec_status", es.get("status") == gs.get("status")),
                ("metric_meets_limit", es.get("meets_limit") == gs.get("meets_limit")),
            )
            for k, ok in checks:
                c[k] += ok
            all_ok = all(ok for _, ok in checks)
            c["metric_all"] += all_ok
            case_all = case_all and all_ok
        c["cases_all_metrics"] += case_all

        # comparisons
        ec = json.loads(exp["comparisons_json"])
        e_ids = {x["comparison_id"] for x in ec if x.get("status") == "analyzed" and x.get("comparison_id")}
        g_ids = {x["comparison_id"] for x in got["comparisons"] if x.get("status") == "analyzed" and x.get("comparison_id")}
        c["cmp_exp"] += len(e_ids)
        c["cmp_got"] += len(g_ids)
        c["cmp_hit"] += len(e_ids & g_ids)
        e_prop = any(x.get("status") == "proposed" for x in ec)
        g_prop = any(x.get("status") == "proposed" for x in got["comparisons"])
        c["proposed_exp"] += e_prop
        c["proposed_ok"] += e_prop and g_prop

        # creative recommendation presence
        e_cr = bool(json.loads(exp["creative_recommendations_json"]))
        g_cr = bool(got["creative_recommendations"])
        c["creative_exp"] += e_cr
        c["creative_ok"] += e_cr and g_cr
        c["creative_got"] += g_cr
        c["creative_extra"] += g_cr and not e_cr

        # evidence refs
        e_refs = {x["source_id"] for x in json.loads(exp["evidence_refs_json"])}
        g_refs = {x["source_id"] for x in got["evidence_refs"] if x.get("source_id")}
        c["ref_exp"] += len(e_refs)
        c["ref_got"] += len(g_refs)
        c["ref_hit"] += len(e_refs & g_refs)
        if e_refs:
            c["ref_case_recall_sum"] += len(e_refs & g_refs) / len(e_refs)
            c["ref_case_n"] += 1
    return c


def sample_table(c: dict) -> list[tuple[str, str, str]]:
    """(measure, value, detail) rows for the aggregate table."""

    def pct(n, d):
        return "n/a" if d == 0 else f"{100 * n / d:.1f}%"

    def frac(n, d):
        return f"{n}/{d}"

    s = c["scored"]
    return [
        ("Sample cases scored", frac(s, c["cases"]), "rows present in the run"),
        ("Allocation exact match (ad, scope, amount)", pct(c["alloc_ok"], s), frac(c["alloc_ok"], s)),
        ("Unallocated budget match", pct(c["unalloc_ok"], s), frac(c["unalloc_ok"], s)),
        ("Allocation and unallocated both match", pct(c["alloc_and_unalloc_ok"], s), frac(c["alloc_and_unalloc_ok"], s)),
        ("Expected metric entries found (ad+scope)", pct(c["metric_found"], c["metric_exp"]), frac(c["metric_found"], c["metric_exp"])),
        ("Primary value within 0.01", pct(c["metric_primary_value"], c["metric_found"]), frac(c["metric_primary_value"], c["metric_found"])),
        ("Primary status agrees", pct(c["metric_primary_status"], c["metric_found"]), frac(c["metric_primary_status"], c["metric_found"])),
        ("Secondary value within 0.01", pct(c["metric_sec_value"], c["metric_found"]), frac(c["metric_sec_value"], c["metric_found"])),
        ("Secondary status agrees", pct(c["metric_sec_status"], c["metric_found"]), frac(c["metric_sec_status"], c["metric_found"])),
        ("meets_limit agrees", pct(c["metric_meets_limit"], c["metric_found"]), frac(c["metric_meets_limit"], c["metric_found"])),
        ("Cases with every expected metric matching", pct(c["cases_all_metrics"], s), frac(c["cases_all_metrics"], s)),
        ("Analyzed comparison recall", pct(c["cmp_hit"], c["cmp_exp"]), frac(c["cmp_hit"], c["cmp_exp"])),
        ("Analyzed comparison precision", pct(c["cmp_hit"], c["cmp_got"]), frac(c["cmp_hit"], c["cmp_got"])),
        ("Proposed test present when expected", pct(c["proposed_ok"], c["proposed_exp"]), frac(c["proposed_ok"], c["proposed_exp"])),
        ("Creative recommendation present when expected", pct(c["creative_ok"], c["creative_exp"]), frac(c["creative_ok"], c["creative_exp"])),
        ("Creative recommendation given when not expected", pct(c["creative_extra"], s - c["creative_exp"]), frac(c["creative_extra"], s - c["creative_exp"])),
        ("Evidence source_id recall (micro)", pct(c["ref_hit"], c["ref_exp"]), frac(c["ref_hit"], c["ref_exp"])),
        ("Evidence source_id precision (micro)", pct(c["ref_hit"], c["ref_got"]), frac(c["ref_hit"], c["ref_got"])),
        (
            "Evidence source_id recall (mean per case)",
            "n/a" if c["ref_case_n"] == 0 else f"{100 * c['ref_case_recall_sum'] / c['ref_case_n']:.1f}%",
            f"{c['ref_case_n']} cases",
        ),
    ]
