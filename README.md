<div align="center">

<img src="docs/assets/banner.png" alt="CampaignIQ" width="100%">

### Where should a client's next ad dollar go? CampaignIQ answers with evidence.

It reads the campaign brief, performance reports, A/B tests and the creatives themselves,
then returns a budget plan that every number in the data can defend.

[![Built for HackerRank Orchestrate](https://img.shields.io/badge/HackerRank-Orchestrate_%E2%80%9926-FFB547?labelColor=0b1220&style=for-the-badge)](docs/challenge/README.md)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-4DA3FF?logo=python&logoColor=white&labelColor=0b1220&style=for-the-badge)](#run-it)
[![Google Gemini](https://img.shields.io/badge/Gemini-primary-7C5CFF?logo=googlegemini&logoColor=white&labelColor=0b1220&style=for-the-badge)](#how-it-works)
[![Groq fallback](https://img.shields.io/badge/Groq-fallback-C084FC?labelColor=0b1220&style=for-the-badge)](#how-it-works)
<br>
[![Evaluator: 499/500 pass](https://img.shields.io/badge/evaluator-499%2F500_pass-2DD4A7?labelColor=0b1220&style=for-the-badge)](#tests-and-measured-quality)
[![Tests: 155 passing](https://img.shields.io/badge/tests-155_passing-2DD4A7?labelColor=0b1220&style=for-the-badge)](#tests-and-measured-quality)
[![Dashboard: zero dependencies](https://img.shields.io/badge/dashboard-0_dependencies-38BDF8?labelColor=0b1220&style=for-the-badge)](#screenshots)
[![License: MIT](https://img.shields.io/badge/license-MIT-FFB547?labelColor=0b1220&style=for-the-badge)](LICENSE)

</div>

> [!NOTE]
> Built for **HackerRank Orchestrate (December 2026)**, the challenge *Are the Campaigns Working?*:
> decide, across 500 client requests from 30 campaigns, which ads to fund, where to run them and how much to spend.

## The problem

It's budget review day at a marketing agency. One ad gets the most clicks. Another brings in more
fulfilled orders. The latest results from a third market are still coming in. Each client has a fixed
budget, a result to improve, and a limit on a second metric they must protect, such as returns at or
below 8% or uninstalls at or below 10%.

The right answer hides in the raw records. One delivery ran to an audience that can't be booked. A
"winning" A/B arm was padded with a non-randomized refill. A video test showed viewers only a 4-second
cut. A test price lives in a signed quote, not in the question. An LLM that skims will confidently fund
the wrong ad.

## What it does

| | |
|---|---|
| **Reads** | Retrieves the brief, eligible placements, spend caps, delivery and outcome reports, A/B tests, video playback segments and the creatives. A record counts only if it was reported **by the evidence cutoff**. |
| **Interprets** | An LLM reads each question for its twists: a closed market, a value per unit stated only in the text, a minimum-outcome rule, a creative required by placement approval. Every change it proposes must **cite a record**, or it is dropped. |
| **Allocates** | A deterministic optimizer ranks eligible ad × placement pairs that are *confirmed* within the client's limit and fills each up to its cap and the budget. |
| **Holds back** | Money the evidence can't support stays **unallocated**, and the plan says what would release it. |
| **Explains** | Completed A/B results with both arms; creative edits that cite exact **timestamps**, image details or copy lines; follow-up tests with cost, sample size, result date and budget/deadline fit. |
| **Proves** | An evaluator re-derives every plan from the raw records and gives **one verdict per request**: evidence, reasoning and decision checks. |
| **Shows** | A local dashboard to browse every plan, check and agent trace, with no dependencies and working offline. |

**Design principle: the LLM reads and reasons, code computes every number.** Allocations, metrics,
test costs and dates are never produced by the model. The model's text is accepted only if every number
in it appears in the evidence, and every citation is visible at the cutoff.

## Screenshots

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/1-overview.png" alt="Run overview with the hero verdict and stat tiles" width="100%"><br>
      <sub>Overview: 499 of 500 plans pass; budget, tokens and cost at a glance.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/2-light-theme.png" alt="The overview in light theme" width="100%"><br>
      <sub>Light and dark themes, remembered across visits.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/3-campaign-budget.png" alt="Budget allocated per campaign" width="100%"><br>
      <sub>Allocated vs. held back for all 30 campaigns; a row opens its cases.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/4-cases.png" alt="Searchable table of all 500 cases" width="100%"><br>
      <sub>All 500 requests, with search, filters and sorting kept in the link.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/5-case-detail.png" alt="Case detail with request, stat strip and evaluator" width="100%"><br>
      <sub>A case: the client request, the split, and the evaluator's verdict.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/6-decision-metrics.png" alt="Decision metrics and a proposed test priced from a quote" width="100%"><br>
      <sub>ad_05 fails the 12% limit; the quote-priced test reports by Jan 31.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/7-ab-refill-trap.png" alt="A/B finding that excludes a non-randomized refill" width="100%"><br>
      <sub>A/B trap: the refill wasn't randomized, so the clean "lift" reverses.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/8-evaluation.png" alt="Evaluator check pass rates" width="100%"><br>
      <sub>18 evaluator checks across evidence, reasoning and decision.</sub>
    </td>
  </tr>
</table>

## How it works

```
request ─► evidence tools (cutoff-aware) ─► LLM reads the question ─► cited overrides
                                                                          │
                                       validated: record exists, visible, in this case
                                                                          │
plan ◄─ validate & repair ◄─ LLM writes reasoning ◄─ A/B · video tools ◄─ optimizer
```

- **Evidence at the cutoff.** Only records reported by the request's `as_of` date count, using the latest
  report per delivery. A NULL count with a settle date is *pending* and never funds a pair.
- **Optimizer.** Eligible, limit-passing pairs are ranked by the client's objective (lowest cost per outcome,
  most confirmed outcomes, or highest net value) and filled up to min(ad cap, placement room, budget).
  This reproduces all 37 worked sample allocations exactly.
- **Creative catalog.** A single cached Gemini vision pass over all 91 images and videos gives timestamped
  shots, on-screen text and the moment the product first appears, so plans cite exact moments.
- **Evidence traps handled in code:** videos that played only a cut window, A/B arms padded by
  non-randomized refills (in case_219 the "lift" reverses), conditional test requests, test quotes in
  signed records, future-dated limits, and ad caps below placement caps.
- **Free-tier friendly.** A model pool (Gemini 3.5 Flash → 3.5/3.1 Flash-Lite → Groq gpt-oss-120b → Qwen),
  one rate limiter per model, skipping of exhausted daily quotas, and a response cache. About 9.2k tokens
  per request.

## Tech

Python 3.12 · SQLite · Google Gemini (`google-genai`) · Groq · `imageio-ffmpeg` · standard-library HTTP
server · vanilla JS/CSS dashboard · pytest · ruff

```
code/agent/        data, metrics, optimizer, tools, LLM client, planner, checks, prompts
code/evaluation/   evaluator: per-case verdicts, sample scoring, usage and cost report
code/dashboard/    read-only local dashboard: stdlib server, JSON API, static UI
code/scripts/      creative catalog builder, redo-list builder, submission packager
code/traces/       one trace per request: tools, LLM calls, tokens, overrides, checks
code/tests/        test suite
docs/              PRD, architecture, decisions, phases, dashboard design spec
```

## Run it

**Prerequisites:** Python 3.12+ and a [Gemini API key](https://aistudio.google.com/apikey) (the free tier
works). A Groq key is optional.

```powershell
copy code\.env.example code\.env     # add GEMINI_API_KEY (Groq key optional)
.\start.bat                          # sets up .venv, then opens the dashboard
.\start.bat run                      # rerun the agent first (uses API quota)
```

Any OS (on macOS/Linux use `.venv/bin/python`):

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r code/requirements.txt
.venv/Scripts/python code/main.py --workers 4 --resume  # 500 plans → output.csv
.venv/Scripts/python code/evaluation/main.py            # evaluation + usage reports
.venv/Scripts/python code/dashboard/server.py --open    # http://127.0.0.1:8765
```

No API key? `python code/main.py --offline` runs the deterministic path. Its allocations match the LLM run except in the 23 cases where a cited LLM override applies.

## Tests and measured quality

```powershell
.venv\Scripts\python -m pytest code\tests -q          # 155 tests
.venv\Scripts\python -m ruff check code               # lint
.venv\Scripts\python code\main.py --offline --sample  # 37/37 worked samples, no LLM
```

| Measure | Result |
| --- | --- |
| Worked samples: allocations and unallocated budget | **37/37** exact |
| Worked samples: decision metrics (value, status, limit check) | **270/270** |
| Worked samples: A/B findings · proposed tests · creative edits | 2/2 · 7/7 · 7/7, with none added where not requested (0/30) |
| Worked samples: citation overlap | 94.8% recall · 99.3% precision |
| All 500 requests: evaluator verdicts | **499 PASS · 1 WARN · 0 FAIL** |
| Tokens and cost | 4.60M tokens over 1,304 calls; $0 on free tiers (about $2.44 at list prices) |

The 37 worked samples are the only ground truth, so treat the 500-request verdicts as a consistency
guard, not an accuracy claim. The evaluator reuses the agent's data layer, and it recomputes every number
from the raw records to compensate. The one WARN (case_412) was reviewed: it is the valid control of the
refill trap, and the evaluator's generic "asks about a test" rule flags it anyway.
Details: [code/README.md](code/README.md) · [evaluation report](code/evaluation/evaluation.md) ·
[usage report](code/evaluation/usage_report.md).

## Limits and next steps

- **Mixed prompt versions.** Free-tier daily quotas meant fixes were applied with targeted `--redo` runs, so
  cases ran on prompt versions v2–v5. Each trace records the prompt hash it actually used. A single rerun on
  one version is the cleanest next step.
- **Lighter models did most of the work.** The free tier allows only 20 Gemini 3.5 Flash requests per day,
  so most calls used Flash-Lite and Groq. A stronger model would sharpen the wording; it wouldn't change
  the numbers.
- **Some request signals are pattern-based.** Detecting "propose a test" or "only if the count is zero" uses
  phrasing patterns calibrated on the samples. The *answers* always come from evidence, but new phrasings
  could be missed.
- **The evaluator isn't fully independent** (see above). A separate implementation and an LLM judge on
  every case are next.

## Documentation

Architecture, decision log, phases and the dashboard design spec are in [docs/](docs/). The full solution
guide (configuration, traces, reproducibility) is in [code/README.md](code/README.md).

## Acknowledgements

The challenge kit belongs to **HackerRank**
([interviewstreet/hackerrank-orchestrate-december26](https://github.com/interviewstreet/hackerrank-orchestrate-december26)).
That covers the dataset (synthetic performance data and the third-party brand creatives used for
evaluation), the challenge brief in [docs/challenge/](docs/challenge/) and `AGENTS.md`. CampaignIQ itself
(the agent, evaluator, dashboard and documentation) is the author's work.

## License

The CampaignIQ code and documentation are released under the [MIT License](LICENSE).
The HackerRank challenge kit (the dataset, the brief in `docs/challenge/` and `AGENTS.md`) is not
covered by this license; it belongs to HackerRank, as described above.
