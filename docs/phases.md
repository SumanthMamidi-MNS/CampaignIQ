# Phases — HackerRank Orchestrate Dec 2026: CampaignIQ (Campaign Budget Agent)

Living plan, focused on completion. Results are announced 2026-12-15.

## Phase 0 — Understand and set up ✅ (2026-12-12)
- Read the PRD and all repo docs, schemas and samples. Repo checked out in the project folder on `feature/campaign-agent`.
- Derived the core allocation rule. A deterministic baseline reproduces **37/37** sample allocations.
- PRD extended (user-approved), log.txt started, architecture and decisions written.

## Phase 1 — Deterministic core ✅ (2026-12-12)
- `data.py`, `metrics.py`, `optimizer.py`, `validator.py`, `writer.py` and an offline pipeline in `main.py`.
- **Success:** offline run writes a contract-valid `output.csv` (500 rows), matches 37/37 sample allocations and unallocated amounts, and pytest + ruff pass.

## Phase 2 — LLM and creative layer ✅ code done (2026-12-12; live calls untested, no keys yet)
- `llm.py` (Gemini → Groq, retries, RPM limiter, cache, usage ledger), `creative.py` (image and video inspection, cached catalog), `.env.example`.
- **Success:** unit tests with mocked providers pass; a live smoke call works once keys are present.

## Phase 3 — Agent orchestration ✅ code done (2026-12-12; mock-tested only)
- `tools.py`, `prompts/`, `planner.py` (interpret → solve → compose → validate), per-case traces.
- **Success:** on the 37 samples, allocations stay at 37/37, and comparisons, creatives and rationale are populated where the request asks. Traces are written.

## Phase 4 — Evaluator ✅ code done (2026-12-12; offline run: 414 PASS / 86 WARN / 0 FAIL)
- `evaluation/main.py`: sample scoring vs expected (allocations, metric values, comparisons, refs overlap) and per-case checks for evidence, reasoning and decision on the scored run. It writes `evaluation.md` (one verdict per case) and `usage_report.md`.
- **Success:** the reports are generated from a real run.

## Phase 5 — Full run, packaging and docs (in progress)
- Full 500-case LLM run, then `start.bat`, the solution README, `code.zip`, `output.csv` and `chat_transcript.zip` (`log.txt` + `agent-trace.zip`).
- **Success:** every SUBMISSION.md check passes. Upload only with explicit user approval.

## Remaining / next
- Status 2026-12-13 (IST): 101 tests pass, ruff clean. Live LLM sample run: 37/37 allocations, 270/270 metrics, 7/7 proposed tests and 7/7 creatives where expected, 0 unrequested, citations 95% recall / 99% precision.
- Creative catalog built (91 media files). Model pool: gemini-3.5-flash → 3.5-flash-lite → 3.1-flash-lite → Groq gpt-oss-120b → qwen3.8 (3.5-flash free tier is 20 requests/day).
- Full run done (run-20261212T164227Z): 500 rows, 0 validator issues; evaluator 468 PASS / 24 WARN / 8 FAIL. Every evidence, metric, budget, cap and eligibility check passes on all 500.
- Found and fixed (prompts v3, mock-tested): citations outside the played video window (cut deliveries), and test quotes or deadlines that live in ad-limit records.
- 62 cases fell back to deterministic text because all free daily quotas ran out. A redo of 112 affected cases is scheduled automatically after the Gemini reset (08:00 UTC, 2026-12-13), followed by a refreshed sample run and the evaluator.
- Next: run the evaluator on the full run, fill in the README results, run code/scripts/package_submission.py (code.zip, output.csv, chat_transcript.zip), then final verification and commit. Optional last: a small read-only trace viewer for the interview demo.
- Upload only with explicit user approval.

## Notes
- If a phase runs long, the plan shifts. Don't ship unfinished work to keep to a schedule.
