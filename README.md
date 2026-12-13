# CampaignIQ

**An evidence-grounded AI agent that decides where a marketing agency's next ad dollar should go.**

Built for the [HackerRank Orchestrate](docs/challenge/README.md) challenge (December 2026). For each client request, CampaignIQ reads the campaign brief, performance reports, A/B tests and the creatives themselves (copy, images and video), then returns a budget plan that the evidence can defend.

- **Allocates:** which ads to fund, in which eligible placements, and how much.
- **Protects:** the client's secondary-metric limit (return rate, uninstall rate and so on), spend caps, and the evidence cutoff date.
- **Holds back:** unsupported money stays unallocated, with what would release it.
- **Explains:** completed A/B results, creative edits citing exact timestamps, image details or copy lines, and follow-up tests with cost, sample size and timing.

An evaluator then re-derives every decision from the raw records, and a local **dashboard** lets you browse every plan, check and agent trace.

---

## Results

Final run over all **500 scored requests** (30 client campaigns):

| Measure | Result |
| --- | --- |
| Output contract and constraints | 500/500 plans valid: budget reconciled, caps and eligibility respected, citations visible at the cutoff |
| Evaluator verdicts (one per request) | **499 PASS · 1 WARN · 0 FAIL** |
| Worked samples: allocations and unallocated budget | **37/37** exact |
| Worked samples: decision metrics | **270/270** (value, status and limit check) |
| Worked samples: A/B findings · proposed tests · creative edits | 2/2 · 7/7 · 7/7, and 0/30 added where not requested |
| Worked samples: citation overlap | 94.8% recall · 99.3% precision |
| Token usage | 4.60M tokens over 1,304 model calls, about 9.2k per request |
| Cost | $0 on free tiers; about $2.44 for all 500 at paid list prices (about $0.005 per request) |

The single WARN (case_412) has been reviewed and is a false positive; see [`code/README.md`](code/README.md#results-final-submitted-run).

---

## Example

**Request (case_50, abridged):** *"Reserve the supported rollout in New York City and Chicago first. Use the signed New York placement quote to price the test and decide whether both arms can report by January 31."*

The price isn't in the question. It's in a signed limit record: **$22 per arm, a $6 setup fee, 15 recipients per arm, 18 assigned per day, and 2 review days**. CampaignIQ finds the record, does the arithmetic in code, and returns (abridged from `output.csv`):

```json
{"allocations": [{"ad_variant_id": "ad_01", "scope": {"scope_id": "scope_287"}, "allocation_usd": 47},
                 {"ad_variant_id": "ad_05", "scope": {"scope_id": "scope_288"}, "allocation_usd": 68}],
 "unallocated_budget_usd": 51,
 "proposed_test": {"arms": ["ad_01 (model check prompt)", "ad_05 (general safety)"],
                   "estimated_cost_usd": 50.0, "available_for_test_usd": 51.0, "fits_budget": true,
                   "sample_per_arm": 15, "delivery_days": 1, "review_days": 2,
                   "result_date": "2026-01-31", "fits_deadline": true,
                   "decision_rule": "Switch if cost_per_outcome is lower and kit_eligibility_rejection_rate <= 12.0% after both arms settle."}}
```

$51 stays unallocated because ad_01 hit its signed cap and ad_05 failed the 12% rejection limit in New York, and the plan says so.

---

## How it works

```text
request ─► cutoff-aware evidence tools ─► LLM interprets the question ─► validated, cited overrides
                                                                              │
  plan ◄─ validate & repair ◄─ LLM writes the reasoning ◄─ creative / A-B tools ◄─ deterministic optimizer
```

**Code computes every number; the LLM reads and reasons.**

| Stage | Owner | What it does |
| --- | --- | --- |
| Evidence | Code | Retrieves the brief, scopes, performance, limits, A/B tests, video segments and creatives. A record is visible only if it was reported by the cutoff. |
| Interpret | LLM | Reads the question for constraints (closed markets, minimum outcomes, per-unit values, required creatives, test quotes). Each override must cite a record or it is dropped. |
| Optimize | Code | Ranks eligible, limit-passing ad × placement pairs by the client's objective and fills them up to the scope cap, ad cap and budget. Reproduces all 37 sample allocations. |
| Creatives | VLM, cached | One Gemini pass over all 91 media files gives timestamped shots, on-screen text and when the product or app first appears. |
| Compose | LLM | Writes A/B findings, creative recommendations, proposed tests and the rationale, using only numbers that code computed. |
| Validate | Code | Checks the output contract, budget, caps, eligibility, cutoff and citations, and that every number is grounded. One repair attempt, then a deterministic fallback. |

**Models:** Gemini 3.5 Flash, falling back to Gemini 3.5 / 3.1 Flash-Lite and then Groq (gpt-oss-120b, Qwen). Each model has its own rate limiter, and an exhausted daily quota moves the run to the next model. All responses are cached.

---

## Evidence traps it handles

The dataset hides decisive details in the raw records. CampaignIQ detects each of these in code and explains it in the plan:

| Trap | What CampaignIQ does |
| --- | --- |
| Results reported after the cutoff or still pending | Ignores them, never funds on a pending secondary, and says when the result settles |
| Strong numbers from an ineligible audience | Never funds an ineligible scope |
| Ad cap below the placement cap | Gives the leftover room to the next-best passing ad |
| "Next release" limits dated after the deadline | Doesn't apply them |
| A/B tests that showed viewers only a **cut** of the video | Cites timestamps only inside the window that actually played |
| A treatment arm padded by a **non-randomized refill** | Compares the randomized blocks only and doesn't credit the pooled lift (in case_219 it reverses) |
| "Test only if the current cohort has a settled count of zero" | Evaluates the condition against the latest visible report |
| Test prices, sample sizes and review days hidden in **signed records** | Parses them and computes cost, result date and fit in code |
| A/B tests that changed several things at once | Credits the full ad, not a single element, and proposes an isolating test |

---

## Quick start

**Requirements:** Python 3.12+ and a [Gemini API key](https://aistudio.google.com/apikey). The free tier works; a Groq key is optional.

```powershell
copy code\.env.example code\.env     # add GEMINI_API_KEY (and optionally GROQ_API_KEY)
.\start.bat                          # sets up .venv and deps, then opens the dashboard (generates results only if missing)
.\start.bat run                      # regenerates output.csv with the agent, evaluates, then opens the dashboard
```

Any OS:

```bash
python -m venv .venv && .venv/Scripts/python -m pip install -r code/requirements.txt   # .venv/bin/python on macOS/Linux
.venv/Scripts/python code/main.py --workers 4 --resume     # writes output.csv (500 plans)
.venv/Scripts/python code/evaluation/main.py               # writes evaluation.md and usage_report.md
.venv/Scripts/python code/main.py --offline --sample       # LLM-free deterministic check: 37/37 samples
.venv/Scripts/python code/dashboard/server.py --open      # dashboard at http://127.0.0.1:8765
.venv/Scripts/python -m pytest code/tests -q               # test suite
```

Design details, the evaluator, configuration, traces and reproducibility notes are in **[code/README.md](code/README.md)**.

---

## Dashboard

A read-only local dashboard (`code/dashboard/`, Python standard library and vanilla JS; works offline) built from the shipped results:

- **Overview:** verdicts, budget allocated vs. held back per campaign, outputs mix, evidence traps handled, and model usage and cost.
- **Cases:** all 500 requests, with search, filters (verdict, objective, campaign, tests, creatives, trap tags) and sortable columns.
- **Case detail:** the request, the allocation, decision metrics with limit checks, A/B findings and proposed tests with feasibility, creative edits, evidence, the evaluator's checks, and the agent's step-by-step trace.
- **Samples and Evaluation:** the 37 worked samples (expected vs. produced), check pass rates, and token and cost breakdowns.

The API is documented in [`code/dashboard/API.md`](code/dashboard/API.md).

---

## Repository layout

| Path | Contents |
| --- | --- |
| [`code/agent/`](code/agent/) | Data layer, metrics, optimizer, tools, LLM client, planner, validators, prompts |
| [`code/evaluation/`](code/evaluation/) | Evaluator plus the generated [`evaluation.md`](code/evaluation/evaluation.md), `evaluation.json` and [`usage_report.md`](code/evaluation/usage_report.md) |
| [`code/dashboard/`](code/dashboard/) | Read-only local dashboard: stdlib server, JSON API and static UI |
| [`code/traces/scored/`](code/traces/scored/) | One trace per request: tool calls, LLM calls with token counts, overrides, validator results |
| [`code/artifacts/`](code/artifacts/) | Cached creative catalog and the sample run |
| [`code/tests/`](code/tests/) | Test suite |
| [`docs/`](docs/) | PRD, architecture, decision log, phases, build log |
| [`dataset/`](dataset/) · [`docs/challenge/`](docs/challenge/) · [`AGENTS.md`](AGENTS.md) | Challenge inputs and rules, unchanged (see Acknowledgements) |
| `start.bat` | One-click Windows launcher |

**Tech stack:** Python 3.12 · SQLite · Google Gemini (`google-genai`) · Groq · `imageio-ffmpeg` · pytest · ruff

---

## Acknowledgements

The challenge kit belongs to **HackerRank**, from [interviewstreet/hackerrank-orchestrate-december26](https://github.com/interviewstreet/hackerrank-orchestrate-december26). That covers the dataset (including the synthetic performance data and the third-party brand creatives used for evaluation), the challenge brief and rules in `docs/challenge/`, and `AGENTS.md`. The CampaignIQ agent, evaluator and documentation are the author's work.
