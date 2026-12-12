"""Pooled metrics per (ad, scope) over the deliveries visible at the cutoff."""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from .data import DataStore, Request

PRIMARY_UNITS = {"cost_per_outcome": "USD", "net_value": "USD", "max_confirmed_outcomes": "count"}


def round2(x: float | None) -> float | None:
    return None if x is None else round(x + 0.0, 2)


def meets(rate_num: int, rate_den: int, operator: str, limit: float) -> bool:
    """Exact comparison of 100*num/den against the limit (no float drift)."""
    rate = Fraction(100 * rate_num, rate_den)
    lim = Fraction(str(limit))
    return rate <= lim if operator == "<=" else rate >= lim


@dataclass
class PairMetrics:
    ad_id: str
    scope_id: str
    delivery_ids: list[str] = field(default_factory=list)  # all deliveries in the pool
    used_delivery_ids: list[str] = field(default_factory=list)  # deliveries with a confirmed outcome
    outcome_report_ids: list[str] = field(default_factory=list)
    secondary_report_ids: list[str] = field(default_factory=list)
    spend_usd: float = 0.0  # spend of deliveries with a confirmed outcome
    total_spend_usd: float = 0.0  # spend of every delivery in the pool
    qualifying_outcomes: int | None = None
    pending_outcome_deliveries: int = 0
    missing_outcome_deliveries: int = 0
    primary_status: str = "unavailable"  # confirmed | pending | unavailable
    cost_per_outcome: float | None = None
    outcomes_per_usd: float | None = None
    numerator: int | None = None
    denominator: int | None = None
    secondary_value: float | None = None
    secondary_status: str = "unavailable"  # confirmed | pending | unavailable
    meets_limit: bool | None = None
    pending_secondary_deliveries: int = 0
    secondary_window_days: int | None = None

    @property
    def partial(self) -> bool:
        """Some, but not all, deliveries in the pool have a confirmed outcome."""
        return self.primary_status == "confirmed" and (
            self.pending_outcome_deliveries > 0 or self.missing_outcome_deliveries > 0
        )

    def net_value(self, value_per_unit: float | None, incentive: float | None = None) -> float | None:
        if value_per_unit is None or self.primary_status != "confirmed":
            return None
        n = self.qualifying_outcomes or 0
        return round2(value_per_unit * n - self.spend_usd - (incentive or 0.0) * n)

    def primary_value(
        self, objective: str, value_per_unit: float | None, incentive: float | None
    ) -> float | int | None:
        if self.primary_status != "confirmed":
            return None
        if objective == "cost_per_outcome":
            return self.cost_per_outcome
        if objective == "net_value":
            return self.net_value(value_per_unit, incentive)
        return self.qualifying_outcomes

    def to_decision_metric(self, req: Request, value_per_unit: float | None = None) -> dict:
        """Entry shaped like sample_output.csv decision_metrics_json."""
        value_per_unit = req.outcome_value_usd if value_per_unit is None else value_per_unit
        pv = self.primary_value(req.objective, value_per_unit, req.incentive_cost_usd)
        p_status = self.primary_status
        if pv is None and p_status == "confirmed":
            p_status = "unavailable"
        return {
            "ad_variant_id": self.ad_id,
            "scope": {"scope_id": self.scope_id},
            "spend_usd": round2(
                self.spend_usd if self.primary_status == "confirmed" else self.total_spend_usd
            ),
            "qualifying_outcomes": self.qualifying_outcomes,
            "primary": {
                "name": req.objective,
                "unit": PRIMARY_UNITS.get(req.objective, "USD"),
                "value": pv,
                "status": p_status,
            },
            "secondary": {
                "name": req.secondary_metric,
                "unit": "percent",
                "value": self.secondary_value,
                **(
                    {"numerator": self.numerator, "denominator": self.denominator}
                    if self.secondary_value is not None
                    else {}
                ),
                "status": self.secondary_status,
                "limit": req.secondary_limit_pct,
                "operator": req.secondary_operator,
                "meets_limit": self.meets_limit,
            },
        }


def pool_deliveries(
    store: DataStore,
    req: Request,
    ad_id: str,
    scope_id: str,
    deliveries: list[dict],
    as_of: str | None = None,
) -> PairMetrics:
    """Pool the given deliveries (already filtered to one ad/scope or one A/B arm)."""
    as_of = as_of or req.as_of
    pm = PairMetrics(ad_id=ad_id, scope_id=scope_id)
    n = 0
    num = den = 0
    sec_pending = sec_missing = 0
    for d in deliveries:
        pm.delivery_ids.append(d["delivery_id"])
        pm.total_spend_usd += d["spend_usd"]
        o = store.outcome(d["delivery_id"], req.success_event, as_of)
        if o.report_id:
            pm.outcome_report_ids.append(o.report_id)
        if o.status == "pending":
            pm.pending_outcome_deliveries += 1
            continue
        if o.status == "missing":
            pm.missing_outcome_deliveries += 1
            continue
        pm.used_delivery_ids.append(d["delivery_id"])
        pm.spend_usd += d["spend_usd"]
        n += o.count
        s = store.secondary(d["delivery_id"], req.secondary_metric, as_of)
        if s.report_id:
            pm.secondary_report_ids.append(s.report_id)
        if s.status == "confirmed":
            num += s.numerator
            den += s.denominator
            pm.secondary_window_days = s.window_days
        elif s.status == "pending":
            sec_pending += 1
            pm.secondary_window_days = pm.secondary_window_days or s.window_days
        else:
            sec_missing += 1
    pm.pending_secondary_deliveries = sec_pending + sec_missing

    if pm.used_delivery_ids:
        pm.qualifying_outcomes = n
        pm.primary_status = "confirmed"
        if n > 0 and pm.spend_usd > 0:
            pm.cost_per_outcome = round2(pm.spend_usd / n)
            pm.outcomes_per_usd = n / pm.spend_usd
    elif pm.pending_outcome_deliveries:
        pm.primary_status = "pending"
    # secondary
    if pm.used_delivery_ids:
        if sec_pending:
            pm.secondary_status = "pending"
        elif sec_missing:
            pm.secondary_status = "unavailable"
        elif den == 0:
            pm.secondary_status = "unavailable"
        else:
            pm.secondary_status = "confirmed"
            pm.numerator, pm.denominator = num, den
            pm.secondary_value = round2(100 * num / den)
            pm.meets_limit = meets(num, den, req.secondary_operator, req.secondary_limit_pct)
        if pm.secondary_status != "confirmed" and (num or den):
            pm.numerator, pm.denominator = num, den  # partial counts, informational only
    return pm


def pair_metrics(
    store: DataStore, req: Request, ad_id: str, scope_id: str, as_of: str | None = None
) -> PairMetrics:
    ds = store.deliveries_for_pair(scope_id, ad_id)
    return pool_deliveries(store, req, ad_id, scope_id, ds, as_of)


def all_pair_metrics(
    store: DataStore, req: Request, as_of: str | None = None, eligible_only: bool = True
) -> list[PairMetrics]:
    """Every (ad, scope) pair with at least one delivery in the case's scopes."""
    out: list[PairMetrics] = []
    for scope in store.scopes_for_case(req.case_id, eligible_only=eligible_only):
        ads = sorted({d["ad_id"] for d in store.deliveries_for_scope(scope["scope_id"])}, key=_ad_key)
        for ad_id in ads:
            out.append(pair_metrics(store, req, ad_id, scope["scope_id"], as_of))
    return out


def _ad_key(ad_id: str) -> int:
    try:
        return int(ad_id.split("_")[-1])
    except ValueError:
        return 0
