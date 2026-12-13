# CampaignIQ — Campaign Budget Agent (HackerRank Orchestrate, December 2026)

An agent that decides where each client's remaining campaign budget should go. For each of the 500 marketing requests it picks the ads to fund, the eligible placements (scopes) and the amounts, while respecting the client's secondary-metric limit, spend caps and the evidence cutoff (`as_of`). Unsupported money is left unallocated, and the plan explains what would release it. Where a request calls for it, the agent also recommends creative edits, explains completed A/B tests, and proposes follow-up tests with costs and timing.

## Quick start

Requirements: Python 3.12+, and a Gemini API key (free tier works). A Groq key is optional and is only used as a text fallback.

```powershell
# from the repository root
copy code\.env.example code\.env      # then put your GEMINI_API_KEY (and optional GROQ_API_KEY) in code\.env
.\start.bat                           # venv + deps, then opens the dashboard (generates results only if missing)
.\start.bat run                       # regenerate output.csv with the agent, evaluate, then open the dashboard
```

Manual steps (any OS):

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r code/requirements.txt      # use .venv/bin/python on macOS/Linux
.venv/Scripts/python code/scripts/build_creative_catalog.py       # one-time, cached (committed in code/artifacts/)
.venv/Scripts/python code/main.py --workers 4 --resume            # writes output.csv at the repo root
.venv/Scripts/python code/evaluation/main.py                      # writes evaluation/evaluation.md and usage_report.md
```

**One command to reproduce `output.csv`:** `.venv/Scripts/python code/main.py --workers 4 --resume`

Other modes: `--resume` continues an interrupted run under the same run id, `--redo case_1,case_2` (or `@file`) re-plans selected cases within a resumed run, `--redo-fallbacks` re-plans cases whose LLM stages fell back, `--sample` runs the 37 worked samples (written to `code/artifacts/sample_run_llm.csv`), `--offline` runs the deterministic path with no LLM, `--cases case_36,case_37` runs selected cases, and `--limit N` runs the first N requests.

Tests and lint: `.venv/Scripts/python -m pytest code/tests -q` and `.venv/Scripts/python -m ruff check code`.

## Results (final submitted run)

| Measure | Result |
| --- | --- |
| Scored requests | 500 rows, 0 validator issues (contract, budget, caps, eligibility, cutoff, citations) |
| Evaluator verdicts | **499 PASS, 1 WARN, 0 FAIL** (`evaluation/evaluation.md`) |
| Worked samples, allocations and unallocated | 37/37 exact |
| Worked samples, decision metrics | 270/270 (value, status, meets_limit) |
| Worked samples, analyzed / proposed tests / creatives | 2/2, 7/7, 7/7; 0/30 unrequested creatives |
| Worked samples, citations | 94.8% recall, 99.3% precision (source_id overlap) |
| Tokens and cost | 4.60M tokens (9.2k per request) over 1,304 calls; $0 on the free tier, about $2.44 at paid list prices (`evaluation/usage_report.md`) |

The single WARN (case_412) has been reviewed: it is the valid control version of the assignment trap below (roster reconciliation confirms the treatment batches were randomized), so promoting the edit without a new test is correct; the evaluator's generic "asks about a test" rule flags it anyway.

## Evidence traps the agent handles

These patterns in the dataset change the right answer. Each is detected by code and explained in the plan:

- **Cutoff and pending results.** Reports after `as_of` are invisible, and a NULL count with `settles_on` is pending. Pending secondaries never fund a pair.
- **Ineligible audiences and closed scopes.** Strong numbers from an ineligible scope (e.g. a different audience or language setting) are never funded.
- **Ad caps below scope caps.** The leftover scope room goes to the next-best passing ad.
- **Future-dated limits.** "Next release" limits effective after the decision deadline are not applied.
- **The portion of the video that actually ran.** A/B deliveries of a cut only showed a window of the original video. The agent cites timestamps inside that window and describes what viewers actually saw (`agent/playback.py`).
- **Non-randomized refill deliveries.** A treatment arm padded by an audience-expansion refill is compared on its randomized blocks only. The pooled lift is not credited, and the follow-up test fixes the assignment (`agent/ab_validity.py`).
- **Conditional test requests.** "Recommend a test only if the current cohort has a settled count of zero" is evaluated against the latest visible report: a test is proposed only when the condition holds.
- **Test quotes in records.** Per-arm prices, fees, sample sizes, assignment rates and review days stated in signed limit records are parsed. Code computes cost, budget fit, result date and deadline fit.
- **Isolated vs. bundled changes.** An element is credited only when the A/B test isolates it.

## How it works

```text
request ─► DataStore (cutoff-aware) ─► evidence pack ─► INTERPRET (Gemini) ─► validated overrides
                                                                                   │
output row ◄─ VALIDATE/REPAIR ◄─ COMPOSE (Gemini) ◄─ tools (A/B, segments, creatives) ◄─ OPTIMIZER (code)
```

1. **Retrieve evidence (deterministic tools, `agent/tools.py`).** Tools return the brief, the case scopes (eligibility and caps), pooled per-(ad, scope) performance, ad limits with their history, completed A/B tests with both arms, video segment drop-off and CTA clicks, creative details and peer benchmarks. Only records with `reported_on <= as_of` are visible, and only the latest per delivery and metric. A NULL count with `settles_on` set is *pending*. Every tool call is recorded in the case trace.
2. **Interpret (LLM).** Gemini reads the question, the brief and a compact evidence pack. It returns structured *overrides* when the question changes the default constraints: a closed market, a value per unit stated only in the text, a minimum confirmed-outcome threshold, a creative required by placement approval, language checks. It also says what extra evidence the write-up needs and parses any test prices. Each override must cite a source. `agent/overrides.py` drops any override whose source is unknown, invisible at the cutoff, from another case, or (for question-text claims) not actually stated in the question.
3. **Solve (deterministic, `agent/optimizer.py`).** Every eligible (ad, scope) pair whose secondary metric is *confirmed* within the limit is ranked by the client's objective: lowest cost per outcome, most confirmed outcomes per $, or highest net value per $. Each pair is filled up to min(ad cap, remaining scope room, remaining budget). This pair-level greedy rule reproduces **all 37 worked sample allocations** exactly, including the cases where an ad cap binds below the scope cap and the leftover room goes to the next-best ad. Ad limits that take effect after the decision deadline are not applied (see `docs/decisions.md`).
4. **Inspect creatives (VLM, cached).** `scripts/build_creative_catalog.py` runs one Gemini pass over every image and video in `dataset/media`. It records timestamped shot lists, on-screen text, when the product, demo or app first appears, the CTA moment and the opening scene, and saves the result in `code/artifacts/creative_catalog.json`. Plans cite these exact timestamps, image details and copy lines.
5. **Compose (LLM).** Gemini writes the creative recommendations, comparisons (analyzed findings and proposed tests with a decision rule), evidence details and a short rationale, using only numbers that code computed. Test cost, `available_for_test_usd`, `fits_budget` and `fits_deadline` are computed in code from the prices the request gives or a visible signed quote record states (with sample size, delivery and review days, and the result date).
5b. **Required outputs.** When the question explicitly asks for a test or a creative recommendation (detected from its phrasing in `agent/signals.py`, or flagged by the interpret stage), the compose stage must return one. A missing item gets one targeted re-prompt, then a deterministic, traced fallback: a one-element test built from the funded ad, or the best-engagement segment / copy line as the creative recommendation. Numbers derived by code (totals, caps, per-arm affordability) are also accepted by the grounding check.
6. **Validate and repair (`agent/validator.py`, `agent/compose_merge.py`).** Checks cover the exact output contract, the budget reconciliation, eligible scopes only, scope and ad caps, the secondary limit for funded pairs, and every cited `source_id` existing and being visible by `as_of`. LLM text containing a number that isn't in the evidence pack is rejected. Any failure gets one repair re-prompt; if that fails, the deterministic text for that field is used. Allocations and metrics always come from code.

### How comparisons are used

- **Completed A/B tests** (`ab_tests.sqlite`): each arm is pooled from its assigned deliveries. Deliveries that were not randomly assigned (refill or audience-expansion batches, or a different scope) are excluded, and the comparison is reported on the randomized blocks (`agent/ab_validity.py`). The finding reports each arm's spend, qualifying outcomes, cost per outcome, the secondary rate with its counts, and whether it met the limit or is still pending. A specific creative element is credited only when the test isolates it, meaning that element alone changed while audience, placement, offer and spend were held fixed. Otherwise the result is attributed to the full ad, and a follow-up test is proposed that changes only the element in question.
- **Proposed tests**: these state the arms, the single element varied, what is held fixed, and a decision rule on both the primary and secondary metric. When the request gives prices, they also include the estimated cost of both arms plus fees, the budget left after rollout, whether the test fits that budget and, when a result date is given, whether delivery plus reporting finishes in time. Proposed tests never change today's allocation, and `unallocated_budget_usd` is computed from rollout alone.
- **Peer ads** are used as a benchmark only when the goal, audience and measurement window are comparable. Otherwise they serve only as creative ideas.

## Evaluator (`code/evaluation/`)

`python code/evaluation/main.py` reviews the full scored run (`output.csv` plus the per-case traces in `code/traces/scored/`) and gives **one verdict per case** (PASS / WARN / FAIL) in `evaluation/evaluation.md`:

- **Evidence:** the trace shows the brief and the case scopes were retrieved. Every cited source exists, is visible by `as_of`, and belongs to the case's scopes or campaign. The reports behind funded pairs are cited.
- **Reasoning:** decision metrics are recomputed from the raw records and must agree, and pending results must not be reported as confirmed. Analyzed comparisons must reference real tests with both arms belonging to the case. Single-element credit where the test changed several elements is flagged. Proposed tests must be complete, with cost and feasibility fields when the request gives prices. Cited timestamps must fall inside the case's played video window (whole-second rounding allowed) or, without segment data, within the catalogued video duration.
- **Decision:** eligible scopes only, caps respected, budget reconciled, every funded pair confirmed within the secondary limit, and ranking sanity: no better unfunded pair with spare room, unless a cited override explains it.
- **Sample scoring:** the 37 worked samples are scored against `dataset/sample_output.csv` on allocations, unallocated amount, metric values, comparisons, creatives and citation overlap.
- `--llm-judge` optionally adds a Gemini grade of whether the rationale and findings follow from the cited evidence.

`evaluation/usage_report.md` is generated from the usage ledger of the final run. It lists models, call counts, cache hits, input and output tokens, averages per request, and the estimated cost.

## Dashboard (`code/dashboard/`)

`python code/dashboard/server.py --open` serves a read-only dashboard at `http://127.0.0.1:8765`. It needs no extra dependencies (Python standard library and vanilla JS, no CDN) and reads only shipped artifacts: `output.csv`, `traces/scored/`, `evaluation/evaluation.json` and the dataset. Views: run overview, the 500-case table with search and filters, case detail (plan, metrics, comparisons, creatives, evidence, evaluator checks, trace timeline), samples, and evaluation and usage. It binds to localhost, is GET-only and refuses path traversal. The endpoints are listed in [`dashboard/API.md`](dashboard/API.md). The evaluator writes `evaluation.json` on every run, alongside the markdown reports. `start.bat` sets up the environment and opens the dashboard; `start.bat run` regenerates the results first.

## Traces

`code/traces/scored/<case_id>.json` holds one trace per scored request: every tool call with the source IDs returned, every LLM call with provider, model, token counts, latency and cache hit, the overrides proposed, applied and dropped (with reasons), validator issues and the final row. `run_manifest.json` records the run ID, timestamps, git commit, models, prompt versions and counts. Prompts are versioned in `agent/prompts/`, and each trace stores prompt hashes rather than full prompts.

## Configuration (`code/.env`, template `code/.env.example`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | — | Gemini key (required for LLM mode) |
| `GEMINI_MODEL` / `GEMINI_VISION_MODEL` | `gemini-3.5-flash` | text and vision models |
| `GEMINI_FALLBACK_MODEL` | `gemini-3.5-flash-lite,gemini-3.1-flash-lite` | comma-separated Gemini pool tried in order (each model has its own free-tier quota) |
| `GROQ_API_KEY` / `GROQ_MODEL` | — / `openai/gpt-oss-120b,qwen/qwen3.8-27b` | optional text-only fallback pool |
| `GEMINI_RPM`, `GROQ_RPM` | 8 / 25 | client-side rate limits (free tier) |
| `LLM_MAX_RETRIES` | 6 | backoff retries on 429/5xx, honouring Retry-After |
| `CAMPAIGNIQ_DATASET_DIR` | `<repo>/dataset` | dataset location (environment variable), e.g. when `code.zip` is extracted outside the repository |

Responses are cached in `code/.cache/llm_cache.sqlite`, keyed by a content hash, so reruns cost 0 tokens. Each model has its own rate limiter. A model whose daily quota is exhausted is skipped for the rest of the run, and the next model in the pool takes over.

## Reproducibility and nondeterminism

- All numbers (allocations, metrics, test costs) are deterministic. The LLM only affects overrides that pass validation, and the wording of text fields.
- LLM calls use temperature 0.1, but Gemini output is not bit-for-bit reproducible across runs. The response cache makes reruns on the same machine identical. To reproduce the submitted run exactly, keep `code/.cache/` (the cache is not shipped because it is large and machine-local).
- Model availability changes over time (Gemini 2.5 models are already retired for new keys). Models are configured through environment variables.
- `--offline` gives a fully deterministic, LLM-free baseline. Its allocations equal the LLM run's except in the 23 cases where a validated, cited override applies.
- **How the submitted run was produced.** Free-tier daily quotas (gemini-3.5-flash allows 20 requests/day) did not allow all 500 cases in one sitting, so the run uses one run id across resumed segments (`--resume`). Cases whose LLM stages had fallen back after quota exhaustion, and cases affected by later trap fixes, were re-planned with `--redo @file` / `--redo-fallbacks`. The final `output.csv` therefore mixes prompt versions v2–v5 by case. Each trace records the model and the prompt hash it actually used, and `usage_report.md` counts every call of the run id. The creative catalog was built once beforehand (about 100 Gemini vision calls) and is not part of that run id.
- To rerun everything from scratch on the final prompts: delete `code/.cache/` and `code/traces/scored/`, then run `python code/main.py --workers 8` (about 1,100 calls; expect to resume across days on the free tier).

## Repository layout

```text
start.bat              one-click launcher (Windows)
code/main.py           agent entry point
code/agent/            data, metrics, optimizer, tools, LLM client, planner, validator, writer, prompts
code/evaluation/       evaluator + generated evaluation.md and usage_report.md
code/scripts/          creative catalog builder, redo-list builder, submission packager
code/dashboard/        read-only local dashboard (stdlib server + static UI)
code/artifacts/        creative catalog (cached VLM output)
code/traces/           per-case agent traces from the final run
code/tests/            pytest suite
docs/                  PRD, architecture, phases, decisions, build log
```
