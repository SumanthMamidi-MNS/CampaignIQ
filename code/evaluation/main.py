"""Evaluator: python code/evaluation/main.py [--output PATH] [--traces DIR] [--sample-output PATH]
[--ledger PATH] [--llm-judge] [--judge-limit N]

Scores a run on the samples, checks every scored case (evidence, reasoning, decision), and writes
evaluation.md, usage_report.md and evaluation.json (for the dashboard) next to this file.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))

from agent.config import load_settings  # noqa: E402
from agent.data import REPO_ROOT, DataStore  # noqa: E402
from agent.validator import check_header  # noqa: E402
from agent.writer import read_output  # noqa: E402
from evaluation import usage  # noqa: E402
from evaluation.checks import FAIL, PASS, SKIP, WARN, CaseResult, evaluate_case  # noqa: E402
from evaluation.sample_scoring import sample_table, score_sample  # noqa: E402

EVAL_DIR = CODE_DIR / "evaluation"
GROUPS = ("evidence", "reasoning", "decision")


def load_traces(traces_dir: Path) -> tuple[dict[str, dict], dict | None]:
    traces: dict[str, dict] = {}
    manifest = None
    if traces_dir.is_dir():
        for p in sorted(traces_dir.glob("*.json")):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if p.name == "run_manifest.json":
                manifest = data
            elif isinstance(data, dict):
                traces[data.get("case_id") or p.stem] = data
    return traces, manifest


def load_catalog() -> dict | None:
    p = CODE_DIR / "artifacts" / "creative_catalog.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    except (OSError, json.JSONDecodeError):
        return None


def _norm(msg: str) -> str:
    msg = re.sub(r"[A-Za-z-]+_\d+", "<id>", msg)
    return re.sub(r"\d+(\.\d+)?", "#", msg)[:110]


def esc(text: str, n: int = 170) -> str:
    text = text.replace("|", "/").replace("\n", " ")
    return text if len(text) <= n else text[: n - 3] + "..."


def evaluate_run(store: DataStore, rows: list[dict], traces: dict[str, dict], catalog: dict | None) -> list[CaseResult]:
    by_id = {r["case_id"]: r for r in rows}
    have_traces = bool(traces)
    return [
        evaluate_case(store, req, by_id.get(req.case_id), traces.get(req.case_id), have_traces, catalog)
        for req in store.requests
    ]


def check_stats(results: list[CaseResult]) -> dict[tuple[str, str], Counter]:
    stats: dict[tuple[str, str], Counter] = {}
    for r in results:
        for c in r.checks:
            stats.setdefault((c.group, c.name), Counter())[c.status] += 1
    return stats


def _sample_value(text: str) -> float | str | None:
    """'85.0%' -> 85.0, 'n/a' -> None, '12/12' stays a string."""
    t = text.strip()
    if t == "n/a":
        return None
    try:
        return float(t[:-1]) if t.endswith("%") else float(t)
    except ValueError:
        return t


def build_json(
    results: list[CaseResult],
    sample_info: tuple[str, list[tuple[str, str, str]]] | None,
    run_id: str | None,
    usage_json: dict | None,
    usage_note: str | None,
) -> dict:
    """Machine-readable twin of evaluation.md (+ usage), consumed by the dashboard."""
    vc = Counter(r.verdict for r in results)
    stats = check_stats(results)
    rates = [
        {"group": g, "name": n, "pass": cnt[PASS], "warn": cnt[WARN], "fail": cnt[FAIL], "skip": cnt[SKIP]}
        for g in GROUPS
        for (grp, n), cnt in sorted(stats.items())
        if grp == g
    ]
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "run_id": run_id,
        "counts": {"cases": len(results), "PASS": vc["PASS"], "WARN": vc["WARN"], "FAIL": vc["FAIL"]},
        "check_rates": rates,
        "cases": {
            r.case_id: {
                "verdict": r.verdict,
                "reason": r.reason,
                "checks": [{"group": c.group, "name": c.name, "status": c.status, "msg": c.msg} for c in r.checks],
                "judge": r.judge,
            }
            for r in results
        },
        "sample_scoring": (
            [{"measure": m, "value": _sample_value(v), "text": v, "detail": d} for m, v, d in sample_info[1]]
            if sample_info
            else None
        ),
        "usage": usage_json,
        "usage_note": usage_note,
    }


def render_evaluation(
    results: list[CaseResult],
    sample_info: tuple[str, list[tuple[str, str, str]]] | None,
    run_notes: list[str],
    n_traces: int,
    judge_on: bool,
) -> str:
    total = len(results)
    vc = Counter(r.verdict for r in results)
    L = ["# Evaluation report", ""]
    L += [
        "## Summary",
        "",
        f"Scored requests: {total}. Traces found: {n_traces}.",
        "",
        "| Verdict | Cases | Share |",
        "| --- | ---: | ---: |",
    ]
    for v in ("PASS", "WARN", "FAIL"):
        L.append(f"| {v} | {vc.get(v, 0)} | {100 * vc.get(v, 0) / total:.1f}% |" if total else f"| {v} | 0 | 0% |")
    L += ["", "PASS means every check passed. WARN means no check failed but at least one raised a warning. FAIL means at least one check failed.", ""]
    if run_notes:
        L += ["Run notes:", ""] + [f"- {n}" for n in run_notes] + [""]

    # check pass rates
    stats = check_stats(results)
    L += [
        "## Check pass rates",
        "",
        "| Group | Check | Pass | Warn | Fail | Skipped | Pass rate (of applicable) |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for g in GROUPS:
        for (grp, name), cnt in sorted(stats.items()):
            if grp != g:
                continue
            applicable = cnt[PASS] + cnt[WARN] + cnt[FAIL]
            rate = f"{100 * cnt[PASS] / applicable:.1f}%" if applicable else "n/a"
            L.append(f"| {grp} | {name} | {cnt[PASS]} | {cnt[WARN]} | {cnt[FAIL]} | {cnt[SKIP]} | {rate} |")
    L.append("")

    # sample scoring
    L += ["## Sample scoring against dataset/sample_output.csv", ""]
    if sample_info is None:
        L += ["No sample-run CSV was found, so sample scoring was skipped. Generate one with `python code/main.py --sample`.", ""]
    else:
        src, table = sample_info
        L += [f"Scored file: `{src}`.", "", "| Measure | Value | Detail |", "| --- | ---: | --- |"]
        L += [f"| {m} | {v} | {d} |" for m, v, d in table]
        L.append("")

    # top reasons
    reasons: Counter = Counter()
    for r in results:
        for c in r.checks:
            if c.status in (FAIL, WARN):
                reasons[(c.status.upper(), c.group, c.name, _norm(c.msg))] += 1
    L += ["## Top failure and warning reasons", ""]
    if not reasons:
        L += ["None. Every check passed on every case.", ""]
    else:
        L += ["| Level | Check | Reason pattern | Cases |", "| --- | --- | --- | ---: |"]
        for (lvl, grp, name, msg), n in reasons.most_common(12):
            L.append(f"| {lvl} | {grp}/{name} | {esc(msg, 110)} | {n} |")
        L.append("")

    L += [
        "## Methodology",
        "",
        "Every check recomputes from the dataset through the agent's own `DataStore`, `metrics` and `optimizer` modules and compares the result with what `output.csv` claims. A record is visible only when `reported_on <= as_of`. The verdict is FAIL if any check fails, WARN if any warns, else PASS.",
        "",
        "**Evidence**",
        "",
        "- `retrieval_traced`: the case trace shows tool calls that retrieved the campaign brief and the case scopes. Skipped when no traces exist (offline run); a warning when other cases have traces but this one does not.",
        "- `sources_exist`: every cited `source_id` (evidence refs, creative `source_id`, comparison IDs) resolves to a real record.",
        "- `visible_by_as_of`: each cited record was reported on or before the request's `as_of`.",
        "- `records_in_case`: cited reports, deliveries, limits, segments and comparisons belong to this case's scopes or campaign (peer benchmark records of the same campaign are allowed).",
        "- `funded_pairs_cite_reports`: for each funded (ad, scope) the plan cites the outcome reports behind it (fail if none; warn if some are missing) and its secondary reports (warn if none).",
        "",
        "**Reasoning**",
        "",
        "- `metrics_recomputed`: each `decision_metrics` entry is recomputed from the pooled deliveries. Primary and secondary values must agree within 0.01, and the stated operator and limit must equal the request's. A net-value objective whose unit value appears only in the question text is not recomputed. A funded pair with no metrics entry fails.",
        "- `statuses_correct`: pending or unavailable results are not reported as confirmed, and `meets_limit` agrees with the recomputed result.",
        "- `comparisons_valid`: analyzed comparisons use a real, visible comparison ID whose deliveries belong to the case, with at least two recorded arms. A warning lists visible case comparisons the plan did not analyze.",
        "- `single_element_credit` (warning only): the finding credits one cause (\"because\", \"due to\", ...) while the design varies several elements or the dataset notes an extra difference.",
        "- `proposed_tests_complete`: a proposed test has two arms, `varied`, `held_fixed`, `decision_rule` and a null comparison ID. When the request gives prices it must carry `estimated_cost_usd`, `available_for_test_usd` (equal to the unallocated budget) and a consistent `fits_budget`; a stated deadline expects `fits_deadline`.",
        "- `timestamps_exist`: creative references like `00:03-00:04` fall inside the recorded video segment range of that ad, and a cited segment belongs to the same ad.",
        "",
        "**Decision**",
        "",
        "- `eligible_scopes`, `caps_respected`, `budget_reconciles`, `funded_pass_limit`, `output_contract`: the deterministic validator rules (eligible scopes of this case only, scope and ad caps in force at `as_of`, allocations plus unallocated equal the budget, every funded pair is confirmed and meets the secondary limit, well-formed row).",
        "- `plan_consistent_with_metrics`: the plan's own metrics show a confirmed pass for each funded pair.",
        "- `ranking_sane` (warning only): no funded pair scores below an unfunded eligible, limit-passing pair that still has ad-cap and scope room, unless the trace shows applied overrides.",
        "",
    ]
    if judge_on:
        L += ["**LLM judge**: a model grades 1 to 5 whether the rationale and findings follow from the cited evidence. A score of 2 or less adds a warning. See the Judge column below.", ""]

    L += ["## Per-case verdicts", ""]
    head = "| case_id | Verdict | Reason | Steps (tools, LLM calls, overrides, fallbacks) |"
    sep = "| --- | --- | --- | --- |"
    if judge_on:
        head = head[:-1] + " Judge |"
        sep += " --- |"
    L += [head, sep]
    for r in results:
        line = f"| {r.case_id} | {r.verdict} | {esc(r.reason)} | {esc(r.steps, 150)} |"
        if judge_on:
            j = r.judge
            line += f" {'' if not j else (str(j['score']) + ': ' + esc(j['critique'], 90))} |"
        L.append(line)
    L.append("")
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Evaluate the campaign agent's scored run")
    ap.add_argument("--output", default=str(REPO_ROOT / "output.csv"))
    ap.add_argument("--traces", default=str(CODE_DIR / "traces" / "scored"))
    ap.add_argument("--sample-output", default=None, help="sample-run CSV (default artifacts/sample_run_llm.csv, then sample_run.csv)")
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--llm-judge", action="store_true")
    ap.add_argument("--judge-limit", type=int, default=None)
    ap.add_argument("--report-dir", default=str(EVAL_DIR), help="where evaluation.md and usage_report.md go")
    args = ap.parse_args(argv)

    store = DataStore()
    settings = load_settings()
    run_notes: list[str] = []

    out_path = Path(args.output)
    rows: list[dict] = []
    if out_path.is_file():
        hdr = check_header(out_path)
        if hdr:
            run_notes.append(f"output header: {hdr[0]}")
        try:
            rows = read_output(out_path)
        except (json.JSONDecodeError, KeyError, ValueError) as exc:
            run_notes.append(f"output file could not be parsed ({exc}); every case is marked FAIL")
    else:
        run_notes.append(f"output file {out_path} not found; every case is marked FAIL")
    ids = [r["case_id"] for r in rows]
    if len(ids) != len(set(ids)):
        run_notes.append("duplicate case_id rows in the output")
    extra = set(ids) - {r.case_id for r in store.requests}
    if extra:
        run_notes.append(f"unexpected case ids in the output: {sorted(extra)[:5]}")

    traces, manifest = load_traces(Path(args.traces))
    if not traces:
        run_notes.append("no traces found; evidence-retrieval checks were skipped (run the LLM agent to generate them)")
    elif len(traces) < len(store.requests):
        run_notes.append(f"{len(traces)} of {len(store.requests)} cases have a trace")

    results = evaluate_run(store, rows, traces, load_catalog())

    # sample scoring
    sample_info = None
    if args.sample_output:
        cands = [Path(args.sample_output)]
    else:
        cands = [CODE_DIR / "artifacts" / "sample_run_llm.csv", CODE_DIR / "artifacts" / "sample_run.csv"]
    for p in cands:
        if p.is_file():
            try:
                sample_info = (p.relative_to(REPO_ROOT).as_posix() if p.is_relative_to(REPO_ROOT) else str(p), sample_table(score_sample(store, read_output(p))))
            except (json.JSONDecodeError, KeyError, ValueError) as exc:
                run_notes.append(f"sample run {p.name} could not be parsed ({exc})")
            break

    # optional judge
    judge_on = bool(args.llm_judge)
    if judge_on:
        from agent.llm import LLMClient
        from evaluation.judge import judge_case

        client = LLMClient(settings)
        by_id = {r["case_id"]: r for r in rows}
        n = 0
        for res in results:
            if args.judge_limit is not None and n >= args.judge_limit:
                break
            row = by_id.get(res.case_id)
            if row is None:
                continue
            res.judge = judge_case(client, store.request(res.case_id), row)
            n += 1
            if res.judge["score"] is not None and res.judge["score"] <= 2 and res.verdict == "PASS":
                res.verdict, res.reason = "WARN", f"judge score {res.judge['score']}: {res.judge['critique']}"
        scores = [r.judge["score"] for r in results if r.judge and r.judge["score"] is not None]
        run_notes.append(
            f"LLM judge graded {len(scores)} case(s), mean score {sum(scores) / len(scores):.2f}" if scores else "LLM judge produced no scores"
        )

    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "evaluation.md").write_text(
        render_evaluation(results, sample_info, run_notes, len(traces), judge_on), encoding="utf-8", newline="\n"
    )

    # usage report
    ledger_rows = usage.load_ledger(args.ledger or settings.usage_ledger_path)
    run_rows, note = usage.filter_run(ledger_rows, manifest)
    n_req = len(store.requests)
    if manifest:
        for key in ("n_requests", "num_requests", "requests", "num_cases", "cases"):
            v = manifest.get(key)
            if isinstance(v, list):
                v = len(v)
            if isinstance(v, int) and v > 0:
                n_req = v
                break
    usage_path = report_dir / "usage_report.md"
    usage_json, usage_note = None, None
    if not ledger_rows and usage_path.is_file():
        # No ledger on this machine (e.g. code.zip): keep the committed report and take the numbers from it.
        usage_json = usage.parse_report(usage_path.read_text(encoding="utf-8"))
        usage_note = "ledger missing; usage parsed from the committed usage_report.md" if usage_json else "ledger missing and usage_report.md could not be parsed"
    else:
        usage_summary = usage.summarize(run_rows, settings, n_req)
        usage_path.write_text(usage.render(usage_summary, settings, note, manifest), encoding="utf-8", newline="\n")
        usage_json = usage.to_json(usage_summary, (manifest or {}).get("run_id"))
    if usage_json is None and usage_note is None:
        usage_note = "usage unavailable"
    run_id = (manifest or {}).get("run_id") or next((t.get("run_id") for t in traces.values() if t.get("run_id")), None)
    (report_dir / "evaluation.json").write_text(
        json.dumps(build_json(results, sample_info, run_id, usage_json, usage_note), indent=1, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    vc = Counter(r.verdict for r in results)
    print(f"Cases: {len(results)}  PASS {vc['PASS']}  WARN {vc['WARN']}  FAIL {vc['FAIL']}")
    print(f"Wrote {report_dir / 'evaluation.md'}, {usage_path} and {report_dir / 'evaluation.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
