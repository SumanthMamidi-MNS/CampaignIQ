"""Compact per-case agent trace: tool calls, LLM calls, optimizer/validator steps, fallbacks."""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

from .config import CODE_DIR

TRACES_DIR = CODE_DIR / "traces"
STEP_KEYS = (
    "type",
    "name",
    "input_summary",
    "output_summary",
    "source_ids",
    "provider",
    "model",
    "input_tokens",
    "output_tokens",
    "cache_hit",
    "latency_ms",
)


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def clip(text: object, n: int = 240) -> str:
    s = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[: n - 1] + "…"


class CaseTrace:
    def __init__(self, case_id: str, run_id: str, request: dict | None = None):
        self.data: dict = {
            "case_id": case_id,
            "run_id": run_id,
            "started_at": now_iso(),
            "finished_at": None,
            "request": request or {},
            "steps": [],
            "overrides_proposed": None,
            "overrides_applied": {},
            "overrides_dropped": [],
            "validator_issues": [],
            "final_row": None,
        }

    @property
    def steps(self) -> list[dict]:
        return self.data["steps"]

    def add(self, type: str, name: str, input_summary: str = "", output_summary: str = "", **extra) -> dict:
        step = {k: None for k in STEP_KEYS}
        step.update(
            type=type,
            name=name,
            input_summary=clip(input_summary),
            output_summary=clip(output_summary),
            source_ids=list(extra.pop("source_ids", None) or []),
        )
        step.update(extra)
        self.data["steps"].append(step)
        return step

    def finish(self, final_row: dict | None) -> None:
        self.data["finished_at"] = now_iso()
        self.data["final_row"] = final_row

    def save(self, directory: Path | str | None = None) -> Path:
        d = Path(directory) if directory else TRACES_DIR
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{self.data['case_id']}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")
        for attempt in range(10):  # cloud-sync clients (OneDrive) can briefly lock files on Windows
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.5 * (attempt + 1))
        return path


def load_trace(case_id: str, directory: Path | str | None = None) -> dict | None:
    path = Path(directory) / f"{case_id}.json" if directory else TRACES_DIR / f"{case_id}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
