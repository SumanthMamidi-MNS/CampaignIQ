# CampaignIQ

**An evidence-grounded agent that decides where a marketing agency's next ad dollar should go.**

Built for the HackerRank Orchestrate challenge (December 2026). Across 500 client requests from 30 campaigns, CampaignIQ:

- picks which ads to fund, in which eligible placements, and for how much;
- protects each client's secondary-metric limit, spend caps and evidence cutoff;
- leaves unsupported money unallocated and says what would release it;
- explains completed A/B tests, recommends creative edits citing exact timestamps, image details or copy lines, and proposes follow-up tests with cost and timing.

An evaluator then checks every decision against the raw records.

## Results

| | |
| --- | --- |
| Scored requests | 500 plans, 0 contract or constraint violations |
| Evaluator verdicts | **499 PASS · 1 WARN (reviewed) · 0 FAIL** |
| Worked samples | 37/37 allocations · 270/270 metrics · 7/7 tests · 7/7 creatives |
| Cost | ~9.2k tokens per request; $0 on the free tier (~$2.44 for all 500 at paid list prices) |

## How it works

```text
request ─► cutoff-aware evidence tools ─► LLM interprets the question ─► validated, cited overrides
                                                                              │
plan ◄─ validate & repair ◄─ LLM writes the reasoning ◄─ creative/A-B tools ◄─ deterministic optimizer
```

Code computes every number: metrics, allocations, test costs and dates. The LLM (Gemini, with Groq as a text fallback) reads the question for constraints and writes the comparisons, creative recommendations and rationale. Guardrails keep it honest: every override must cite a record, every number it writes must exist in the evidence, and every citation must be visible at the cutoff.

The agent also detects the dataset's evidence traps: pending results, ineligible audiences, ad caps below scope caps, the portion of a video that actually played, non-randomized refill deliveries in A/B tests, conditional test requests, and test quotes hidden in signed records.

## Quick start

```powershell
copy code\.env.example code\.env   # add GEMINI_API_KEY (and optional GROQ_API_KEY)
.\start.bat                        # sets up .venv, installs deps, runs the agent and the evaluator
```

Or reproduce `output.csv` directly: `python code/main.py --workers 4 --resume`.

Full documentation (design, comparisons, evaluator, configuration, reproducibility): **[code/README.md](code/README.md)**.

## Repository layout

| Path | Contents |
| --- | --- |
| [`code/`](code/) | The agent, tools, prompts, evaluator, tests, traces and reports (this is what ships in `code.zip`) |
| [`dataset/`](dataset/) | Challenge inputs (unchanged) |
| [`docs/`](docs/) | PRD, architecture, decision log, phases, build log |
| [`docs/challenge/`](docs/challenge/) | The original challenge brief, problem statement and submission rules |
| [`AGENTS.md`](AGENTS.md) | Challenge rules for coding agents (kept at the root beside the development log) |
| `start.bat` | One-click Windows launcher |
