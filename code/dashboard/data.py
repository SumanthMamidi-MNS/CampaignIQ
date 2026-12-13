"""Loading and aggregation for the read-only dashboard. Standard library plus the agent's own DataStore.

Everything is read once at construction and kept in memory. A missing source never raises: the matching
section of a response is ``None`` and a note is added under ``missing``.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.config import DATASET_DIR, REPO_ROOT  # noqa: E402

TRAP_KEYS = (
    "played_window",
    "refill_excluded",
    "conditional_met",
    "conditional_not_met",
    "record_pricing",
    "future_limits_skipped",
)
_H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.M)
_PER_ARM_RE = re.compile(r'"per_arm_usd": ([\d.]+)')
_JSON_COLS = {
    "allocations": "allocations_json",
    "decision_metrics": "decision_metrics_json",
    "creative_recommendations": "creative_recommendations_json",
    "comparisons": "comparisons_json",
    "evidence_refs": "evidence_refs_json",
}


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _read_csv(path: Path) -> list[dict] | None:
    try:
        with open(path, encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))
    except OSError:
        return None


def _idnum(value: str) -> int:
    m = re.search(r"(\d+)$", value or "")
    return int(m.group(1)) if m else 0


def parse_plan(row: dict) -> dict:
    """One output.csv row -> the plan dict (JSON columns decoded; a bad cell becomes an empty list)."""
    plan: dict = {}
    for key, col in _JSON_COLS.items():
        try:
            plan[key] = json.loads(row.get(col) or "[]")
        except json.JSONDecodeError:
            plan[key] = []
    try:
        plan["unallocated_budget_usd"] = float(row.get("unallocated_budget_usd") or 0)
    except ValueError:
        plan["unallocated_budget_usd"] = 0.0
    plan["rationale"] = row.get("rationale", "")
    return {
        "allocations": plan["allocations"],
        "unallocated_budget_usd": plan["unallocated_budget_usd"],
        "decision_metrics": plan["decision_metrics"],
        "creative_recommendations": plan["creative_recommendations"],
        "comparisons": plan["comparisons"],
        "evidence_refs": plan["evidence_refs"],
        "rationale": plan["rationale"],
    }


def trace_tags(trace: dict | None) -> set[str]:
    """Trap tags that can be read off the agent trace (see API.md)."""
    tags: set[str] = set()
    for s in (trace or {}).get("steps") or []:
        name, out = s.get("name"), s.get("output_summary") or ""
        if name == "assignment_issue":
            tags.add("refill_excluded")
        elif name == "conditional_test":
            if out.startswith("met=True"):
                tags.add("conditional_met")
            elif out.startswith("met=False"):
                tags.add("conditional_not_met")
    return tags


class DashboardData:
    def __init__(
        self,
        output_path: Path | str | None = None,
        dataset_dir: Path | str | None = None,
        traces_dir: Path | str | None = None,
        evaluation_path: Path | str | None = None,
        sample_run_path: Path | str | None = None,
    ):
        self.dataset_dir = Path(dataset_dir) if dataset_dir else DATASET_DIR
        self.output_path = Path(output_path) if output_path else REPO_ROOT / "output.csv"
        self.traces_dir = Path(traces_dir) if traces_dir else CODE_DIR / "traces" / "scored"
        self.evaluation_path = Path(evaluation_path) if evaluation_path else CODE_DIR / "evaluation" / "evaluation.json"
        self.sample_run_path = Path(sample_run_path) if sample_run_path else CODE_DIR / "artifacts" / "sample_run_llm.csv"
        self.missing: dict[str, str] = {}
        self._load()
        self._build_cases()

    # ---- loading -----------------------------------------------------------------------
    def _note(self, source: str, why: str) -> None:
        self.missing[source] = why

    def _load(self) -> None:
        # requests (request-file order) and the DataStore (briefs, scopes, limits)
        self.store = None
        reqs = _read_csv(self.dataset_dir / "marketing_requests.csv")
        if reqs is None:
            self._note("requests", f"{self.dataset_dir / 'marketing_requests.csv'} not found")
            reqs = []
        self.requests: list[dict] = reqs
        try:
            from agent.data import DataStore

            self.store = DataStore(self.dataset_dir)
        except Exception as exc:  # noqa: BLE001 - dataset missing/corrupt must not kill the dashboard
            self._note("dataset", f"DataStore could not load ({type(exc).__name__}: {exc})")

        # plans
        rows = _read_csv(self.output_path)
        if rows is None:
            self._note("output", f"{self.output_path} not found")
        self.plans: dict[str, dict] | None = {r["case_id"]: parse_plan(r) for r in rows} if rows is not None else None

        # traces
        self.traces: dict[str, dict] = {}
        self.manifest: dict | None = None
        if self.traces_dir.is_dir():
            for p in sorted(self.traces_dir.glob("*.json")):
                d = _read_json(p)
                if not isinstance(d, dict):
                    continue
                if p.name == "run_manifest.json":
                    self.manifest = d
                else:
                    self.traces[d.get("case_id") or p.stem] = d
        if not self.traces:
            self._note("traces", f"no traces in {self.traces_dir}")
        if self.manifest is None:
            self._note("manifest", f"{self.traces_dir / 'run_manifest.json'} not found")

        # evaluation.json
        self.evaluation = _read_json(self.evaluation_path) if self.evaluation_path.is_file() else None
        if not isinstance(self.evaluation, dict):
            self.evaluation = None
            self._note("evaluation", f"{self.evaluation_path} not found (run python code/evaluation/main.py)")

        # samples
        self.sample_expected = _read_csv(self.dataset_dir / "sample_output.csv")
        self.sample_got = _read_csv(self.sample_run_path)
        if self.sample_expected is None:
            self._note("sample_expected", f"{self.dataset_dir / 'sample_output.csv'} not found")
        if self.sample_got is None:
            self._note("sample_run", f"{self.sample_run_path} not found")

    # ---- per-case derived data ---------------------------------------------------------
    def _brief_info(self, campaign_id: str) -> dict:
        text = self.store.brief(campaign_id) if self.store else None
        brand = title = None
        if text:
            m = _H1_RE.search(text)
            if m:
                head = m.group(1)
                brand, _, rest = head.partition("·")
                brand, title = brand.strip(), (rest.strip() or None)
                if not rest:
                    brand, title = None, head
        if brand is None and self.store:
            ads = self.store.ads_for_campaign(campaign_id)
            brand = ads[0]["brand"] if ads else None
        return {"campaign_id": campaign_id, "brand": brand, "title": title, "text": text}

    def _future_limit_cases(self) -> set[str]:
        """Cases with an ad limit that is visible at as_of but not yet in force (effective_on > as_of)."""
        if not self.store:
            return set()
        by_scope: dict[str, list[dict]] = {}
        for r in self.store.ad_limit_rows.values():
            by_scope.setdefault(r["scope_id"], []).append(r)
        out = set()
        for req in self.requests:
            for sc in self.store.scopes_for_case(req["case_id"]):
                if any(r["reported_on"] <= req["as_of"] < r["effective_on"] for r in by_scope.get(sc["scope_id"], [])):
                    out.add(req["case_id"])
                    break
        return out

    def _partial_play_cases(self) -> set[str]:
        """Cases with a delivery that played only part of its original video: the visible segment window
        (min start .. max end, reported_on <= as_of) starts after 0 or ends >1 s before the catalogued duration."""
        if not self.store:
            return set()
        from agent.playback import catalog_video, played_window

        durations: dict[str, float | None] = {}
        out = set()
        for req in self.requests:
            for sc in self.store.scopes_for_case(req["case_id"]):
                for d in self.store.deliveries_for_scope(sc["scope_id"], req["as_of"]):
                    win = played_window(self.store.video_segments(d["delivery_id"], req["as_of"]))
                    if not win:
                        continue
                    if d["ad_id"] not in durations:
                        try:
                            v = catalog_video(self.store.ad(d["ad_id"]))
                        except Exception:  # noqa: BLE001 - catalog is optional
                            v = None
                        durations[d["ad_id"]] = (v or {}).get("duration_s")
                    dur = durations[d["ad_id"]]
                    if win["start_s"] > 0 or (dur and win["end_s"] < dur - 1.0):
                        out.add(req["case_id"])
        return out

    def _record_priced(self, req: dict, trace: dict | None) -> bool:
        """Test price quoted by a record: estimate_test_cost ran, its per-arm price is absent from the question
        but appears in an ad-limit note visible at as_of for one of the case's scopes."""
        if not self.store or not trace:
            return False
        for s in trace.get("steps") or []:
            if s.get("name") != "estimate_test_cost":
                continue
            m = _PER_ARM_RE.search(s.get("input_summary") or "")
            if not m or float(m.group(1)) <= 0:
                continue
            pat = re.compile(r"\$" + re.escape(f"{float(m.group(1)):g}") + r"(?!\d)")
            if pat.search(req.get("question") or ""):
                return False
            scopes = {sc["scope_id"] for sc in self.store.scopes_for_case(req["case_id"])}
            return any(
                pat.search(r["reason"] or "") and r["reported_on"] <= req["as_of"]
                for r in self.store.ad_limit_rows.values()
                if r["scope_id"] in scopes
            )
        return False

    def _build_cases(self) -> None:
        future = self._future_limit_cases()
        partial = self._partial_play_cases()
        self.briefs: dict[str, dict] = {}
        self.tags: dict[str, list[str]] = {}
        self.rows: list[dict] = []
        eval_cases = (self.evaluation or {}).get("cases") or {}
        for req in self.requests:
            cid, camp = req["case_id"], req["campaign_id"]
            if camp not in self.briefs:
                self.briefs[camp] = self._brief_info(camp)
            plan = (self.plans or {}).get(cid)
            tr = self.traces.get(cid)
            tags = trace_tags(tr)
            if self._record_priced(req, tr):
                tags.add("record_pricing")
            if cid in partial:
                tags.add("played_window")
            if cid in future:
                tags.add("future_limits_skipped")
            tag_list = [k for k in TRAP_KEYS if k in tags]
            self.tags[cid] = tag_list
            ev = eval_cases.get(cid) or {}
            models = []
            for s in (tr or {}).get("steps") or []:
                if s.get("type") == "llm" and s.get("model") and s["model"] not in models:
                    models.append(s["model"])
            budget = float(req["budget_usd"] or 0)
            allocs = plan["allocations"] if plan else None
            allocated = round(sum(float(a.get("allocation_usd") or 0) for a in allocs), 2) if allocs is not None else None
            comps = plan["comparisons"] if plan else []
            q = " ".join((req.get("question") or "").split())
            self.rows.append(
                {
                    "case_id": cid,
                    "campaign_id": camp,
                    "brand": self.briefs[camp]["brand"],
                    "objective": req.get("objective"),
                    "budget_usd": budget,
                    "allocated_usd": allocated,
                    "unallocated_usd": plan["unallocated_budget_usd"] if plan else None,
                    "n_allocations": len(allocs) if allocs is not None else None,
                    "verdict": ev.get("verdict"),
                    "reason": ev.get("reason"),
                    "has_proposed_test": any(c.get("status") == "proposed" for c in comps),
                    "has_analyzed_test": any(c.get("status") == "analyzed" for c in comps),
                    "has_creative": bool(plan and plan["creative_recommendations"]),
                    "n_overrides": len((tr or {}).get("overrides_applied") or {}),
                    "models": models,
                    "tags": tag_list,
                    "question_short": q if len(q) <= 160 else q[:159].rstrip() + "…",
                }
            )
        self._by_id = {r["case_id"]: r for r in self.rows}
        self._req_by_id = {r["case_id"]: r for r in self.requests}

    # ---- endpoints ---------------------------------------------------------------------
    def health(self) -> dict:
        names = {
            "requests": "requests",
            "dataset": "dataset",
            "output": "output",
            "traces": "traces",
            "manifest": "manifest",
            "evaluation": "evaluation",
            "sample_expected": "sample_expected",
            "sample_run": "sample_run",
        }
        return {"ok": True, "sources": {n: ("missing" if k in self.missing else "ok") for n, k in names.items()}}

    def summary(self) -> dict:
        ev = self.evaluation
        rows = self.rows
        m = self.manifest
        run = (
            {k: m.get(k) for k in ("run_id", "started_at", "finished_at", "git_commit", "models", "prompts")} if m else None
        )
        if run is not None:
            # Configured models (manifest) can differ from the models that actually served calls
            # (free-tier quotas move the run along the fallback pool); report the actual ones too.
            per_model = ((ev or {}).get("usage") or {}).get("per_model") or []
            run["models_used"] = [
                x["model"] for x in sorted(per_model, key=lambda x: -(x.get("calls") or 0)) if x.get("calls")
            ]
            run["git_commit_in_history"] = _commit_exists(run.get("git_commit"))
        if ev:
            counts = ev["counts"]
        else:
            counts = {"cases": len(rows), "PASS": None, "WARN": None, "FAIL": None}
        budget = None
        outputs = None
        if self.plans is not None:
            budget = {
                "total_usd": round(sum(r["budget_usd"] for r in rows), 2),
                "allocated_usd": round(sum(r["allocated_usd"] or 0 for r in rows), 2),
                "unallocated_usd": round(sum(r["unallocated_usd"] or 0 for r in rows), 2),
                "cases_with_unallocated": sum(1 for r in rows if (r["unallocated_usd"] or 0) > 0),
            }
            outputs = {
                "with_proposed_test": sum(r["has_proposed_test"] for r in rows),
                "with_analyzed_test": sum(r["has_analyzed_test"] for r in rows),
                "with_creative": sum(r["has_creative"] for r in rows),
                "with_overrides": sum(1 for r in rows if r["n_overrides"] > 0),
            }
        camps: dict[str, dict] = {}
        for r in rows:
            c = camps.setdefault(
                r["campaign_id"],
                {
                    "campaign_id": r["campaign_id"],
                    "brand": r["brand"],
                    "title": self.briefs[r["campaign_id"]]["title"],
                    "cases": 0,
                    "budget_usd": 0.0,
                    "allocated_usd": 0.0,
                    "unallocated_usd": 0.0,
                    "PASS": 0,
                    "WARN": 0,
                    "FAIL": 0,
                },
            )
            c["cases"] += 1
            c["budget_usd"] += r["budget_usd"]
            c["allocated_usd"] += r["allocated_usd"] or 0
            c["unallocated_usd"] += r["unallocated_usd"] or 0
            if r["verdict"] in ("PASS", "WARN", "FAIL"):
                c[r["verdict"]] += 1
        campaigns = sorted(camps.values(), key=lambda c: _idnum(c["campaign_id"]))
        for c in campaigns:
            for k in ("budget_usd", "allocated_usd", "unallocated_usd"):
                c[k] = round(c[k], 2)
        tagc = Counter(t for r in rows for t in r["tags"])
        return {
            "run": run,
            "counts": counts,
            "budget": budget,
            "objectives": dict(sorted(Counter(r["objective"] for r in rows).items())),
            "outputs": outputs,
            "campaigns": campaigns,
            "traps": {k: tagc.get(k, 0) for k in TRAP_KEYS} if self.traces or self.plans is not None else None,
            "check_rates": ev.get("check_rates") if ev else None,
            "sample_scoring": ev.get("sample_scoring") if ev else None,
            "usage": ev.get("usage") if ev else None,
            "usage_note": ev.get("usage_note") if ev else None,
            "missing": dict(self.missing),
        }

    def cases(self) -> dict:
        return {"cases": self.rows, "missing": dict(self.missing)}

    def case(self, case_id: str) -> dict | None:
        req = self._req_by_id.get(case_id)
        if req is None:
            return None
        plan = (self.plans or {}).get(case_id)
        ev = ((self.evaluation or {}).get("cases") or {}).get(case_id)
        tr = self.traces.get(case_id)
        scopes = []
        if self.store:
            for s in self.store.scopes_for_case(case_id):
                scopes.append(
                    {
                        "scope_id": s["scope_id"],
                        "country": s["country"],
                        "region": s["region"],
                        "audience": s["audience"],
                        "channel": s["channel"],
                        "os": s["os"],
                        "language": s["language"],
                        "eligible": bool(s["eligible"]),
                        "max_spend_usd": s["max_spend_usd"],
                    }
                )
        return {
            "case_id": case_id,
            "request": req,
            "brief": self.briefs.get(req["campaign_id"]),
            "plan": plan,
            "evaluation": (
                {"verdict": ev["verdict"], "reason": ev["reason"], "checks": ev["checks"], "judge": ev.get("judge")} if ev else None
            ),
            "trace": (
                {
                    "run_id": tr.get("run_id"),
                    "started_at": tr.get("started_at"),
                    "finished_at": tr.get("finished_at"),
                    "steps": tr.get("steps") or [],
                    "overrides_applied": tr.get("overrides_applied") or {},
                    "overrides_dropped": tr.get("overrides_dropped") or [],
                    "validator_issues": tr.get("validator_issues") or [],
                    "required_outputs": tr.get("required_outputs"),
                    "interpret_needs": tr.get("interpret_needs"),
                }
                if tr
                else None
            ),
            "scopes": scopes if self.store else None,
            "tags": self.tags.get(case_id, []),
            "missing": {k: v for k, v in self.missing.items() if k in ("output", "traces", "evaluation", "dataset")},
        }

    def samples(self) -> dict:
        if self.sample_expected is None or self.sample_got is None:
            return {"rows": None, "missing": {k: v for k, v in self.missing.items() if k.startswith("sample")}}

        def flat(row: dict) -> list[dict]:
            try:
                items = json.loads(row.get("allocations_json") or "[]")
            except json.JSONDecodeError:
                items = []
            out = [
                {
                    "ad_variant_id": a.get("ad_variant_id"),
                    "scope_id": (a.get("scope") or {}).get("scope_id"),
                    "allocation_usd": float(a.get("allocation_usd") or 0),
                }
                for a in items
            ]
            return sorted(out, key=lambda a: (str(a["scope_id"]), str(a["ad_variant_id"])))

        def unalloc(row: dict | None) -> float | None:
            try:
                return float(row["unallocated_budget_usd"]) if row else None
            except (KeyError, ValueError):
                return None

        got = {r["case_id"]: r for r in self.sample_got}
        out = []
        for e in self.sample_expected:
            g = got.get(e["case_id"])
            exp_a = flat(e)
            got_a = flat(g) if g else None
            out.append(
                {
                    "case_id": e["case_id"],
                    "allocation_match": got_a is not None and exp_a == got_a,
                    "expected_allocations": exp_a,
                    "got_allocations": got_a,
                    "expected_unallocated": unalloc(e),
                    "got_unallocated": unalloc(g),
                }
            )
        return {"rows": out, "missing": {}}


def _commit_exists(sha: str | None) -> bool | None:
    """Whether the manifest's commit is still in this repository's history (None if git is unavailable)."""
    if not sha:
        return None
    import subprocess

    try:
        r = subprocess.run(
            ["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=str(REPO_ROOT), capture_output=True, timeout=5
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return r.returncode == 0

