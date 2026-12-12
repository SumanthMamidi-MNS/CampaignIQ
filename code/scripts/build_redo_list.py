"""Write code/.cache/redo_cases.txt: scored cases worth a live re-run after the LLM quota resets.

Union of (a) cases whose traces fell back in an LLM stage, (b) cases where a delivery played a window not
starting at 0 or an A/B test says the treatment must be checked against the playback window, and
(c) cases with test pricing in visible ad-limit records or a question that refers to a quote, test slot or
review date. Run with: .venv/Scripts/python code/scripts/build_redo_list.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.data import REPO_ROOT, DataStore  # noqa: E402
from agent.planner import quote_records  # noqa: E402
from agent.playback import played_window  # noqa: E402
from agent.trace import TRACES_DIR, load_trace  # noqa: E402
from main import _degraded  # noqa: E402

_QUOTE_Q = re.compile(r"\bquotes?\b|test slot|review date|result date|review days?|signed (?:production|placement|test)", re.I)


def build(store: DataStore) -> dict[str, set[str]]:
    tdir = TRACES_DIR / "scored"
    a, b, c = set(), set(), set()
    for req in store.requests:
        if _degraded(load_trace(req.case_id, tdir)):
            a.add(req.case_id)
        for sc in store.scopes_for_case(req.case_id):
            for d in store.deliveries_for_scope(sc["scope_id"], req.as_of):
                w = played_window(store.video_segments(d["delivery_id"], req.as_of))
                if w and w["start_s"] >= 1.0:
                    b.add(req.case_id)
        scope_ids = {s["scope_id"] for s in store.scopes_for_case(req.case_id)}
        for cid in store.comparison_ids_for_scopes(scope_ids):
            if store.comparison_visible(cid, req.as_of) and any("playback window" in r["changed_element"].lower() for r in store.ab_comparison(cid)):
                b.add(req.case_id)
        if quote_records(store, req) or (_QUOTE_Q.search(req.question) and re.search(r"\btests?\b|\barms?\b|experiment", req.question, re.I)):
            c.add(req.case_id)
    return {"fallbacks": a, "played_window": b, "pricing": c}


def main() -> None:
    store = DataStore()
    parts = build(store)
    union = sorted(set().union(*parts.values()), key=lambda s: int(s.split("_")[-1]))
    out = REPO_ROOT / "code" / ".cache" / "redo_cases.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(union) + "\n", encoding="utf-8", newline="\n")
    print({k: len(v) for k, v in parts.items()}, "union", len(union), "->", out)


if __name__ == "__main__":
    main()
