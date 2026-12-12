"""Entry point: python code/main.py [--offline] [--sample] [--cases a,b] [--out PATH]."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent.data import REPO_ROOT, DataStore, Request  # noqa: E402
from agent.pipeline_offline import offline_planner  # noqa: E402
from agent.trace import TRACES_DIR, CaseTrace, load_trace  # noqa: E402
from agent.validator import validate_file, validate_row  # noqa: E402
from agent.writer import write_output  # noqa: E402

Planner = Callable[[DataStore, Request], dict]


def get_planner(offline: bool) -> Planner | None:
    """Offline planner (deterministic). LLM mode is driven by run_llm()."""
    return offline_planner if offline else None


def sample_match(store: DataStore, rows: list[dict]) -> tuple[int, int]:
    ok = 0
    for row in rows:
        exp = store.sample_output.get(row["case_id"])
        if exp is None:
            continue
        e = sorted(
            (a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"]))
            for a in json.loads(exp["allocations_json"])
        )
        g = sorted(
            (a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"]))
            for a in row["allocations"]
        )
        if e == g and abs(float(exp["unallocated_budget_usd"]) - row["unallocated"]) < 0.01:
            ok += 1
    return ok, len(rows)


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=10
        )
        return out.stdout.strip() or None if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


LLM_STAGES = {"interpret", "compose", "plan_case"}


def _degraded(trace: dict | None) -> bool:
    """True when an LLM stage of this case fell back to the deterministic path (e.g. quota exhausted)."""
    return any(s.get("type") == "fallback" and s.get("name") in LLM_STAGES for s in (trace or {}).get("steps", []))


def parse_case_list(spec: str | None) -> set[str]:
    """Case ids from a comma list, or from ``@file`` (one id per line; blank lines and # comments ignored)."""
    if not spec:
        return set()
    if spec.startswith("@"):
        lines = Path(spec[1:]).read_text(encoding="utf-8").splitlines()
        return {ln.split("#")[0].strip() for ln in lines if ln.split("#")[0].strip()}
    return {c.strip() for c in spec.split(",") if c.strip()}


def _resume_row(
    store: DataStore,
    req: Request,
    partial: dict[str, dict],
    tdir: Path,
    redo_fallbacks: bool = False,
    redo: set[str] | None = None,
) -> dict | None:
    if redo and req.case_id in redo:
        return None
    t = load_trace(req.case_id, tdir)
    if redo_fallbacks and _degraded(t):
        return None
    row = (t or {}).get("final_row")
    if row is None:
        row = partial.get(req.case_id)
    if row and not validate_row(store, req, row):
        return row
    return None


def run_llm(args, store: DataStore, requests: list[Request], out: Path) -> tuple[list[dict], int]:
    from agent.config import load_settings
    from agent.llm import LLMClient, LLMConfigError
    from agent.planner import plan_case, prompt_versions

    settings = load_settings()
    if not (settings.has_gemini or settings.has_groq):
        print(
            "No LLM API key found. Set GEMINI_API_KEY (and optionally GROQ_API_KEY) in .env "
            "(see code/.env.example), or run with --offline.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    llm = LLMClient(settings)
    tdir = TRACES_DIR / ("sample" if args.sample else "scored")
    tdir.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(UTC).strftime("run-%Y%m%dT%H%M%SZ")
    started = datetime.now(UTC).isoformat()
    prev_manifest = tdir / "run_manifest.json"
    if args.resume and prev_manifest.is_file():
        # A resumed run continues the previous run: keep its id so usage is reported as one run.
        prev = json.loads(prev_manifest.read_text(encoding="utf-8"))
        if prev.get("n_requests") == len(requests) and prev.get("run_id"):
            run_id, started = prev["run_id"], prev.get("started_at", started)
    elif args.resume:
        # No manifest yet (the earlier run was interrupted): continue the run id found in its traces.
        ids = Counter(
            (load_trace(r.case_id, tdir) or {}).get("run_id") for r in requests if (tdir / f"{r.case_id}.json").is_file()
        )
        ids.pop(None, None)
        if ids:
            run_id = ids.most_common(1)[0][0]
    llm.run_id = run_id
    # Write a preliminary manifest now so an interrupted run can be resumed under the same run id.
    prev_manifest.write_text(
        json.dumps({"run_id": run_id, "started_at": started, "finished_at": None, "n_requests": len(requests)}, indent=1)
        + "\n",
        encoding="utf-8",
    )
    partial_path = REPO_ROOT / "code" / ".cache" / f"partial_rows_{'sample' if args.sample else 'scored'}.jsonl"
    partial_path.parent.mkdir(parents=True, exist_ok=True)
    partial: dict[str, dict] = {}
    if args.resume and partial_path.is_file():
        for line in partial_path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
                partial[rec["case_id"]] = rec
            except (json.JSONDecodeError, KeyError):
                continue
    lock = threading.Lock()
    rows: dict[str, dict] = {}
    resumed = 0
    stats = {"llm_calls": 0, "cache_hits": 0, "fallbacks": 0, "overrides_applied": 0, "overrides_dropped": 0, "validator_issues": 0}
    todo = []
    for r in requests:
        row = _resume_row(store, r, partial, tdir, args.redo_fallbacks, getattr(args, "redo_set", None)) if args.resume else None
        if row is not None:
            rows[r.case_id] = row
            resumed += 1
        else:
            todo.append(r)

    def work(req: Request) -> None:
        trace = CaseTrace(req.case_id, run_id, asdict(req))
        try:
            row = plan_case(req.case_id, store, llm, trace, run_id, traces_dir=tdir)
        except LLMConfigError:
            raise
        except Exception as exc:  # noqa: BLE001 - keep the run alive; fall back to the deterministic plan
            trace.add("fallback", "plan_case", output_summary=f"{type(exc).__name__}: {exc}")
            row = offline_planner(store, req)
            trace.finish(row)
            trace.save(tdir)
        d = trace.data
        with lock:
            rows[req.case_id] = row
            with open(partial_path, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            stats["llm_calls"] += sum(1 for s in d["steps"] if s["type"] == "llm" and not s["cache_hit"])
            stats["cache_hits"] += sum(1 for s in d["steps"] if s["type"] == "llm" and s["cache_hit"])
            stats["fallbacks"] += sum(1 for s in d["steps"] if s["type"] == "fallback")
            stats["overrides_applied"] += sum(len(v) if isinstance(v, list) else 1 for v in d["overrides_applied"].values())
            stats["overrides_dropped"] += len(d["overrides_dropped"])
            stats["validator_issues"] += len(d["validator_issues"])
            print(f"[{len(rows)}/{len(requests)}] {req.case_id} done", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = [pool.submit(work, r) for r in todo]
        for f in futures:
            f.result()

    ordered = [rows[r.case_id] for r in requests]
    manifest = {
        "run_id": run_id,
        "started_at": started,
        "finished_at": datetime.now(UTC).isoformat(),
        "n_requests": len(requests),
        "resumed": resumed,
        "git_commit": _git_commit(),
        "models": {
            "gemini": settings.gemini_model if settings.has_gemini else None,
            "groq": settings.groq_model if settings.has_groq else None,
        },
        "prompts": prompt_versions(),
        "counts": stats,
        "output": str(out),
    }
    (tdir / "run_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return ordered, resumed


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Campaign budget agent (LLM mode by default)")
    ap.add_argument("--offline", action="store_true", help="deterministic mode, no LLM calls")
    ap.add_argument("--sample", action="store_true", help="run the 37 sample requests")
    ap.add_argument("--cases", help="comma-separated case ids")
    ap.add_argument("--limit", type=int, help="only the first N requests")
    ap.add_argument("--workers", type=int, default=1, help="parallel cases (LLM mode)")
    ap.add_argument("--resume", action="store_true", help="reuse cases whose trace has a valid final_row")
    ap.add_argument("--out", help="output path")
    ap.add_argument(
        "--redo-fallbacks",
        action="store_true",
        help="with --resume: re-plan cases whose LLM stages fell back to the deterministic path",
    )
    ap.add_argument(
        "--redo",
        help="with --resume: re-plan these cases even when their traces are complete (comma list or @file, one case id per line)",
    )
    args = ap.parse_args(argv)
    try:
        args.redo_set = parse_case_list(args.redo)
    except OSError as exc:
        print(f"Cannot read --redo list: {exc}", file=sys.stderr)
        return 2

    store = DataStore()
    requests = store.sample_requests if args.sample else store.requests
    if args.cases:
        wanted = {c.strip() for c in args.cases.split(",") if c.strip()}
        requests = [r for r in requests if r.case_id in wanted]
        missing = wanted - {r.case_id for r in requests}
        if missing:
            print(f"Unknown case ids: {sorted(missing)}", file=sys.stderr)
            return 2
    unknown = args.redo_set - {r.case_id for r in store.requests} - {r.case_id for r in store.sample_requests}
    if unknown:
        print(f"Unknown --redo case ids: {sorted(unknown)[:10]}", file=sys.stderr)
        return 2
    if args.limit:
        requests = requests[: args.limit]
    if args.out:
        out = Path(args.out)
    elif args.sample:
        out = REPO_ROOT / "code" / "artifacts" / ("sample_run.csv" if args.offline else "sample_run_llm.csv")
    else:
        out = REPO_ROOT / "output.csv"

    if args.offline:
        rows = [offline_planner(store, r) for r in requests]
    else:
        rows, resumed = run_llm(args, store, requests, out)
        if resumed:
            print(f"Resumed {resumed} cases from traces")
    write_output(out, rows)
    issues = validate_file(store, out, requests)
    print(f"Wrote {len(rows)} rows to {out}")
    if args.sample:
        ok, total = sample_match(store, rows)
        print(f"Sample allocation match: {ok}/{total}")
    print(f"Validator issues: {len(issues)}")
    for i in issues[:20]:
        print("  -", i)
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
