# CampaignIQ — Campaign Budget Agent (HackerRank Orchestrate, December 2026)

An agent that decides where each client's remaining campaign budget should go. For each of the 500 marketing requests it picks the ads to fund, the eligible placements (scopes) and the amounts, while respecting the client's secondary-metric limit, spend caps and the evidence cutoff (`as_of`). Unsupported money is left unallocated, and the plan explains what would release it. Where a request calls for it, the agent also recommends creative edits, explains completed A/B tests, and proposes follow-up tests with costs and timing.

## Quick start

Requirements: Python 3.12+, and a Gemini API key (free tier works). A Groq key is optional and is only used as a text fallback.

```powershell
# from the repository root
copy code\.env.example code\.env      # then put your GEMINI_API_KEY (and optional GROQ_API_KEY) in code\.env
.\start.bat                           # venv + deps + creative catalog + full run + evaluator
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

Other modes: `--sample` runs the 37 worked samples (written to `code/artifacts/sample_run_llm.csv`), `--offline` runs the deterministic path with no LLM, `--cases case_36,case_37` runs selected cases, and `--limit N` runs the first N requests.

Tests and lint: `.venv/Scripts/python -m pytest code/tests -q` and `.venv/Scripts/python -m ruff check code`.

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
5. **Compose (LLM).** Gemini writes the creative recommendations, comparisons (analyzed findings and proposed tests with a decision rule), evidence details and a short rationale, using only numbers that code computed. Test cost, `available_for_test_usd`, `fits_budget` and `fits_deadline` are computed in code from the prices the request gives.
5b. **Required outputs.** When the question explicitly asks for a test or a creative recommendation (detected from its phrasing in `agent/signals.py`, or flagged by the interpret stage), the compose stage must return one. A missing item gets one targeted re-prompt, then a deterministic, traced fallback: a one-element test built from the funded ad, or the best-engagement segment / copy line as the creative recommendation. Numbers derived by code (totals, caps, per-arm affordability) are also accepted by the grounding check.
6. **Validate and repair (`agent/validator.py`, `agent/compose_merge.py`).** Checks cover the exact output contract, the budget reconciliation, eligible scopes only, scope and ad caps, the secondary limit for funded pairs, and every cited `source_id` existing and being visible by `as_of`. LLM text containing a number that isn't in the evidence pack is rejected. Any failure gets one repair re-prompt; if that fails, the deterministic text for that field is used. Allocations and metrics always come from code.

### How comparisons are used

- **Completed A/B tests** (`ab_tests.sqlite`): both arms are pooled from their assigned deliveries. The finding reports each arm's spend, qualifying outcomes, cost per outcome, the secondary rate with its counts, and whether it met the limit or is still pending. A specific creative element is credited only when the test isolates it, meaning that element alone changed while audience, placement, offer and spend were held fixed. Otherwise the result is attributed to the full ad, and a follow-up test is proposed that changes only the element in question.
- **Proposed tests**: these state the arms, the single element varied, what is held fixed, and a decision rule on both the primary and secondary metric. When the request gives prices, they also include the estimated cost of both arms plus fees, the budget left after rollout, whether the test fits that budget and, when a result date is given, whether delivery plus reporting finishes in time. Proposed tests never change today's allocation, and `unallocated_budget_usd` is computed from rollout alone.
- **Peer ads** are used as a benchmark only when the goal, audience and measurement window are comparable. Otherwise they serve only as creative ideas.

## Evaluator (`code/evaluation/`)

`python code/evaluation/main.py` reviews the full scored run (`output.csv` plus the per-case traces in `code/traces/scored/`) and gives **one verdict per case** (PASS / WARN / FAIL) in `evaluation/evaluation.md`:

- **Evidence:** the trace shows the brief and the case scopes were retrieved. Every cited source exists, is visible by `as_of`, and belongs to the case's scopes or campaign. The reports behind funded pairs are cited.
- **Reasoning:** decision metrics are recomputed from the raw records and must agree, and pending results must not be reported as confirmed. Analyzed comparisons must reference real tests with both arms belonging to the case. Single-element credit where the test changed several elements is flagged. Proposed tests must be complete, with cost and feasibility fields when the request gives prices. Cited timestamps must exist in the segment data or the creative catalog.
- **Decision:** eligible scopes only, caps respected, budget reconciled, every funded pair confirmed within the secondary limit, and ranking sanity: no better unfunded pair with spare room, unless a cited override explains it.
- **Sample scoring:** the 37 worked samples are scored against `dataset/sample_output.csv` on allocations, unallocated amount, metric values, comparisons, creatives and citation overlap.
- `--llm-judge` optionally adds a Gemini grade of whether the rationale and findings follow from the cited evidence.

`evaluation/usage_report.md` is generated from the usage ledger of the final run. It lists models, call counts, cache hits, input and output tokens, averages per request, and the estimated cost.

## Traces

`code/traces/scored/<case_id>.json` holds one trace per scored request: every tool call with the source IDs returned, every LLM call with provider, model, token counts, latency and cache hit, the overrides proposed, applied and dropped (with reasons), validator issues and the final row. `run_manifest.json` records the run ID, timestamps, git commit, models, prompt versions and counts. Prompts are versioned in `agent/prompts/`, and each trace stores prompt hashes rather than full prompts.

## Configuration (`code/.env`, template `code/.env.example`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | — | Gemini key (required for LLM mode) |
| `GEMINI_MODEL` / `GEMINI_VISION_MODEL` | `gemini-3.5-flash` | text and vision models |
| `GEMINI_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | second Gemini model (separate quota) tried before Groq |
| `GROQ_API_KEY` / `GROQ_MODEL` | — / `openai/gpt-oss-120b` | optional text fallback |
| `GEMINI_RPM`, `GROQ_RPM` | 8 / 25 | client-side rate limits (free tier) |
| `LLM_MAX_RETRIES` | 6 | backoff retries on 429/5xx, honouring Retry-After |

Responses are cached in `code/.cache/llm_cache.sqlite`, keyed by a content hash, so reruns cost 0 tokens.

## Reproducibility and nondeterminism

- All numbers (allocations, metrics, test costs) are deterministic. The LLM only affects overrides that pass validation, and the wording of text fields.
- LLM calls use temperature 0.1, but Gemini output is not bit-for-bit reproducible across runs. The response cache makes reruns on the same machine identical. To reproduce the submitted run exactly, keep `code/.cache/` (the cache is not shipped because it is large and machine-local).
- Model availability changes over time (Gemini 2.5 models are already retired for new keys). Models are configured through environment variables.
- `--offline` gives a fully deterministic, LLM-free baseline with the same allocations.

## Repository layout

```text
start.bat              one-click launcher (Windows)
code/main.py           agent entry point
code/agent/            data, metrics, optimizer, tools, LLM client, planner, validator, writer, prompts
code/evaluation/       evaluator + generated evaluation.md and usage_report.md
code/scripts/          creative catalog builder
code/artifacts/        creative catalog (cached VLM output)
code/traces/           per-case agent traces from the final run
code/tests/            pytest suite
docs/                  PRD, architecture, phases, decisions, build log
```
