"""Deterministic validity classifier for A/B arm deliveries.

An arm delivery is NON-RANDOMIZED when its own record says it is a refill batch (refill, audience
expansion, replenished, "scope recorded separately") or when it sits in a different scope from the
comparison's main control delivery. Such deliveries are excluded from the randomized-only comparison
and the pooled lift must not be credited to the tested element.
"""

from __future__ import annotations

import re

from .data import DataStore, Request

# the label sentence that opens a delivery's assignment text ("Refill delivery under the treatment label.")
_ROW_MARKER = re.compile(r"\brefill\b|\breplenish\w*|\baudience expansion\b|\bscope recorded separately\b", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
# sentences that describe how the batch was assigned (kept as the reason)
_ISSUE_HINT = re.compile(
    r"refill|replenish|expansion|never used|roster|paced|separately|unlinked|supplemental|open .{0,30}list|overlap|legacy|opt-in",
    re.I,
)
# words an analyzed finding should use to show the exclusion was noted
MENTION_RE = re.compile(r"refill|expansion|randomi[sz]|non-random|not random|roster|exclud", re.I)
# questions where an assignment problem matters: credit/promote, carry forward, rerun, next test, design change
ASSIGNMENT_ASK = re.compile(
    r"\bcredit\w*|\bpromot\w*|\bcarried? forward\b|\brerun\b|\bclean comparison\b|\bnext test\b|\bassignment\b"
    r"|\bimprove\w*\b|\bdesign\b|\blooks better\b|\bchallenger\b|\blift\b|\bearns?\b|\bevidence is inconclusive\b",
    re.I,
)


def _idnum(v: str) -> int:
    m = re.search(r"(\d+)$", v or "")
    return int(m.group(1)) if m else 0


def classify_comparison(store: DataStore, comparison_id: str) -> dict:
    """Per-delivery validity of one comparison.

    Returns main_scope, excluded ([{delivery_id, arm_id, scope_id, reason}]), valid ({arm_id: [delivery ids]}),
    and summary (one sentence, or None when every delivery is valid).
    """
    rows = sorted(store.ab_comparison(comparison_id), key=lambda r: (r["arm_id"], _idnum(r["delivery_id"])))
    rows = [r for r in rows if r["delivery_id"] in store.deliveries]
    main_scope = store.deliveries[rows[0]["delivery_id"]]["scope_id"] if rows else None
    excluded, valid = [], {}
    for r in rows:
        d = store.deliveries[r["delivery_id"]]
        sentences = [s.strip() for s in _SENTENCE.split((r["assignment_method"] or "").strip()) if s.strip()]
        label = sentences[0] if sentences else ""
        refill_label = bool(_ROW_MARKER.search(label)) or any(re.search(r"scope recorded separately", s, re.I) for s in sentences)
        other_scope = d["scope_id"] != main_scope
        if refill_label or other_scope:
            parts = []
            if refill_label:
                parts.append("labelled a refill batch, not part of the original random assignment")
            if other_scope:
                parts.append(f"recorded in {d['scope_id']}, not the main scope {main_scope}")
            detail = [s for s in sentences if _ISSUE_HINT.search(s) and not re.search(r"scope recorded separately|^refill delivery", s, re.I)]
            reason = "; ".join(parts) or "not part of the original assignment"
            if detail:
                reason += ". Record: " + " ".join(detail)[:420]
            excluded.append({"delivery_id": d["delivery_id"], "arm_id": r["arm_id"], "scope_id": d["scope_id"], "reason": reason})
        else:
            valid.setdefault(r["arm_id"], []).append(d["delivery_id"])
    summary = None
    if excluded:
        ids = ", ".join(e["delivery_id"] for e in excluded)
        summary = (
            f"{ids} was not randomly assigned (refill / audience expansion outside the original assignment roster, recorded in a "
            f"different scope), so pooling it into its arm confounds the comparison; only the randomized blocks are comparable."
        )
    return {"comparison_id": comparison_id, "main_scope": main_scope, "excluded": excluded, "valid": valid, "summary": summary}


def exclusion_sentence(cls: dict) -> str:
    parts = []
    for e in cls["excluded"]:
        record = e["reason"].split("Record: ", 1)[-1] if "Record: " in e["reason"] else ""
        parts.append(f"{e['delivery_id']} (scope {e['scope_id']}) is excluded because it was not randomly assigned: refill batch, " + (f"the record says: {record}" if record else "outside the original assignment"))
    return " ".join(p.rstrip(".") + "." for p in parts) + " The pooled lift is therefore not credited to the tested element."


def case_assignment_issues(store: DataStore, req: Request) -> list[dict]:
    """Classifications with an assignment issue for the comparisons visible in this case."""
    scope_ids = {s["scope_id"] for s in store.scopes_for_case(req.case_id)}
    out = []
    for cid in store.comparison_ids_for_scopes(scope_ids):
        if store.comparison_visible(cid, req.as_of):
            cls = classify_comparison(store, cid)
            if cls["excluded"]:
                out.append(cls)
    return out


def asks_about_assignment(question: str) -> bool:
    return bool(ASSIGNMENT_ASK.search(question or ""))
