# CampaignIQ Dashboard — Design Spec (v2)

Grounded in the bundled `dataviz` method (form → color → validate → marks → hover → a11y → look) and in published dashboard-UX guidance: an inverted-pyramid hierarchy (status/KPIs → trends → detail), a 5-second rule for the headline, one consistent grid and type system, restrained color, and filter state that survives navigation and shared links (Domo 2026, Toptal, DataCamp, TechTarget, Fuselab).

## 1. Audit of v1 (what to fix)

| Area | Problem | Rule broken |
| --- | --- | --- |
| Overview KPIs | Ragged grid: 3 tiles then 4, one tile double-width; all values the same size, so there's no headline | aligned grid; one hero figure per view |
| Run metadata | Dense inline text wall; run id shown twice (header and page) | hierarchy, restraint |
| Verdict chart | Donut where 99.8% is a giant ring and 1 WARN is invisible | donut anti-pattern → hero figure + thin segmented bar |
| Campaign bars | Decorative hatch for "unallocated"; truncated subtitles ("Sell the Bose Coastal Collection…") | texture is opt-in only; labels never clipped |
| Floating CTA | "Browse all cases" button unattached to anything | layout consistency |
| Cases table | Horizontal overflow at 1280px (Outputs column cut off); question over-truncated | no page or table overflow at ≥1024px |
| Case detail | Right rail lists all 18 checks expanded and outweighs the plan; allocation is a thick solid block; findings are text walls; evidence ids ragged | hierarchy; thin marks; readable measure (~70ch); aligned columns |

## 2. Foundations

- **Grid:** content max-width 1280px, centered; 12 columns, 24px gutters; page padding 32px (desktop), 20px (≤768px). Every card spans whole columns, and cards in one row have equal heights.
- **Spacing scale:** 4 · 8 · 12 · 16 · 24 · 32 · 48 px only. Card padding 24px; spacing between sections 32px.
- **Type (system sans only):** 12 / 13 / 14 (body) / 16 / 20 (card titles: 16 semibold) / 24 (page title) / 48 (hero). Weights 400/500/600. Line-height 1.5 body, 1.2 headings. `tabular-nums` only in table columns and axis ticks; proportional figures for hero and stat-tile values. Card titles in sentence case, no colons.
- **Color (dataviz reference palette):** page plane `#f9f9f9`; surface `#ffffff`; primary ink `#191919`; secondary ink `#666666`; hairline border `rgba(11,11,11,0.10)`; gridline `#e7e7e7`; baseline `#c2c2c2`. Accent = categorical slot 1 `#257de0`, with the sequential blue ramp (`#cce3fd` … `#0e3d7e`) for tracks and magnitude. Status (reserved, always paired with an icon and a label): good `#0aac23` (text `#006c10`), warning `#fbb315`, critical `#dc3c3d`. No other hues unless a chart truly needs categorical identity (≤3 series).
- **Dark mode:** a selected palette (surface `#191919`, plane `#0b0b0b`, ink `#efefef`/`#9c9c9c`, accent `#338ced`, gridline `#303030`), following `prefers-color-scheme`, plus a header toggle that wins both ways (`data-theme`).
- **Surfaces:** cards with radius 12px, a 1px hairline border and no heavy shadows (at most `0 1px 2px rgba(0,0,0,.04)`). Controls with radius 8px, height 36px.
- **Motion:** at most 150ms ease for hover/focus, and none under `prefers-reduced-motion`.

## 3. Marks (dataviz specs)

Bars ≤16px thick (≤24px cap), 4px rounded data-end, square at the baseline. Allocated vs. held back = a solid accent bar plus a **lighter step of the same ramp** for the remainder (meter rule), never a hatch. Hairline solid gridlines. Values at bar tips in text ink, never in series color. Every chart has a hover/focus tooltip **and** a "Table" toggle that shows the same data as a table.

## 4. Layout per view (inverted pyramid)

**App header (sticky, 56px):** logo and "CampaignIQ" · nav tabs (Overview, Cases, Samples, Evaluation) · right side: one run chip (`run-20261212T164227Z · 13 Dec 2026`, with full details in its tooltip) · theme toggle.

**Overview**
1. *Headline row* (12 cols): left 5 cols = **hero card**: "499 of 500 plans pass" at 48px, the subline "0 fail · 1 warning (reviewed)", and a thin 8px segmented PASS/WARN/FAIL bar with a legend. Right 7 cols = a 2×2 grid of equal **stat tiles**:
   - Allocated $63,658 with a meter (90.8% of $70,136);
   - Held back $6,478 · 123 cases;
   - Tokens per request 9,196 (4.6M total);
   - Cost $0.00 on the free tier, with $2.44 at list price as the subline.
2. *Budget by campaign* (12 cols): ranked thin horizontal bars, 30 rows. Each row shows the brand name (the campaign title goes in the tooltip, no truncation), the allocated bar on a lighter same-ramp track (= budget), and "$2,858 of $3,100" right-aligned. It has sort controls (budget, held back, name) and a Table toggle. Clicking a row opens Cases filtered to that campaign.
3. *Detail row:* "Evidence traps handled" (7 cols) as a **meter list** (name · thin bar · count, with a one-line explanation under each name), next to "Plan outputs" (5 cols) as a stat list: proposed tests 128, analyzed A/B 96, creative edits 89, validated overrides 104.
4. *Model usage* (12 cols): ranked bars of calls per model, with tokens and list cost in a compact table beside them.
5. *Run details:* a collapsible card at the bottom with run id, start/finish, commit (marked pre-rewrite when relevant), models used and prompt versions, as a two-column definition list.

**Cases:** a filter row in one line above the table (search, verdict, objective, campaign, includes, tag, Reset), with the count and totals right-aligned on the same line. The table has a sticky header, **no horizontal overflow at ≥1024px**, and fixed column widths:
- case id (mono);
- brand;
- question (2-line clamp, with the full text in a tooltip);
- objective, as a short label;
- budget, allocated and held back (right-aligned, tabular);
- outputs (small icon chips with labels in tooltips);
- verdict chip.

Rows are 48px with a subtle hover. Pagination sits at the bottom, with the page size kept in the URL.

**Case detail:**
- *Header:* breadcrumb; case id at 24px with the verdict chip; brand · campaign title; tag chips; Prev/Next on the right.
- *Stat strip:* 4 equal tiles (Budget · Allocated · Held back · Evaluator checks passed x/y).
- *Main column (8 cols), in order:*
  - client request, with the question as a quote block, max 72ch, plus a definition grid;
  - allocation, as a thin segmented bar with a legend and a table;
  - decision metrics table, with limit chips and a funded marker;
  - comparisons: analyzed and proposed cards, with "varied" vs. "held fixed" in two aligned columns, findings at 72ch with key numbers emphasised, and a feasibility strip as aligned key-value tiles;
  - creative recommendations, with the timestamp/reference as a chip;
  - rationale;
  - agent trace, as a compact timeline that starts collapsed after the first 6 steps.
- *Right rail (4 cols, sticky):*
  - the evaluator summary: group rows "Evidence 5/5 · Reasoning 6/6 · Decision 7/7", each expandable, with failing or warning checks auto-expanded and the rest collapsed;
  - evidence cited, as a two-column aligned list: id chip in a fixed 168px column, detail text beside it.

**Samples:** headline "37/37 allocations exact" as a hero; the measures in a 3-column grid of stat tiles; the comparison table below it.

**Evaluation:** check pass rates as a meter list grouped by evidence/reasoning/decision (pass share with counts and skip noted), then usage tables per model and per task, sharing the column alignment.

## 5. Accessibility & quality gates

- Contrast ≥ 4.5:1 for text and ≥ 3:1 for UI and large text. Status never carried by color alone. Visible focus ring (2px accent with offset).
- Keyboard: every control reachable, sort headers with `aria-sort`, tooltips on focus, Escape closes popovers.
- No page-level horizontal overflow at 1440, 1280, 1024 and 768px; usable at 390px (stacked).
- Validate the palette with the dataviz validator (`node scripts/validate_palette.js`) for any categorical set used.
- Render and look: screenshot every view at 1440, 1024 and 390px and fix collisions, clipping and misalignment before calling it done.
- Constraints unchanged: vanilla JS/CSS/HTML, no CDN or fonts or network, same API contract, `?mock=1` still works, all text via escaping/`textContent`.
