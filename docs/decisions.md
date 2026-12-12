# Decision log

- 2026-12-12: **Hybrid design.** Deterministic tools compute every number and the allocations; the LLM interprets the question and writes the reasoning. A baseline greedy allocator already matches 37/37 samples, and the LLM's job is the request-specific twists and the narrative, where code alone scores lower.
- 2026-12-12: **Greedy pair-level allocator.** Rank every eligible, limit-passing (ad, scope) pair by the objective and fill each up to min(ad cap, remaining scope room, remaining budget). This reproduces how the worked samples split money when an ad cap binds below the scope cap (cases 16, 26, 35).
- 2026-12-12: **Cutoff rule.** Use only records with `reported_on <= as_of`, and only the latest such report per delivery and metric. A NULL count with `settles_on` means pending, never funded on an unknown secondary.
- 2026-12-12: **LLM outputs constraint overrides, not allocations.** The LLM returns structured overrides with source IDs, which keeps the numbers exact and auditable while still letting it read twists in the question.
- 2026-12-12: **Gemini primary, Groq text fallback** (user choice). Free tier first: one cached VLM pass per creative file, about 2 text calls per case, plus a response cache and RPM limiter.
- 2026-12-12: **`imageio-ffmpeg` for video frames.** It ships its own ffmpeg binary in the venv, so there's no system install. Frames are only a fallback when Gemini's native video input is unavailable.
- 2026-12-12: **Checkout created by fetching from the existing scratchpad clone**, with origin pointing to GitHub, to avoid a second download.
- 2026-12-12: **Future-effective ad limits are not applied.** All 68 such limits take effect after the decision deadline, and the limit in force is a $0 non-transferable approval, so that money stays unallocated, with the release noted as what would change the plan.
- 2026-12-12: **Project docs live in docs/** (PRD, architecture, phases, decisions, memory). The official challenge docs (README, problem_statement, AGENTS, SUBMISSION, agent_trace_instructions) stay at the root because they link to each other and to dataset/ by relative path.
