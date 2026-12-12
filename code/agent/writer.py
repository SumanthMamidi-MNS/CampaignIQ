"""output.csv writer: exact header, UTF-8, LF, compact single-line JSON."""

from __future__ import annotations

import csv
import json
from pathlib import Path

HEADER = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]

# row key -> csv column
JSON_COLUMNS = {
    "allocations": "allocations_json",
    "decision_metrics": "decision_metrics_json",
    "creative_recommendations": "creative_recommendations_json",
    "comparisons": "comparisons_json",
    "evidence_refs": "evidence_refs_json",
}


def dumps(obj) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def num(value: float | int) -> int | float:
    """55.0 -> 55; non-integral values are kept (rounded to cents)."""
    value = round(float(value), 2)
    return int(value) if value == int(value) else value


def _clean_allocations(allocs: list[dict]) -> list[dict]:
    out = []
    for a in allocs:
        a = dict(a)
        a["allocation_usd"] = num(a["allocation_usd"])
        out.append(a)
    return out


def row_to_csv(row: dict) -> dict[str, str]:
    """row keys: case_id, allocations, unallocated, decision_metrics, creative_recommendations,
    comparisons, evidence_refs, rationale."""
    return {
        "case_id": row["case_id"],
        "allocations_json": dumps(_clean_allocations(row["allocations"])),
        "unallocated_budget_usd": str(num(row["unallocated"])),
        "decision_metrics_json": dumps(row["decision_metrics"]),
        "creative_recommendations_json": dumps(row["creative_recommendations"]),
        "comparisons_json": dumps(row["comparisons"]),
        "evidence_refs_json": dumps(row["evidence_refs"]),
        "rationale": row["rationale"],
    }


def write_output(path: Path | str, rows: list[dict]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=HEADER, lineterminator="\n")
        w.writeheader()
        for row in rows:
            w.writerow(row_to_csv(row))
    return path


def read_output(path: Path | str) -> list[dict]:
    """Parse an output csv back into row dicts (same keys as write_output accepts)."""
    with open(path, encoding="utf-8", newline="") as fh:
        out = []
        for r in csv.DictReader(fh):
            out.append(
                {
                    "case_id": r["case_id"],
                    "allocations": json.loads(r["allocations_json"]),
                    "unallocated": float(r["unallocated_budget_usd"]),
                    "decision_metrics": json.loads(r["decision_metrics_json"]),
                    "creative_recommendations": json.loads(r["creative_recommendations_json"]),
                    "comparisons": json.loads(r["comparisons_json"]),
                    "evidence_refs": json.loads(r["evidence_refs_json"]),
                    "rationale": r["rationale"],
                }
            )
    return out
