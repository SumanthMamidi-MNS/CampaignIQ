# Build log

## 2026-12-12
Read the PRD and the full challenge repo (cloned to a temporary scratchpad for reading only): docs, empty starter code, 9 SQLite tables, 30 briefs, media, 37 worked sample plans. Nothing built yet; waiting on the LLM provider, workspace layout and git identity decisions.

## 2026-12-12 (later)
Built the full pipeline on feature/campaign-agent via builder subagents: deterministic core (37/37 sample allocations), Gemini→Groq LLM layer with cache/retries/ledger, creative catalog builder, interpret→solve→compose→validate planner with traces, evaluator, and start.bat. 60 tests pass. The live LLM run is blocked on API keys; commits are held pending git identity confirmation.

## 2026-12-13
Full 500-case LLM run done (500 valid rows; evaluator 468 PASS/24 WARN/8 FAIL). Fixed the played-window citation trap and record-sourced test pricing (prompts v3). The redo of 112 quota-hit/affected cases is scheduled after the Gemini free-tier reset; packaging script ready.

## 2026-12-13 (final)
Redo after the quota reset plus three trap fixes (played window, conditional tests, non-randomized refills) brought the evaluator to 499 PASS / 1 WARN / 0 FAIL. README results added; submission files built and verified 19/19. Pending: the final transcript rebuild after the session closes, the push and the upload (both need user approval).

## 2026-12-13 (dashboard)
GitHub collapsed to a single main branch. Built a read-only dashboard (stdlib API + vanilla JS UI, evaluator JSON export) over the shipped results, verified it in the browser, and made start.bat set up and open it (start.bat run regenerates results). 155 tests pass.

## 2026-12-16 (dashboard v2)
Redesigned the dashboard per a research-backed spec (docs/dashboard_design.md): hero figure plus aligned stat tiles instead of the donut, thin same-ramp campaign bars, an overflow-free Cases table, a case page with a stat strip and collapsible evaluator rail, and dark/light themes. Verified at 1280/375 by the lead and at 5 widths by the frontend subagent.

## 2026-12-17 (README brand)
Replaced the SVG banner with a rendered PNG (Bricolage Grotesque wordmark with a gradient "IQ", mono budget-split motif, source in docs/assets/banner.html), recolored the badges in the banner palette (flat style with a 172B4D label, matching Decision-Ledger), and added the MIT license.
