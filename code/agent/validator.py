"""Deterministic checks of the output contract and the allocation constraints."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from .data import DataStore, Request
from .metrics import pair_metrics
from .writer import HEADER

ARRAY_FIELDS = ("allocations", "decision_metrics", "creative_recommendations", "comparisons", "evidence_refs")


def check_header(path: Path | str) -> list[str]:
    with open(path, encoding="utf-8", newline="") as fh:
        first = next(csv.reader(fh), None)
    return [] if first == HEADER else [f"header mismatch: {first}"]


def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _walk_source_ids(row: dict) -> list[tuple[str, str]]:
    out = [(r.get("source_id"), "evidence_refs") for r in row["evidence_refs"] if isinstance(r, dict)]
    for c in row["creative_recommendations"]:
        if isinstance(c, dict) and c.get("source_id"):
            out.append((c["source_id"], "creative_recommendations"))
    for c in row["comparisons"]:
        if isinstance(c, dict) and c.get("comparison_id"):
            out.append((c["comparison_id"], "comparisons"))
    return out


def validate_row(store: DataStore, req: Request, row: dict, apply_future_limits: bool = False) -> list[str]:
    """Return a list of issue strings (empty when the row is valid)."""
    issues: list[str] = []
    cid = req.case_id
    if row.get("case_id") != cid:
        issues.append(f"case_id mismatch: {row.get('case_id')} vs {cid}")
    for f in ARRAY_FIELDS:
        v = row.get(f)
        if not isinstance(v, list):
            issues.append(f"{f} is not an array")
        elif not all(isinstance(x, dict) for x in v):
            issues.append(f"{f} must contain objects")
    if not isinstance(row.get("rationale"), str) or not row["rationale"].strip():
        issues.append("rationale is empty")
    if issues:
        return issues
    if not _is_num(row.get("unallocated")):
        return issues + ["unallocated_budget_usd is not a number"]

    eligible = {s["scope_id"]: s for s in store.scopes_for_case(cid, eligible_only=True)}
    per_scope: dict[str, float] = {}
    seen_pairs: set[tuple[str, str]] = set()
    total = 0.0
    for a in row["allocations"]:
        ad = a.get("ad_variant_id")
        sid = (a.get("scope") or {}).get("scope_id")
        amt = a.get("allocation_usd")
        if not ad or not sid or not _is_num(amt):
            issues.append(f"malformed allocation {a}")
            continue
        if amt <= 0:
            issues.append(f"non-positive allocation for {ad}/{sid}")
        if sid not in eligible:
            issues.append(f"scope {sid} is not an eligible scope of {cid}")
            continue
        if store.ad(ad) is None:
            issues.append(f"unknown ad {ad}")
            continue
        if (ad, sid) in seen_pairs:
            issues.append(f"duplicate allocation {ad}/{sid}")
        seen_pairs.add((ad, sid))
        total += amt
        per_scope[sid] = per_scope.get(sid, 0.0) + amt
        # ad cap
        limits = store.visible_ad_limits(sid, ad, req.as_of)
        applicable = [lim for lim in limits if apply_future_limits or not lim.future_effective]
        if (
            applicable
            and applicable[-1].max_spend_usd is not None
            and amt > applicable[-1].max_spend_usd + 0.005
        ):
            issues.append(
                f"{ad}/{sid} ${amt} exceeds ad cap ${applicable[-1].max_spend_usd} ({applicable[-1].limit_id})"
            )
        # secondary limit
        pm = pair_metrics(store, req, ad, sid)
        if pm.meets_limit is not True:
            issues.append(f"{ad}/{sid} is funded but meets_limit={pm.meets_limit} ({pm.secondary_status})")
    for sid, amt in per_scope.items():
        cap = eligible[sid]["max_spend_usd"]
        if cap is not None and amt > cap + 0.005:
            issues.append(f"scope {sid} total ${amt} exceeds cap ${cap}")
    if abs(total + row["unallocated"] - req.budget_usd) > 0.01:
        issues.append(f"allocations {total} + unallocated {row['unallocated']} != budget {req.budget_usd}")
    if row["unallocated"] < -0.005:
        issues.append("unallocated is negative")

    for dm in row["decision_metrics"]:
        for key in ("ad_variant_id", "scope", "primary", "secondary"):
            if key not in dm:
                issues.append(f"decision_metrics entry missing {key}")
    issues.extend(_check_sources(store, req, row))
    return issues


def _check_sources(store: DataStore, req: Request, row: dict) -> list[str]:
    issues = []
    for sid, where in _walk_source_ids(row):
        if not sid:
            issues.append(f"{where}: entry without source_id")
            continue
        resolved = store.resolve_source(sid)
        if resolved is None:
            issues.append(f"{where}: unknown source_id {sid}")
            continue
        kind, visible_from = resolved
        if kind == "case" and sid != req.case_id:
            issues.append(f"{where}: source_id {sid} is another case")
        if visible_from is not None and visible_from > req.as_of:
            issues.append(f"{where}: source_id {sid} is dated {visible_from}, after the cutoff {req.as_of}")
    return issues


def validate_file(store: DataStore, path: Path | str, requests: list[Request]) -> list[str]:
    from .writer import read_output

    issues = check_header(path)
    try:
        rows = read_output(path)
    except (json.JSONDecodeError, KeyError, ValueError) as exc:
        return issues + [f"cannot parse {path}: {exc}"]
    by_id = {r["case_id"]: r for r in rows}
    if len(by_id) != len(rows):
        issues.append("duplicate case_id rows")
    for req in requests:
        row = by_id.get(req.case_id)
        if row is None:
            issues.append(f"{req.case_id}: missing row")
            continue
        issues.extend(f"{req.case_id}: {i}" for i in validate_row(store, req, row))
    extra = set(by_id) - {r.case_id for r in requests}
    if extra:
        issues.append(f"unexpected case ids: {sorted(extra)[:5]}")
    return issues
