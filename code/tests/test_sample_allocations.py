import json

import pytest

from agent.metrics import all_pair_metrics
from agent.optimizer import Overrides, allocate


def _alloc_set(items, key_ad, key_scope, key_amt):
    return sorted((a[key_ad], a[key_scope], float(a[key_amt])) for a in items)


def test_sample_allocations_match_all_37(store):
    assert len(store.sample_requests) == 37
    for req in store.sample_requests:
        res = allocate(store, req, overrides=Overrides())
        exp = store.sample_output[req.case_id]
        expected = sorted(
            (a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"]))
            for a in json.loads(exp["allocations_json"])
        )
        got = _alloc_set(res.allocations, "ad_id", "scope_id", "amount")
        assert got == expected, req.case_id
        assert res.unallocated == pytest.approx(float(exp["unallocated_budget_usd"]), abs=0.01), req.case_id


def test_sample_decision_metrics_match(store):
    for req in store.sample_requests:
        mine = {(m.ad_id, m.scope_id): m.to_decision_metric(req) for m in all_pair_metrics(store, req)}
        for e in json.loads(store.sample_output[req.case_id]["decision_metrics_json"]):
            m = mine[(e["ad_variant_id"], e["scope"]["scope_id"])]
            for field in ("spend_usd", "qualifying_outcomes"):
                if field in e:
                    assert m[field] == e[field], (req.case_id, field)
            for part in ("primary", "secondary"):
                for k, v in e[part].items():
                    assert m[part][k] == v, (req.case_id, part, k)


def test_case_01_and_02_metrics(store):
    req = store.request("case_01")
    m = {(p.ad_id, p.scope_id): p for p in all_pair_metrics(store, req)}
    assert m[("ad_13", "scope_110")].cost_per_outcome == 6.0
    assert m[("ad_13", "scope_110")].secondary_value == 12.0
    assert m[("ad_13", "scope_110")].meets_limit is False
    assert m[("ad_12", "scope_110")].secondary_value == 4.0
    assert m[("ad_12", "scope_29")].secondary_status == "pending"
    assert m[("ad_12", "scope_29")].meets_limit is None

    req = store.request("case_02")
    m = {(p.ad_id, p.scope_id): p for p in all_pair_metrics(store, req)}
    p = m[("ad_01", "scope_40")]
    assert (p.spend_usd, p.qualifying_outcomes, p.cost_per_outcome, p.secondary_value) == (
        62.0,
        13,
        4.77,
        7.14,
    )
    assert m[("ad_05", "scope_40")].meets_limit is False
    assert m[("ad_02", "scope_40")].secondary_status == "pending"


def test_overrides_exclude_and_cap(store):
    req = store.request("case_01")
    base = allocate(store, req)
    assert base.allocations
    first = base.allocations[0]
    res = allocate(store, req, overrides=Overrides(excluded_pairs={(first["ad_id"], first["scope_id"])}))
    assert all((a["ad_id"], a["scope_id"]) != (first["ad_id"], first["scope_id"]) for a in res.allocations)
    res = allocate(store, req, overrides=Overrides(extra_caps={(first["ad_id"], first["scope_id"]): 10}))
    amt = [
        a["amount"]
        for a in res.allocations
        if (a["ad_id"], a["scope_id"]) == (first["ad_id"], first["scope_id"])
    ]
    assert amt == [10]
    assert any(s["action"] == "funded" for s in res.steps)
