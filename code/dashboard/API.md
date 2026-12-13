# Dashboard API

Read-only JSON API served by `python code/dashboard/server.py [--port 8765] [--host 127.0.0.1] [--open] [--output PATH]`.
Standard library only. Data is loaded once at startup. All `/api/*` responses are UTF-8 JSON with
`Cache-Control: no-store`. Only `GET`/`HEAD` are accepted (others return 405). `/` serves
`code/dashboard/static/index.html` and `/static/*` serves files under that directory only (anything resolving outside it is a 404).

A source that is missing (output.csv, traces, evaluation.json, dataset, sample files) never crashes the server: the
affected field is `null` and a note appears under `"missing"` (`{source: reason}`), e.g. `{"evaluation": "... not found (run python code/evaluation/main.py)"}`.

Sources: `output.csv` (`--output`), `dataset/` (`CAMPAIGNIQ_DATASET_DIR`), `code/traces/scored/*.json` + `run_manifest.json`,
`code/evaluation/evaluation.json` (written by `python code/evaluation/main.py`), `code/artifacts/sample_run_llm.csv`.

## GET /api/health
`{"ok": true, "sources": {"requests","dataset","output","traces","manifest","evaluation","sample_expected","sample_run": "ok"|"missing"}}`

## GET /api/summary
```json
{"run": {"run_id": "run-2026...", "started_at": "...", "finished_at": "...", "git_commit": "...", "models": {"gemini": "..."}, "prompts": {"interpret": {"version": "3", "sha256": "..."}}},
 "counts": {"cases": 500, "PASS": 499, "WARN": 1, "FAIL": 0},
 "budget": {"total_usd": 70136.0, "allocated_usd": 63658.0, "unallocated_usd": 6478.0, "cases_with_unallocated": 123},
 "objectives": {"cost_per_outcome": 418, "max_confirmed_outcomes": 30, "net_value": 52},
 "outputs": {"with_proposed_test": 128, "with_analyzed_test": 96, "with_creative": 89, "with_overrides": 104},
 "campaigns": [{"campaign_id": "campaign_01", "brand": "IKEA", "title": "...", "cases": 16, "budget_usd": 2012.0, "allocated_usd": 1834.0, "unallocated_usd": 178.0, "PASS": 16, "WARN": 0, "FAIL": 0}],
 "traps": {"played_window": 22, "refill_excluded": 4, "conditional_met": 10, "conditional_not_met": 10, "record_pricing": 4, "future_limits_skipped": 68},
 "check_rates": [{"group": "evidence", "name": "records_in_case", "pass": 500, "warn": 0, "fail": 0, "skip": 0}],
 "sample_scoring": [{"measure": "...", "value": 100.0, "text": "100.0%", "detail": "37/37"}],
 "usage": {"run_id": "...", "requests": 500, "calls": 1304, "live_calls": 1282, "cache_hits": 22, "failed_calls": 108, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "avg_tokens_per_request": 0.0, "actual_cost_usd": 0.0, "list_cost_usd": 0.0, "list_cost_per_request_usd": 0.0,
           "per_model": [{"provider": "gemini", "model": "...", "calls": 0, "live": 0, "cache_hits": 0, "input_tokens": 0, "output_tokens": 0, "list_cost_usd": 0.0}],
           "by_task": [{"task": "compose", "calls": 0, "input_tokens": 0, "output_tokens": 0}]},
 "usage_note": null, "missing": {}}
```
- `run`: from `run_manifest.json`; `null` if absent. `budget`/`outputs`: from output.csv; `null` if absent.
- `counts` etc. come from evaluation.json; without it `counts` is `{"cases": N, "PASS": null, ...}` and `check_rates`/`sample_scoring`/`usage` are `null`.
- `sample_scoring[].value` is a number (percent) when the measure is a percentage, a string for fractions like `"37/37"`, `null` for `n/a`; `text` is the original string.
- `usage.source` (`"ledger"` or `"usage_report.md"`) tells whether the ledger was available when evaluation.json was written; `usage_note` explains a fallback.
- `campaigns` sorted by campaign number; `brand`/`title` come from the brief's H1 (`# Brand · Title`).

### How `traps` are derived (number of cases carrying the tag; the same tags appear in `/api/cases[].tags`)
| Key | Rule |
| --- | --- |
| `played_window` | Dataset-derived: a delivery in one of the case's scopes played only part of its original video. Its visible `video_segment_metrics` window (min `segment_start_ms` .. max `segment_end_ms`, `reported_on <= as_of`, via `agent.playback.played_window`) starts after 0, or ends more than 1 s before the catalogued video duration (`catalog_video`). |
| `refill_excluded` | Trace has a `validator`/`assignment_issue` step (a delivery was not randomly assigned, e.g. a refill, and was excluded from the A/B pooling). |
| `conditional_met` / `conditional_not_met` | Trace has a `validator`/`conditional_test` step whose output starts with `met=True` / `met=False`. |
| `record_pricing` | Trace has an `estimate_test_cost` step with a per-arm price > 0 that does not appear (as `$N`) in the question but does appear in an ad-limit note visible at `as_of` for one of the case's scopes (price quoted by a record). |
| `future_limits_skipped` | Dataset-derived: an ad limit for one of the case's scopes is reported on/before `as_of` but only effective after it (visible yet not in force, so not applied). |

## GET /api/cases
`{"cases": [{"case_id","campaign_id","brand","objective","budget_usd","allocated_usd","unallocated_usd","n_allocations","verdict","reason","has_proposed_test","has_analyzed_test","has_creative","n_overrides","models":["gemini-3.5-flash"],"tags":["played_window"],"question_short":"... (<=160 chars)"}], "missing": {}}`
Request-file order. Plan fields are `null` without output.csv; `verdict`/`reason` are `null` without evaluation.json.
`has_proposed_test`/`has_analyzed_test`: a comparison with `status` `proposed`/`analyzed`. `n_overrides`: number of override kinds in the trace's `overrides_applied`. `models`: distinct models of the case's LLM steps.

## GET /api/cases/<case_id>
```json
{"case_id": "case_50", "request": {"case_id": "case_50", "campaign_id": "...", "question": "...", "as_of": "...", "...": "all request CSV fields as strings"},
 "brief": {"campaign_id": "campaign_01", "brand": "IKEA", "title": "...", "text": "markdown"},
 "plan": {"allocations": [], "unallocated_budget_usd": 0.0, "decision_metrics": [], "creative_recommendations": [], "comparisons": [], "evidence_refs": [], "rationale": ""},
 "evaluation": {"verdict": "PASS", "reason": "...", "checks": [{"group": "evidence", "name": "sources_exist", "status": "pass", "msg": ""}], "judge": null},
 "trace": {"run_id": "...", "started_at": "...", "finished_at": "...", "steps": [], "overrides_applied": {}, "overrides_dropped": [], "validator_issues": [], "required_outputs": {}, "interpret_needs": {}},
 "scopes": [{"scope_id": "scope_287", "country": "US", "region": "New York City", "audience": "...", "channel": "facebook_feed", "os": "iOS", "language": "en-US", "eligible": true, "max_spend_usd": 99.0}],
 "tags": [], "missing": {}}
```
`plan`, `evaluation`, `trace` and `scopes` are `null` when their source is missing. Unknown id: HTTP 404 `{"error": "unknown case_id"}`.

## GET /api/samples
`{"rows": [{"case_id": "case_01", "allocation_match": true, "expected_allocations": [{"ad_variant_id": "ad_12", "scope_id": "scope_110", "allocation_usd": 55.0}], "got_allocations": [...], "expected_unallocated": 15.0, "got_unallocated": 15.0}], "missing": {}}`
`dataset/sample_output.csv` (expected) vs `code/artifacts/sample_run_llm.csv` (got); allocations sorted by (scope, ad). `rows` is `null` if either file is missing.
