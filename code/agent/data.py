"""DataStore: loads the CSVs, campaign briefs and SQLite tables; cutoff-aware accessors.

Every accessor that depends on time takes ``as_of`` (an ISO date string). A record is
visible iff ``reported_on <= as_of``. ISO dates compare correctly as strings.
"""

from __future__ import annotations

import csv
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import DATASET_DIR, REPO_ROOT  # noqa: F401 - REPO_ROOT is re-exported for callers

DEFAULT_DATASET = DATASET_DIR

_BRIEF_ID_RE = re.compile(r"Campaign ID\W*`(campaign_\d+)`")


def _num(text: str | None) -> float | None:
    if text is None or str(text).strip() == "":
        return None
    return float(text)


@dataclass(frozen=True)
class Request:
    case_id: str
    campaign_id: str
    question: str
    as_of: str
    decision_deadline: str
    budget_usd: float
    objective: str
    success_event: str
    outcome_value_usd: float | None
    incentive_cost_usd: float | None
    secondary_metric: str
    secondary_operator: str
    secondary_limit_pct: float

    @classmethod
    def from_row(cls, row: dict[str, str]) -> Request:
        return cls(
            case_id=row["case_id"],
            campaign_id=row["campaign_id"],
            question=row["question"],
            as_of=row["as_of"],
            decision_deadline=row["decision_deadline"],
            budget_usd=float(row["budget_usd"]),
            objective=row["objective"],
            success_event=row["success_event"],
            outcome_value_usd=_num(row.get("outcome_value_usd")),
            incentive_cost_usd=_num(row.get("incentive_cost_usd")),
            secondary_metric=row["secondary_metric"],
            secondary_operator=row["secondary_operator"],
            secondary_limit_pct=float(row["secondary_limit_pct"]),
        )


@dataclass(frozen=True)
class ReportView:
    """Latest visible report for a (delivery, event/metric)."""

    status: str  # confirmed | pending | missing
    report_id: str | None = None
    count: int | None = None  # outcome count
    numerator: int | None = None
    denominator: int | None = None
    window_days: int | None = None
    reported_on: str | None = None
    settles_on: str | None = None


@dataclass(frozen=True)
class AdLimitView:
    limit_id: str
    scope_id: str
    ad_id: str
    max_spend_usd: float | None
    remaining_capacity: int | None
    effective_on: str
    reported_on: str
    reason: str
    future_effective: bool  # effective_on > as_of (visible but not yet in force)


@dataclass
class _Tables:
    scopes: dict[str, dict] = field(default_factory=dict)
    deliveries: dict[str, dict] = field(default_factory=dict)
    ads: dict[str, dict] = field(default_factory=dict)


def _idnum(value: str) -> int:
    m = re.search(r"(\d+)$", value)
    return int(m.group(1)) if m else 0


class DataStore:
    def __init__(self, dataset_dir: Path | str | None = None):
        self.dir = Path(dataset_dir) if dataset_dir else DEFAULT_DATASET
        self._load_csvs()
        self._load_briefs()
        self._load_sqlite()

    # ---- loading -------------------------------------------------------------------
    def _read_csv(self, name: str) -> list[dict[str, str]]:
        with open(self.dir / name, encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))

    def _load_csvs(self) -> None:
        self.requests = [Request.from_row(r) for r in self._read_csv("marketing_requests.csv")]
        self.sample_requests = [Request.from_row(r) for r in self._read_csv("sample_marketing_requests.csv")]
        self.sample_output = {r["case_id"]: r for r in self._read_csv("sample_output.csv")}
        self._requests_by_id = {r.case_id: r for r in self.requests + self.sample_requests}

    def _load_briefs(self) -> None:
        self.briefs: dict[str, str] = {}
        for path in sorted((self.dir / "campaign_briefs").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            m = _BRIEF_ID_RE.search(text)
            if m:
                self.briefs[m.group(1)] = text

    def _query(self, db: str, sql: str) -> list[dict[str, Any]]:
        uri = f"file:{(self.dir / (db + '.sqlite')).as_posix()}?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        try:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute(sql)]
        finally:
            con.close()

    def _load_sqlite(self) -> None:
        q = self._query
        self.scopes = {r["scope_id"]: r for r in q("case_scopes", "select * from case_scopes")}
        self.ads = {r["ad_id"]: r for r in q("ads", "select * from ads")}
        self.deliveries = {r["delivery_id"]: r for r in q("delivery_report", "select * from delivery_report")}
        self._deliveries_by_scope: dict[str, list[dict]] = {}
        for d in self.deliveries.values():
            self._deliveries_by_scope.setdefault(d["scope_id"], []).append(d)
        for lst in self._deliveries_by_scope.values():
            lst.sort(key=lambda d: _idnum(d["delivery_id"]))

        self.outcome_reports = {
            r["report_id"]: r for r in q("outcome_reports", "select * from outcome_reports")
        }
        self._outcomes: dict[tuple[str, str], list[dict]] = {}
        for r in self.outcome_reports.values():
            self._outcomes.setdefault((r["delivery_id"], r["event"]), []).append(r)

        self.secondary_reports = {
            r["report_id"]: r for r in q("secondary_reports", "select * from secondary_reports")
        }
        self._secondaries: dict[tuple[str, str], list[dict]] = {}
        for r in self.secondary_reports.values():
            self._secondaries.setdefault((r["delivery_id"], r["metric"]), []).append(r)

        self.ad_limit_rows = {r["limit_id"]: r for r in q("ad_limits", "select * from ad_limits")}
        self._limits: dict[tuple[str, str], list[dict]] = {}
        for r in self.ad_limit_rows.values():
            self._limits.setdefault((r["scope_id"], r["ad_id"]), []).append(r)

        self.ab_rows = q("ab_tests", "select * from ab_tests")
        self._ab_by_comparison: dict[str, list[dict]] = {}
        self._ab_by_delivery: dict[str, list[dict]] = {}
        for r in self.ab_rows:
            self._ab_by_comparison.setdefault(r["comparison_id"], []).append(r)
            self._ab_by_delivery.setdefault(r["delivery_id"], []).append(r)

        self.video_segments_by_id = {
            r["segment_report_id"]: r
            for r in q("video_segment_metrics", "select * from video_segment_metrics")
        }
        self._segments: dict[str, list[dict]] = {}
        for r in self.video_segments_by_id.values():
            self._segments.setdefault(r["delivery_id"], []).append(r)
        for lst in self._segments.values():
            lst.sort(key=lambda r: r["segment_start_ms"])

    # ---- requests / briefs ---------------------------------------------------------
    def request(self, case_id: str) -> Request:
        return self._requests_by_id[case_id]

    def brief(self, campaign_id: str) -> str | None:
        return self.briefs.get(campaign_id)

    # ---- scopes --------------------------------------------------------------------
    def scopes_for_case(self, case_id: str, eligible_only: bool = False) -> list[dict]:
        out = [s for s in self.scopes.values() if s["case_id"] == case_id]
        if eligible_only:
            out = [s for s in out if s["eligible"] == 1]
        return sorted(out, key=lambda s: _idnum(s["scope_id"]))

    def peer_scopes(self) -> list[dict]:
        return sorted(
            (s for s in self.scopes.values() if s["case_id"] is None), key=lambda s: _idnum(s["scope_id"])
        )

    def scope(self, scope_id: str) -> dict | None:
        return self.scopes.get(scope_id)

    # ---- ads -----------------------------------------------------------------------
    def ad(self, ad_id: str) -> dict | None:
        return self.ads.get(ad_id)

    def ads_for_campaign(self, campaign_id: str, source: str | None = None) -> list[dict]:
        """source: 'campaign' (the client's own ads), 'peer' (benchmark ads) or None for both."""
        out = [a for a in self.ads.values() if a["campaign_id"] == campaign_id]
        if source:
            out = [a for a in out if a["ad_source"] == source]
        return sorted(out, key=lambda a: _idnum(a["ad_id"]))

    # ---- deliveries ----------------------------------------------------------------
    def deliveries_for_scope(self, scope_id: str, as_of: str | None = None) -> list[dict]:
        ds = self._deliveries_by_scope.get(scope_id, [])
        if as_of is not None:
            ds = [d for d in ds if d["delivery_date"] <= as_of]
        return list(ds)

    def deliveries_for_pair(self, scope_id: str, ad_id: str, as_of: str | None = None) -> list[dict]:
        return [d for d in self.deliveries_for_scope(scope_id, as_of) if d["ad_id"] == ad_id]

    # ---- reports (latest visible) --------------------------------------------------
    def outcome(self, delivery_id: str, event: str, as_of: str) -> ReportView:
        rows = [r for r in self._outcomes.get((delivery_id, event), []) if r["reported_on"] <= as_of]
        if not rows:
            return ReportView("missing")
        r = max(rows, key=lambda r: (r["reported_on"], _idnum(r["report_id"])))
        if r["count"] is None:
            return ReportView(
                "pending", r["report_id"], None, reported_on=r["reported_on"], settles_on=r["settles_on"]
            )
        return ReportView("confirmed", r["report_id"], r["count"], reported_on=r["reported_on"])

    def secondary(self, delivery_id: str, metric: str, as_of: str) -> ReportView:
        rows = [r for r in self._secondaries.get((delivery_id, metric), []) if r["reported_on"] <= as_of]
        if not rows:
            return ReportView("missing")
        r = max(rows, key=lambda r: (r["reported_on"], _idnum(r["report_id"])))
        common = dict(
            report_id=r["report_id"],
            window_days=r["window_days"],
            reported_on=r["reported_on"],
            settles_on=r["settles_on"],
        )
        if r["numerator"] is None:
            return ReportView("pending", **common)
        return ReportView("confirmed", numerator=r["numerator"], denominator=r["denominator"], **common)

    # ---- ad limits -----------------------------------------------------------------
    def visible_ad_limits(self, scope_id: str, ad_id: str, as_of: str) -> list[AdLimitView]:
        rows = [r for r in self._limits.get((scope_id, ad_id), []) if r["reported_on"] <= as_of]
        rows.sort(key=lambda r: (r["reported_on"], _idnum(r["limit_id"])))
        return [
            AdLimitView(
                r["limit_id"],
                r["scope_id"],
                r["ad_id"],
                r["max_spend_usd"],
                r["remaining_capacity"],
                r["effective_on"],
                r["reported_on"],
                r["reason"],
                r["effective_on"] > as_of,
            )
            for r in rows
        ]

    def ad_limit(self, scope_id: str, ad_id: str, as_of: str) -> AdLimitView | None:
        """Latest visible limit; ``future_effective`` is set (not applied) when effective_on > as_of."""
        rows = self.visible_ad_limits(scope_id, ad_id, as_of)
        return rows[-1] if rows else None

    # ---- A/B tests -----------------------------------------------------------------
    def ab_rows_for_delivery(self, delivery_id: str) -> list[dict]:
        return list(self._ab_by_delivery.get(delivery_id, []))

    def ab_comparison(self, comparison_id: str) -> list[dict]:
        return list(self._ab_by_comparison.get(comparison_id, []))

    def comparison_ids_for_scopes(self, scope_ids: set[str]) -> list[str]:
        out = set()
        for cid, rows in self._ab_by_comparison.items():
            if any(
                self.deliveries[r["delivery_id"]]["scope_id"] in scope_ids
                for r in rows
                if r["delivery_id"] in self.deliveries
            ):
                out.add(cid)
        return sorted(out, key=_idnum)

    def comparison_visible(self, comparison_id: str, as_of: str) -> bool:
        rows = self._ab_by_comparison.get(comparison_id, [])
        return bool(rows) and all(r["reported_on"] <= as_of for r in rows)

    # ---- video segments ------------------------------------------------------------
    def video_segments(self, delivery_id: str, as_of: str | None = None) -> list[dict]:
        segs = self._segments.get(delivery_id, [])
        if as_of is not None:
            segs = [s for s in segs if s["reported_on"] <= as_of]
        return list(segs)

    # ---- source id resolution (for the validator) ----------------------------------
    def resolve_source(self, source_id: str) -> tuple[str, str | None] | None:
        """Return (kind, visible_from_date) or None if the id does not exist."""
        if source_id in self._requests_by_id:
            return ("case", None)
        if source_id in self.scopes:
            return ("scope", None)
        if source_id in self.deliveries:
            return ("delivery", self.deliveries[source_id]["delivery_date"])
        if source_id in self.outcome_reports:
            return ("outcome-report", self.outcome_reports[source_id]["reported_on"])
        if source_id in self.secondary_reports:
            return ("secondary-report", self.secondary_reports[source_id]["reported_on"])
        if source_id in self.ad_limit_rows:
            return ("ad-limit", self.ad_limit_rows[source_id]["reported_on"])
        if source_id in self._ab_by_comparison:
            return ("ab-test", max(r["reported_on"] for r in self._ab_by_comparison[source_id]))
        if source_id in self.video_segments_by_id:
            return ("video-segment", self.video_segments_by_id[source_id]["reported_on"])
        if source_id in self.ads:
            return ("ad", None)
        return None
