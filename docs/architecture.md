# Architecture — HackerRank Orchestrate Dec 2026: CampaignIQ (Campaign Budget Agent)

## Tech stack

- Language: Python 3.12 (project-local `.venv`)
- LLM providers: Google Gemini (primary; text + vision/video) via `google-genai`; Groq (fallback for text tasks) via `groq`. Both are configured through environment variables (`.env`, template in `code/.env.example`).
- Storage: the read-only SQLite and CSV inputs in `dataset/`. The LLM response cache is local SQLite at `code/.cache/llm_cache.sqlite` (git-ignored). The creative catalog cache is `code/artifacts/creative_catalog.json`, committed so runs are reproducible.
- Key libraries: `google-genai`, `groq`, `python-dotenv`, `imageio-ffmpeg` (bundled ffmpeg binary for video frame extraction, no system install), `Pillow`, `pytest`, `ruff`.

## Folder structure

```text
<repo root>
├── start.bat                 one-click launcher: venv, deps, checks, full run
├── output.csv                generated (git-ignored)
├── log.txt                   development transcript (git-ignored, append-only)
├── dataset/                  official inputs (untouched)
└── code/
    ├── main.py               entry point: python code/main.py [--cases ...] [--sample] [--offline]
    ├── requirements.txt
    ├── .env.example
    ├── README.md             solution README (setup, reproduce command, design, nondeterminism)
    ├── agent/
    │   ├── config.py         env-driven settings
    │   ├── data.py           DataStore: loads CSVs, briefs, SQLite; cutoff-aware accessors
    │   ├── metrics.py        per (ad, scope) pooled metrics, statuses, limit checks
    │   ├── optimizer.py      greedy constrained allocator (scope caps, ad caps, budget)
    │   ├── tools.py          agent tools (brief, scopes, performance, limits, A/B, video segments, creatives, peers, test cost)
    │   ├── llm.py            provider abstraction: Gemini → Groq fallback, retries, RPM limiter, cache, usage ledger
    │   ├── creative.py       VLM creative inspection (images, video via Gemini or ffmpeg frames), cached catalog
    │   ├── prompts/          versioned prompt templates (interpret, compose)
    │   ├── planner.py        per-case orchestration: evidence → interpret → solve → compose → validate
    │   ├── overrides.py      validates LLM overrides (cited, visible, in-case, claim present in the question)
    │   ├── signals.py        deterministic request-signal detection (test, creative, brief) and a regex test-pricing parser
    │   ├── required_outputs.py required-output logic, derived figures and deterministic fallback test/creative builders
    │   ├── playback.py       played video window per delivery + catalog shots/text inside it; timestamp checks
    │   ├── ab_validity.py    flags non-randomized A/B deliveries (refill/audience expansion); randomized-only arm metrics
    │   ├── compose_merge.py  sanitizes LLM text (number grounding, known IDs) and merges it into the deterministic row
    │   ├── trace.py          CaseTrace: per-case step log, timezone-aware, atomic writes
    │   ├── pipeline_offline.py deterministic composition (offline mode and per-stage fallback)
    │   ├── validator.py      deterministic output contract and constraint checks, auto-repair
    │   └── writer.py         output.csv writer (exact header, compact JSON, UTF-8, LF)
    ├── scripts/build_creative_catalog.py  one-time cached VLM pass over every creative (parallel, resumable)
    ├── scripts/build_redo_list.py         lists cases to re-plan (LLM fallbacks, playback windows, record pricing)
    ├── scripts/package_submission.py      builds and verifies code.zip, output.csv, chat_transcript.zip
    ├── dashboard/            read-only local dashboard: server.py (stdlib), data.py, API.md, static/ (vanilla JS UI)
    ├── evaluation/
    │   ├── main.py           evaluator CLI (checks.py, sample_scoring.py, usage.py, judge.py)
    │   ├── evaluation.md     generated: one verdict per scored case
    │   └── usage_report.md   generated: tokens, calls and cost from the run ledger
    ├── traces/               generated per-case agent traces (JSON), shipped in code.zip
    ├── artifacts/            committed caches (creative catalog)
    └── tests/                pytest unit tests
```

## Data flow (per request)

1. **Load**: `DataStore` reads the request row, its campaign brief and its case scopes. Every accessor takes `as_of`. A record counts as visible only when `reported_on <= as_of`, and only the latest visible report per (delivery, metric) is used. A report with `settles_on` set and a NULL count means pending.
2. **Evidence pack (deterministic tools)**: for each scope × ad, pool the visible deliveries. Compute spend, outcomes, cost per outcome, outcomes per $, net value, and the secondary rate with its numerator and denominator. Each value gets a status (`confirmed`, `pending`, `unavailable`, `partial_window`) and a `meets_limit` value. Also collect ad limits (effective vs reported dates), A/B tests and their arms, video segment metrics, peer benchmarks, and the creative catalog entries.
3. **Interpret (LLM)**: Gemini reads the question, the brief and a compact evidence pack. It returns structured JSON: constraint overrides, each with a reason and a source ID. Examples: exclude scopes or ads named as closed or unapproved, the value per unit given in the question text, a minimum confirmed-outcome threshold, which limit applies by date, a creative requirement, language checks. It also returns which creatives or comparisons need inspection and whether a test proposal is requested, along with its prices and deadline.
4. **Solve (deterministic)**: the greedy allocator ranks every eligible, limit-passing (ad, scope) pair by the objective. It fills each pair up to min(ad cap, remaining scope room, remaining budget). Unsupported money stays unallocated. Test costs are kept separate from rollout.
5. **Required outputs**: `required_outputs = interpret needs OR request signals` goes into the compose pack. After compose and repair, a missing proposed test or creative recommendation gets one targeted re-prompt, then a deterministic fallback (traced). Repairs merge over the first output (`keep_valid`), and number grounding also accepts code-derived figures (totals, caps, per-arm affordability).
5b. **Compose (LLM)**: Gemini, given the computed numbers (it never invents numbers), writes `creative_recommendations`, `comparisons` (analyzed arms and proposed designs with a decision rule and cost/feasibility), the evidence-ref details and the rationale.
6. **Validate and repair (deterministic)**: schema, budget reconciliation, eligible scopes only, caps, the secondary limit for funded pairs, every `source_id` existing and visible by `as_of`, and test feasibility arithmetic. If something fails, re-prompt once and then fall back to a deterministic composition.
7. **Trace and write**: a per-case trace (tool calls, LLM calls with token usage, overrides, validator results) goes to `code/traces/`, and the row goes to `output.csv`.

## LLM layer

- Provider chain for text: Gemini (`GEMINI_MODEL`) → Groq (`GROQ_MODEL`) when Gemini fails after retries or a quota is exhausted. Vision and video go through Gemini only (`GEMINI_VISION_MODEL`).
- Exponential backoff with jitter, honouring Retry-After on 429/5xx. A client-side RPM limiter per provider (`*_RPM`). A content-hash response cache, so reruns cost 0 tokens. JSON-mode output with schema validation and a single repair retry.
- A usage ledger (JSONL) records every call: provider, model, input/output tokens, latency and cache hits. It feeds `usage_report.md`.
- `--offline` mode runs the deterministic path only, for tests and CI. The submitted run uses the LLM.
- Guardrails: LLM overrides are dropped unless cited and grounded in the question or the records. LLM text is kept only if every number in it appears in the evidence pack. Allocations, metrics and test-cost arithmetic always come from code. Every ledger row carries the run_id.

## Deployment / how it runs

Local only. `start.bat` (Windows) checks Python, creates `.venv`, installs `code/requirements.txt`, checks `.env` keys and the dataset, then runs `python code/main.py` and opens the results. `python code/evaluation/main.py` produces the evaluation reports.

## Evidence-trap handling (added 2026-12-13)

- **Played window**: A/B deliveries of a cut only show part of the original video. `playback.py` derives the window from the visible segment rows, the compose pack carries what viewers saw, and timestamps outside the window are repaired or dropped.
- **Assignment validity**: `ab_validity.py` excludes refill or audience-expansion deliveries from A/B arm comparisons, and the follow-up test fixes the assignment.
- **Conditional tests**: "only if the current cohort has a settled count of zero" is evaluated against the latest visible outcome report.
- **Record-sourced test quotes**: prices, fees, sample sizes, assignment rates and review days are parsed from visible limit records, and cost, result date and fit are computed in code.
- **Run continuity**: `--resume` keeps one run id across interrupted segments, the manifest is written at start, and `--redo` / `--redo-fallbacks` re-plan selected cases. The model pool skips models whose daily quota is exhausted.

## Dashboard (added 2026-12-13)

`code/dashboard/server.py` (Python standard library) loads `output.csv`, the scored traces, `evaluation/evaluation.json` and the dataset once at startup, and serves a GET-only JSON API (`/api/summary`, `/api/cases`, `/api/cases/<id>`, `/api/samples`, `/api/health`) plus a static vanilla-JS UI. It binds to 127.0.0.1 and is path-traversal safe. Missing sources degrade to null sections. `start.bat` launches it.

