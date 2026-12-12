import sqlite3

from agent.data import DataStore


def test_report_after_cutoff_is_ignored_and_pending_detected(store):
    # outcome-report_02 (delivery_01) was reported on 2026-05-29
    ev = "first_fulfilled_attributed_app_order"
    assert store.outcome("delivery_01", ev, "2026-05-28").status == "missing"
    v = store.outcome("delivery_01", ev, "2026-05-29")
    assert (v.status, v.count, v.report_id) == ("confirmed", 12, "outcome-report_02")
    # secondary for delivery_01 appears on 2026-06-03
    assert store.secondary("delivery_01", "seven_day_uninstall_rate", "2026-06-02").status == "missing"
    assert store.secondary("delivery_01", "seven_day_uninstall_rate", "2026-06-03").numerator == 3


def test_pending_secondary_detected(store):
    # case_01: Seattle text (delivery_04) secondary is pending at 2026-06-05
    s = store.secondary("delivery_04", "seven_day_uninstall_rate", "2026-06-05")
    assert s.status == "pending" and s.numerator is None and s.settles_on == "2026-06-08"


def test_latest_visible_report_wins(tmp_path):
    store = DataStore()
    con = sqlite3.connect(store.dir / "outcome_reports.sqlite")
    multi = con.execute(
        "select delivery_id, event from outcome_reports group by 1,2 having count(*)>1 limit 1"
    ).fetchone()
    con.close()
    if multi is None:
        return
    rows = sorted(
        (r for r in store.outcome_reports.values() if (r["delivery_id"], r["event"]) == tuple(multi)),
        key=lambda r: r["reported_on"],
    )
    early, late = rows[0], rows[-1]
    assert store.outcome(multi[0], multi[1], early["reported_on"]).report_id == early["report_id"]
    assert store.outcome(multi[0], multi[1], late["reported_on"]).report_id == late["report_id"]


def test_future_effective_limit_flagged(store):
    # ad-limit_139: reported 2026-10-07, effective 2026-10-11
    lim = store.ad_limit("scope_674", "ad_135", "2026-10-08")
    assert lim is not None and lim.future_effective is True
    assert lim.effective_on == "2026-10-11"
    assert store.ad_limit("scope_674", "ad_135", "2026-10-11").future_effective is False
    assert store.visible_ad_limits("scope_674", "ad_135", "2026-01-01") == []


def test_briefs_and_scopes(store):
    assert len(store.briefs) == 30
    assert "campaign_03" in store.briefs
    assert store.peer_scopes() and all(s["case_id"] is None for s in store.peer_scopes())
    assert {s["scope_id"] for s in store.scopes_for_case("case_01", eligible_only=True)} == {
        "scope_110",
        "scope_29",
    }
