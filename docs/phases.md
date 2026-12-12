# Phases — HackerRank Orchestrate Dec 2026: Campaign Budget Agent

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

## Phase 5 — Full run, packaging and docs
- Full 500-case LLM run, then `start.bat`, the solution README, `code.zip`, `output.csv` and `chat_transcript.zip` (`log.txt` + `agent-trace.zip`).
- **Success:** every SUBMISSION.md check passes. Upload only with explicit user approval.

## Remaining / next
- Status 2026-12-12: 60 tests pass, ruff clean, offline 37/37 sample allocations, start.bat verified offline.
- Next (needs keys): build the creative catalog, then an LLM run on the 37 samples. Tune prompts and the number-grounding strictness against the evaluator's sample scores (proposed-test and creative presence are currently 0/7 offline), then the full 500-case run.
- Then: solution README, code.zip, chat_transcript.zip (log.txt + agent-trace.zip).
- Needs from the user: GEMINI_API_KEY and GROQ_API_KEY in .env, and confirmation of the git author identity (commits are held).

## Notes
- If a phase runs long, the plan shifts. Don't ship unfinished work to keep to a schedule.
