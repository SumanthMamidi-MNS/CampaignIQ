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

## Phase 5 — Full run, packaging and docs ✅ (2026-12-13)
- Full 500-case LLM run, then `start.bat`, the solution README, `code.zip`, `output.csv` and `chat_transcript.zip` (`log.txt` + `agent-trace.zip`).
- **Success:** every docs/challenge/SUBMISSION.md check passes. Upload only with explicit user approval.

## Phase 6 — Dashboard ✅ (2026-12-13)
- Read-only local dashboard (stdlib server + vanilla JS) over the shipped artifacts: overview, cases, case detail with trace timeline, samples, evaluation. Verified in the browser at desktop and mobile widths; start.bat opens it.

## Phase 7 — Dashboard v2 redesign ✅ (2026-12-16)
- Research-backed spec (docs/dashboard_design.md) implemented in code/dashboard/static: inverted-pyramid Overview, aligned 12-column grid, no donut, thin same-ramp bars, overflow-free tables, collapsible evaluator rail, dark/light theme. Checked at 1440/1280/1024/768/390.

## Remaining / next
- Final (2026-12-13): evaluator 499 PASS / 1 WARN (reviewed false positive) / 0 FAIL on 500 cases. Samples: 37/37 allocations, 270/270 metrics, 7/7 tests, 7/7 creatives, 0/30 unrequested. 147 tests pass, ruff clean.
- Submission files built and verified (19/19 packager checks) in submission/: code.zip, output.csv, chat_transcript.zip.
- Remaining: (1) rebuild chat_transcript.zip after this coding session closes so agent-trace.zip holds the complete session; (2) push feature/campaign-agent to the CampaignIQ repo, with user approval; (3) upload to HackerRank, with user approval; (4) ✅ dashboard built (2026-12-13): code/dashboard, launched by start.bat.

## Notes
- If a phase runs long, the plan shifts. Don't ship unfinished work to keep to a schedule.
