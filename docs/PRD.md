# PRD

## Challenge Overview

It's budget review day at your marketing agency. One ad gets the most clicks. Another brings in more fulfilled orders. The latest results from a third market are still coming in. The clients want to know where their next dollar should go.

You're helping the agency make that call across 30 client campaigns. A campaign has several ads, and an ad can have different versions of its copy, image, or video. Each client has a fixed budget, a result to improve, and a limit on a second metric they want to protect. A retailer might want cheaper fulfilled orders while keeping returns at or below 8%. A software company might want more qualified downloads while keeping the cost per download within its limit.

Build an agent that recommends which ads to fund, where to run them, and how to split the budget. It can also recommend a creative edit or a test. Leave unsupported spending unallocated and explain what would change the plan.

## What You Need to Build

Agent. Build tools to retrieve the client's brief, query performance, and inspect creative details that could change the decision. Where a comparison is relevant, use the available results or propose what to test next. Turn the evidence into a campaign plan.
Evaluator. Write and run evals for the whole agent. Check what evidence it retrieved, whether its comparisons support its claims, and whether the final decision stayed within the client's limits.

## Marketing Requests

A set of marketing requests is provided. Some include expected output for validation; others do not. Run all requests with your agent and submit the results as a CSV.
https://github.com/interviewstreet/hackerrank-orchestrate-december26/blob/main/dataset/marketing_requests.csv

## Requirements:

Must read the provided CSV files and local media files.
Must produce output.csv with the exact schema in problem_statement.md.
Must include an evaluation workflow
Must avoid hardcoded test labels or file-specific answers.
Beyond that you are free to bring your own approach and innovation: VLMs, LLMs, structured prompting, evaluation pipelines, model comparison, or anything else. Avoid having just deterministic or regex based code since that would lead to decrease in the score.

## Submissions

Clone the repo from Github to get started
https://github.com/interviewstreet/hackerrank-orchestrate-december26
You will upload three files on HackerRank Platform:

Code zip: zip your code/ directory and upload it. Exclude virtualenvs, node_modules, build artifacts, the data/ corpus, and the dataset/ folder.
Predictions CSV: your agent's output for dataset/markerting_requests.csv (i.e. the populated output.csv).
Chat transcript zip: the log.txt from the path in Chat transcript logging & the raw agent traces zip as mentioned here.

## AI Interview

After a successful submission, your AI interview will happen. It will stay open for the next 1 hour.

The AI Interviewer will have access to your submission and may ask about your approach, decisions, and how you used AI while building your solution. The interview will be 30 minutes long, and keeping your camera on is mandatory.

Results will be announced on December 15, 2026.

---

## Full Challenge Requirements (added 2026-12-12 from the official repository docs)

> Added at the user's request after reading `README.md`, `problem_statement.md`, `AGENTS.md`, `SUBMISSION.md`, `agent_trace_instructions.md` and `dataset/output_json.md`. The original text above is unchanged.

### Inputs (`dataset/`, keep intact)
- `marketing_requests.csv` has 500 scored requests. Columns: `case_id, campaign_id, question, as_of, decision_deadline, budget_usd, objective, success_event, outcome_value_usd, incentive_cost_usd, secondary_metric, secondary_operator, secondary_limit_pct`.
  - Objectives: `cost_per_outcome` (418), `net_value` (52), `max_confirmed_outcomes` (30).
  - Secondary operators: `<=` (490), `>=` (10).
- `sample_marketing_requests.csv` + `sample_output.csv` give 37 worked plans. Their case IDs are disjoint from the scored set; use them for development and evaluation.
- `campaign_briefs/*.md` cover 30 campaigns: goal, audience, primary metric, qualifying outcome, total budget, testing allowance and deadline.
- SQLite tables and their join keys:
  - `case_scopes` (scope_id, case_id, market and audience dimensions, eligible, max_spend_usd; peer scopes have a NULL case_id)
  - `ads` (ad_id, campaign_id, copy, cta, media_path, ad_source campaign|peer)
  - `delivery_report` (delivery_id, scope_id, ad_id, date, impressions, clicks, interactions, video_starts, spend)
  - `outcome_reports` (delivery_id, event, stage funnel|outcome, count, reported_on, settles_on, measurement_definition)
  - `secondary_reports` (delivery_id, metric, numerator/denominator, window_days, reported_on, settles_on)
  - `ad_limits` (scope_id, ad_id, max_spend_usd, remaining_capacity, effective_on, reported_on, reason)
  - `ab_tests` (comparison_id, arm_id, delivery_id, assignment_method, changed_element, held_fixed, reported_on)
  - `video_segment_metrics` (delivery_id, segment ms range, playbacks at start/end, cta_clicks, reported_on)
- `media/` holds the image (.jpg) and video (.mp4) creatives referenced by `ads.media_path`.

### Decision rules from the problem statement
- `as_of` is the evidence cutoff. Ignore records reported after it. A pending result (`settles_on` set, count NULL) is `pending`/`null`, never guessed.
- Fund only eligible scopes and respect each scope's and each ad's spend caps. Leave unsupported budget unallocated. `unallocated_budget_usd` = budget minus the rollout allocations only.
- Optimize the client's primary metric while respecting the secondary limit (`<=` or `>=`).
- Credit a creative element only when an A/B comparison isolates it. Otherwise compare the full ads. For language comparisons, check both the copy language and the audience language setting.
- Completed comparison: report both arms, what changed, how both metrics moved, and whether it changes the plan. Proposed test: give the arms, what varies, what's held fixed and a decision rule. When prices or dates are given, add the estimated cost of both arms plus fees, the budget available after rollout, whether it fits the budget and (if a date is given) whether it fits the deadline, counting both delivery and reporting time.
- Cite exact video timestamps (from the start of the original video), image details or lines of copy when they drive a creative decision. Use peer ads as a benchmark only when the goal, audience and window are comparable. New-creative briefs describe the scene, the copy and the CTA.

### Required output: `output.csv` at the repo root
- Header exactly: `case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale`
- Exactly 500 rows, one per scored case_id. UTF-8, LF line endings, compact single-line JSON arrays of objects (`[]` when empty, `null` for pending, `0` for a measured zero).
- Generated by running the solution only. No hand edits or post-run patching.

### Required deliverables
1. **code.zip** (contents of `code/`): the agent, tools, evaluator, prompts, dependency manifest, config template, a solution README (setup, a single reproduce command, how comparisons are used, how the evaluator reviews decisions, nondeterminism and costs), the scored agent traces, `evaluation/evaluation.md` (one verdict per scored case covering evidence, reasoning and decision) and `evaluation/usage_report.md` (providers and models, call counts, input/output tokens, totals, average per request, estimated total cost and cost per request, per-model breakdown). No secrets, venvs, caches, dataset or nested zips.
2. **output.csv** from the final full run.
3. **chat_transcript.zip** with `log.txt` (an append-only development transcript in the AGENTS.md format) and `agent-trace.zip` (the exported coding-agent session JSONL files) at its root.

### Scoring
Plans are scored on eligible ads and placements, reconciliation to the budget, support for the objective and secondary limit, and whether metrics, creative recommendations, comparisons/test proposals, citations and rationale follow from the evidence available by `as_of`. Purely deterministic or regex-only solutions score lower, so LLM/VLM reasoning is expected.

### Project-specific constraints (from the user, 2026-12-12)
- LLM provider: Google Gemini (primary, including multimodal) and Groq (fallback for text tasks). Both are configured via environment variables with retries, rate-limit handling and response caching. Free tier is the priority.
- Do not push to any remote without explicit permission.
