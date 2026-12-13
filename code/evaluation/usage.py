"""Token usage and cost report built from the LLM usage ledger (JSONL)."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path


def parse_ts(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def load_ledger(path: Path | str) -> list[dict]:
    p = Path(path)
    if not p.is_file():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def filter_run(rows: list[dict], manifest: dict | None) -> tuple[list[dict], str]:
    """Rows of the final run: by run_id when rows carry it, else since the manifest's started_at."""
    if not manifest:
        return rows, "all ledger rows (no run manifest found)"
    run_id = manifest.get("run_id")
    if run_id and any(r.get("run_id") for r in rows):
        return [r for r in rows if r.get("run_id") == run_id], f"ledger rows with run_id {run_id}"
    start = parse_ts(manifest.get("started_at"))
    if start is None:
        return rows, "all ledger rows (manifest has no usable started_at)"
    end = parse_ts(manifest.get("finished_at"))
    out = []
    for r in rows:
        ts = parse_ts(r.get("timestamp"))
        if ts is None or ts < start:
            continue
        if end is not None and ts > end:
            continue
        out.append(r)
    return out, f"ledger rows from {manifest.get('started_at')}" + (f" to {manifest.get('finished_at')}" if end else "")


def _prices(settings, provider: str) -> tuple[float, float, float, float]:
    s = settings
    if provider == "gemini":
        return (s.gemini_input_price_per_m, s.gemini_output_price_per_m, s.gemini_list_input_price_per_m, s.gemini_list_output_price_per_m)
    if provider == "groq":
        return (s.groq_input_price_per_m, s.groq_output_price_per_m, s.groq_list_input_price_per_m, s.groq_list_output_price_per_m)
    return (0.0, 0.0, 0.0, 0.0)


def summarize(rows: list[dict], settings, n_requests: int) -> dict:
    per: dict[tuple[str, str], dict] = defaultdict(
        lambda: {"calls": 0, "live": 0, "cache_hits": 0, "errors": 0, "input": 0, "output": 0, "retries": 0, "fallbacks": 0}
    )
    per_task: dict[str, dict] = defaultdict(lambda: {"calls": 0, "input": 0, "output": 0})
    for r in rows:
        key = (str(r.get("provider") or "unknown"), str(r.get("model") or "unknown"))
        m = per[key]
        m["calls"] += 1
        hit = bool(r.get("cache_hit"))
        m["cache_hits" if hit else "live"] += 1
        if r.get("error"):
            m["errors"] += 1
        m["input"] += int(r.get("input_tokens") or 0)
        m["output"] += int(r.get("output_tokens") or 0)
        m["retries"] += int(r.get("retries") or 0)
        m["fallbacks"] += 1 if r.get("fallback_used") else 0
        t = per_task[str(r.get("task") or "unknown")]
        t["calls"] += 1
        t["input"] += int(r.get("input_tokens") or 0)
        t["output"] += int(r.get("output_tokens") or 0)
    models = []
    for (prov, model), m in sorted(per.items()):
        pin, pout, lin, lout = _prices(settings, prov)
        m = dict(m, provider=prov, model=model)
        m["total"] = m["input"] + m["output"]
        m["actual_cost"] = (m["input"] * pin + m["output"] * pout) / 1e6
        m["list_cost"] = (m["input"] * lin + m["output"] * lout) / 1e6
        models.append(m)
    tot = {
        k: sum(m[k] for m in models)
        for k in ("calls", "live", "cache_hits", "errors", "input", "output", "total", "retries", "fallbacks", "actual_cost", "list_cost")
    }
    n = max(n_requests, 0)
    avg = (lambda x: x / n) if n else (lambda x: 0.0)
    return {
        "models": models,
        "tasks": dict(sorted(per_task.items())),
        "total": tot,
        "n_requests": n,
        "avg_input": avg(tot["input"]),
        "avg_output": avg(tot["output"]),
        "avg_total": avg(tot["total"]),
        "actual_per_request": avg(tot["actual_cost"]),
        "list_per_request": avg(tot["list_cost"]),
    }


def _usd(x: float) -> str:
    return f"${x:,.4f}"


def render(summary: dict, settings, source_note: str, manifest: dict | None) -> str:
    t, n = summary["total"], summary["n_requests"]
    L = ["# Token usage and cost report", ""]
    L.append(f"Requests in the run: {n}. Source: {source_note}.")
    if manifest:
        L.append(f"Run id: `{manifest.get('run_id', 'n/a')}`. Started {manifest.get('started_at', 'n/a')}, finished {manifest.get('finished_at', 'n/a')}.")
    L.append("")
    if t["calls"] == 0:
        L += [
            "**No LLM calls were recorded for this run.** The plan was produced by the deterministic path "
            "(no model providers), so tokens and cost are 0.",
            "",
        ]
    L += [
        "## Totals",
        "",
        "| Measure | Value |",
        "| --- | ---: |",
        f"| Model calls (all) | {t['calls']} |",
        f"| Live calls (billed) | {t['live']} |",
        f"| Cache hits (0 tokens) | {t['cache_hits']} |",
        f"| Failed calls | {t['errors']} |",
        f"| Retries / fallback calls | {t['retries']} / {t['fallbacks']} |",
        f"| Input tokens | {t['input']:,} |",
        f"| Output tokens | {t['output']:,} |",
        f"| Total tokens | {t['total']:,} |",
        f"| Average input tokens per request | {summary['avg_input']:,.1f} |",
        f"| Average output tokens per request | {summary['avg_output']:,.1f} |",
        f"| Average total tokens per request | {summary['avg_total']:,.1f} |",
        f"| Actual cost (price settings, free tier = $0) | {_usd(t['actual_cost'])} |",
        f"| Actual cost per request | {_usd(summary['actual_per_request'])} |",
        f"| Estimated cost at paid list prices | {_usd(t['list_cost'])} |",
        f"| Estimated cost per request at list prices | {_usd(summary['list_per_request'])} |",
        "",
        "## Per-model breakdown",
        "",
        "| Provider | Model | Calls | Live | Cache hits | Input tokens | Output tokens | Total tokens | Actual cost | List-price estimate |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for m in summary["models"]:
        L.append(
            f"| {m['provider']} | {m['model']} | {m['calls']} | {m['live']} | {m['cache_hits']} | {m['input']:,} | "
            f"{m['output']:,} | {m['total']:,} | {_usd(m['actual_cost'])} | {_usd(m['list_cost'])} |"
        )
    if not summary["models"]:
        L.append("| none | none | 0 | 0 | 0 | 0 | 0 | 0 | $0.0000 | $0.0000 |")
    L.append(
        f"| **Total** | | {t['calls']} | {t['live']} | {t['cache_hits']} | {t['input']:,} | {t['output']:,} | "
        f"{t['total']:,} | {_usd(t['actual_cost'])} | {_usd(t['list_cost'])} |"
    )
    if summary["tasks"]:
        L += ["", "## By task", "", "| Task | Calls | Input tokens | Output tokens |", "| --- | ---: | ---: | ---: |"]
        for name, v in summary["tasks"].items():
            L.append(f"| {name} | {v['calls']} | {v['input']:,} | {v['output']:,} |")
    s = settings
    L += [
        "",
        "## Price settings (USD per 1M tokens)",
        "",
        "| Provider | Actual input | Actual output | List input | List output |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| gemini | {s.gemini_input_price_per_m} | {s.gemini_output_price_per_m} | {s.gemini_list_input_price_per_m} | {s.gemini_list_output_price_per_m} |",
        f"| groq | {s.groq_input_price_per_m} | {s.groq_output_price_per_m} | {s.groq_list_input_price_per_m} | {s.groq_list_output_price_per_m} |",
        "",
        "Notes: cache hits are recorded with 0 tokens, so a fully cached rerun reports 0 live tokens. "
        "Actual cost uses the configured prices (0 on the free tier). The list-price estimate applies the paid "
        "per-token prices to the same token counts. Per-request averages divide by the number of requests in the run.",
        "",
    ]
    return "\n".join(L)


def to_json(summary: dict, run_id: str | None) -> dict:
    """The dashboard's view of ``summarize`` output (same numbers as the markdown report)."""
    t = summary["total"]
    return {
        "run_id": run_id,
        "requests": summary["n_requests"],
        "calls": t["calls"],
        "live_calls": t["live"],
        "cache_hits": t["cache_hits"],
        "failed_calls": t["errors"],
        "input_tokens": t["input"],
        "output_tokens": t["output"],
        "total_tokens": t["total"],
        "avg_tokens_per_request": round(summary["avg_total"], 1),
        "actual_cost_usd": round(t["actual_cost"], 6),
        "list_cost_usd": round(t["list_cost"], 6),
        "list_cost_per_request_usd": round(summary["list_per_request"], 6),
        "per_model": [
            {
                "provider": m["provider"],
                "model": m["model"],
                "calls": m["calls"],
                "live": m["live"],
                "cache_hits": m["cache_hits"],
                "input_tokens": m["input"],
                "output_tokens": m["output"],
                "list_cost_usd": round(m["list_cost"], 6),
            }
            for m in summary["models"]
        ],
        "by_task": [
            {"task": name, "calls": v["calls"], "input_tokens": v["input"], "output_tokens": v["output"]}
            for name, v in summary["tasks"].items()
        ],
        "source": "ledger",
    }


def _to_num(text: str) -> float:
    return float(text.replace("$", "").replace(",", "").strip())


def parse_report(md: str) -> dict | None:
    """Rebuild the ``to_json`` dict from a rendered usage_report.md (used when the ledger is absent)."""
    totals: dict[str, str] = {}
    for m in re.finditer(r"^\| ([^|]+?) \| ([^|]+?) \|$", md, re.M):
        totals[m.group(1)] = m.group(2)
    if "Model calls (all)" not in totals:
        return None
    run = re.search(r"Run id: `([^`]+)`", md)
    reqs = re.search(r"Requests in the run: (\d+)", md)

    def val(key: str) -> float:
        return _to_num(totals[key]) if key in totals else 0.0

    per_model, by_task = [], []
    section = ""
    for line in md.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if section == "Per-model breakdown" and len(cells) == 10 and cells[2].isdigit() and not cells[0].startswith("**"):
            per_model.append(
                {
                    "provider": cells[0],
                    "model": cells[1],
                    "calls": int(cells[2]),
                    "live": int(cells[3]),
                    "cache_hits": int(cells[4]),
                    "input_tokens": int(_to_num(cells[5])),
                    "output_tokens": int(_to_num(cells[6])),
                    "list_cost_usd": _to_num(cells[9]),
                }
            )
        elif section == "By task" and len(cells) == 4 and cells[1].isdigit():
            by_task.append({"task": cells[0], "calls": int(cells[1]), "input_tokens": int(_to_num(cells[2])), "output_tokens": int(_to_num(cells[3]))})
    return {
        "run_id": run.group(1) if run else None,
        "requests": int(reqs.group(1)) if reqs else 0,
        "calls": int(val("Model calls (all)")),
        "live_calls": int(val("Live calls (billed)")),
        "cache_hits": int(val("Cache hits (0 tokens)")),
        "failed_calls": int(val("Failed calls")),
        "input_tokens": int(val("Input tokens")),
        "output_tokens": int(val("Output tokens")),
        "total_tokens": int(val("Total tokens")),
        "avg_tokens_per_request": val("Average total tokens per request"),
        "actual_cost_usd": val("Actual cost (price settings, free tier = $0)"),
        "list_cost_usd": val("Estimated cost at paid list prices"),
        "list_cost_per_request_usd": val("Estimated cost per request at list prices"),
        "per_model": per_model,
        "by_task": by_task,
        "source": "usage_report.md",
    }
