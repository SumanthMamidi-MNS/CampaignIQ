"""Optional LLM-as-judge: does the rationale and comparison findings follow from the cited evidence?"""

from __future__ import annotations

import json

SYSTEM = (
    "You are a strict evaluator of marketing budget plans. Given a request, the plan's rationale, its "
    "comparison findings and the evidence notes it cites, grade whether the claims follow from the cited "
    "evidence only. Return JSON: {\"score\": integer 1-5, \"critique\": one sentence}. 5 = every claim is "
    "supported; 1 = claims are unsupported or contradict the evidence."
)
SCHEMA = {"type": "object", "required": ["score", "critique"]}


def judge_case(client, req, row: dict) -> dict:
    payload = {
        "question": req.question,
        "objective": req.objective,
        "secondary_limit": f"{req.secondary_metric} {req.secondary_operator} {req.secondary_limit_pct}%",
        "allocations": row["allocations"],
        "rationale": row["rationale"],
        "comparisons": row["comparisons"],
        "creative_recommendations": row["creative_recommendations"],
        "cited_evidence": row["evidence_refs"],
    }
    try:
        data, meta = client.complete_json("judge", SYSTEM, json.dumps(payload, ensure_ascii=False), schema=SCHEMA, max_output_tokens=400)
        score = int(data.get("score"))
        return {"score": max(1, min(5, score)), "critique": str(data.get("critique", ""))[:300], "cache_hit": meta.get("cache_hit")}
    except Exception as exc:  # noqa: BLE001 - the judge is optional and must never break the evaluator
        return {"score": None, "critique": f"judge unavailable: {type(exc).__name__}", "cache_hit": None}
