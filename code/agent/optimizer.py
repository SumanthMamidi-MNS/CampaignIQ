"""Greedy constrained allocator over (ad, scope) pairs."""

from __future__ import annotations

from dataclasses import dataclass, field

from .data import DataStore, Request
from .metrics import PairMetrics, all_pair_metrics

INF = float("inf")


@dataclass
class Overrides:
    excluded_scopes: set[str] = field(default_factory=set)
    excluded_ads: set[str] = field(default_factory=set)
    excluded_pairs: set[tuple[str, str]] = field(default_factory=set)  # (ad_id, scope_id)
    value_per_unit: dict[str, float] = field(default_factory=dict)  # ad_id -> USD per qualifying unit
    min_confirmed_outcomes: int | None = None
    allowed_ads: set[str] | None = None  # whitelist
    extra_caps: dict[tuple[str, str], float] = field(default_factory=dict)  # (ad_id, scope_id) -> USD
    apply_future_limits: bool = False  # apply limits whose effective_on is after as_of


@dataclass
class AllocationResult:
    allocations: list[dict]  # {ad_id, scope_id, amount, pair}
    unallocated: float
    steps: list[dict]
    ad_caps: dict[tuple[str, str], dict]  # (ad, scope) -> {cap, limit_id, future_effective}

    def to_json(self) -> list[dict]:
        return [
            {"ad_variant_id": a["ad_id"], "scope": {"scope_id": a["scope_id"]}, "allocation_usd": a["amount"]}
            for a in self.allocations
        ]


def _ad_cap(store: DataStore, req: Request, ad: str, scope: str, ov: Overrides) -> dict:
    """Spend cap for the pair from ad_limits visible at as_of. Future-effective limits are flagged."""
    limits = store.visible_ad_limits(scope, ad, req.as_of)
    info = {"cap": INF, "limit_id": None, "future_effective": False, "skipped_future": None}
    chosen = None
    for lim in reversed(limits):
        if lim.future_effective and not ov.apply_future_limits:
            if info["skipped_future"] is None:
                info["skipped_future"] = lim.limit_id
            continue
        chosen = lim
        break
    if chosen is not None:
        info["limit_id"] = chosen.limit_id
        info["future_effective"] = chosen.future_effective
        if chosen.max_spend_usd is not None:
            info["cap"] = chosen.max_spend_usd
    cap = ov.extra_caps.get((ad, scope))
    if cap is not None:
        info["cap"] = min(info["cap"], cap)
    return info


def score_pair(pm: PairMetrics, req: Request, ov: Overrides) -> float | None:
    """Higher is better. None when the pair cannot be scored."""
    if not pm.qualifying_outcomes or pm.spend_usd <= 0:
        return None
    n, spend = pm.qualifying_outcomes, pm.spend_usd
    if req.objective == "cost_per_outcome":
        return -(spend / n)
    if req.objective == "max_confirmed_outcomes":
        return n / spend
    if req.objective == "net_value":
        value = ov.value_per_unit.get(pm.ad_id, req.outcome_value_usd)
        if value is None:
            return n / spend  # no value known: fall back to outcomes per dollar
        net = value * n - spend - (req.incentive_cost_usd or 0.0) * n
        return net / spend
    raise ValueError(f"unknown objective {req.objective}")


def _skip_reason(pm: PairMetrics, scope: dict | None, req: Request, ov: Overrides) -> str | None:
    if scope is None or scope["eligible"] != 1:
        return "scope is not eligible"
    if pm.scope_id in ov.excluded_scopes:
        return "scope excluded by override"
    if pm.ad_id in ov.excluded_ads:
        return "ad excluded by override"
    if (pm.ad_id, pm.scope_id) in ov.excluded_pairs:
        return "pair excluded by override"
    if ov.allowed_ads is not None and pm.ad_id not in ov.allowed_ads:
        return "ad not in the allowed list"
    if pm.primary_status != "confirmed" or not pm.qualifying_outcomes:
        return (
            f"primary result is {pm.primary_status if pm.primary_status != 'confirmed' else 'zero outcomes'}"
        )
    if pm.meets_limit is None:
        return f"secondary metric is {pm.secondary_status}, so the limit cannot be checked"
    if pm.meets_limit is False:
        return "secondary metric misses the limit"
    if ov.min_confirmed_outcomes is not None and pm.qualifying_outcomes < ov.min_confirmed_outcomes:
        return f"fewer than {ov.min_confirmed_outcomes} confirmed outcomes"
    return None


def allocate(
    store: DataStore, req: Request, pairs: list[PairMetrics] | None = None, overrides: Overrides | None = None
) -> AllocationResult:
    ov = overrides or Overrides()
    pairs = pairs if pairs is not None else all_pair_metrics(store, req)
    steps: list[dict] = []
    ad_caps: dict[tuple[str, str], dict] = {}
    candidates: list[tuple[float, PairMetrics]] = []
    for pm in pairs:
        reason = _skip_reason(pm, store.scope(pm.scope_id), req, ov)
        score = score_pair(pm, req, ov) if reason is None else None
        if reason is None and score is None:
            reason = "pair cannot be scored"
        if reason:
            steps.append({"ad_id": pm.ad_id, "scope_id": pm.scope_id, "action": "skipped", "reason": reason})
            continue
        candidates.append((score, pm))
    # Best objective score first; ties go to more confirmed outcomes, then lower ids.
    candidates.sort(key=lambda t: (-t[0], -(t[1].qualifying_outcomes or 0), t[1].ad_id, t[1].scope_id))

    remaining = req.budget_usd
    room: dict[str, float] = {}
    allocations: list[dict] = []
    for score, pm in candidates:
        scope = store.scope(pm.scope_id)
        if pm.scope_id not in room:
            room[pm.scope_id] = scope["max_spend_usd"] if scope["max_spend_usd"] is not None else INF
        info = _ad_cap(store, req, pm.ad_id, pm.scope_id, ov)
        ad_caps[(pm.ad_id, pm.scope_id)] = info
        amount = min(info["cap"], room[pm.scope_id], remaining)
        step = {"ad_id": pm.ad_id, "scope_id": pm.scope_id, "score": score}
        if amount <= 0:
            if info["cap"] <= 0:
                why = f"ad cap is $0 ({info['limit_id']})"
            elif room[pm.scope_id] <= 0:
                why = "scope spend room already used"
            else:
                why = "budget exhausted"
            steps.append({**step, "action": "skipped", "reason": why})
            continue
        amount = round(amount, 2)
        binding = (
            "ad cap"
            if amount == info["cap"]
            else "scope room"
            if amount == room[pm.scope_id]
            else "remaining budget"
        )
        allocations.append({"ad_id": pm.ad_id, "scope_id": pm.scope_id, "amount": amount, "pair": pm})
        remaining = round(remaining - amount, 2)
        room[pm.scope_id] = round(room[pm.scope_id] - amount, 2)
        steps.append({**step, "action": "funded", "amount": amount, "reason": f"limited by {binding}"})
    return AllocationResult(allocations, round(remaining, 2), steps, ad_caps)
