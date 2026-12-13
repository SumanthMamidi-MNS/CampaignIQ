// CampaignIQ dashboard: read-only views over the scored run.
// Plain ES module, no framework, no network access beyond the local /api/*.
// Sections: utils · icons · mock · api · state · router · components · views · boot.

/* =========================================================================
   Utils
   ========================================================================= */

class Raw { constructor(s) { this.s = s; } toString() { return this.s; } }
const raw = (s) => new Raw(s == null ? '' : String(s));

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ESC[c]);

function renderVal(v) {
  if (v == null || v === false) return '';
  if (v instanceof Raw) return v.s;
  if (Array.isArray(v)) return v.map(renderVal).join('');
  return esc(String(v));
}
/** Tagged template: interpolations are escaped unless wrapped in raw() or produced by html``. */
function html(strings, ...vals) {
  let out = '';
  strings.forEach((s, i) => { out += s; if (i < vals.length) out += renderVal(vals[i]); });
  return new Raw(out);
}

/** Coerce numeric strings (request CSV fields arrive as strings) to numbers; leave anything else as is. */
const toNum = (v) => (typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v)) ? Number(v) : v);
const isNumRaw = (v) => typeof v === 'number' && Number.isFinite(v);
const isNum = (v) => isNumRaw(toNum(v));
const nf = (d) => new Intl.NumberFormat('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
const NF0 = nf(0), NF1 = nf(1), NF2 = nf(2), NF4 = nf(4);
const DASH = '—';

const fmt = {
  money(v, d = 2) {
    if (!isNum(v)) return DASH;
    const f = d === 0 ? NF0 : d === 4 ? NF4 : NF2;
    return (v < 0 ? '-$' : '$') + f.format(Math.abs(v));
  },
  moneyAxis(v) {
    if (v >= 1e6) return '$' + NF1.format(v / 1e6) + 'M';
    if (v >= 1e4) return '$' + NF0.format(v / 1e3) + 'k';
    if (v >= 1e3) return '$' + NF1.format(v / 1e3) + 'k';
    return '$' + NF0.format(v);
  },
  pct(v) { return isNum(v) ? NF1.format(v) + '%' : DASH; },
  share(n, d) { return isNum(n) && isNum(d) && d > 0 ? NF1.format((100 * n) / d) + '%' : DASH; },
  int(v) { return isNum(v) ? NF0.format(v) : DASH; },
  num(v) {
    if (!isNum(v)) return DASH;
    if (Number.isInteger(v)) return NF0.format(v);
    return Math.abs(v) < 1 ? NF4.format(v).replace(/0+$/, '') : NF2.format(v);
  },
  ms(v) {
    if (!isNum(v)) return DASH;
    return v >= 1000 ? NF1.format(v / 1000) + ' s' : NF0.format(v) + ' ms';
  },
  dateTime(s) {
    if (!s) return DASH;
    const m = String(s).match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/);
    if (!m) return String(s);
    const utc = /(Z|\+00:00)$/.test(s) ? ' UTC' : '';
    return `${m[1]} ${m[2]}${utc}`;
  },
  human(s) {
    if (s == null || s === '') return DASH;
    const t = String(s).replace(/[_-]+/g, ' ').trim();
    return t.charAt(0).toUpperCase() + t.slice(1);
  },
  op(o) { return { '<=': '≤', '>=': '≥', '<': '<', '>': '>', '==': '=' }[o] || o || ''; },
  metric(v, unit) {
    if (!isNum(v)) return DASH;
    const u = String(unit || '').toLowerCase();
    if (u === 'usd' || u === '$') return fmt.money(v);
    if (u === 'percent' || u === '%' || u === 'pct') return fmt.pct(v);
    return fmt.num(v) + (unit ? ` ${unit}` : '');
  },
};

// Every numeric formatter accepts numeric strings too.
for (const k of ['money', 'pct', 'int', 'num', 'ms', 'metric']) { const f = fmt[k]; fmt[k] = (v, ...a) => f(toNum(v), ...a); }
{ const f = fmt.share; fmt.share = (n, d) => f(toNum(n), toNum(d)); }

/** Models may arrive as a list or as a {role: model} map; prompts as {name: {version, sha256}} or {name: "v"}. */
const listModels = (m) => [...new Set((Array.isArray(m) ? m : m && typeof m === 'object' ? Object.values(m).flat() : m ? [m] : []).flatMap((x) => String(x || '').split(',')).map((x) => x.trim()).filter(Boolean))];
const listPrompts = (p) => (p && typeof p === 'object' ? Object.entries(p).map(([k, v]) => `${k} ${v && typeof v === 'object' ? (v.version != null ? 'v' + String(v.version).replace(/^v/, '') : '') : v}`.trim()) : []);
const sourceOk = (v) => v === true || v === 'ok' || (v && typeof v === 'object' && (v.ok || v.exists));

/** Banner for sources the server reported missing ({source: reason}). */
function missingBanner(missing) {
  const e = missing && typeof missing === 'object' ? Object.entries(missing) : [];
  if (!e.length) return '';
  return html`<div class="note" role="note" style="margin-bottom:16px">${raw(ICON.info)}<div><b>Some data sources are missing,</b> so parts of this view are empty.<ul style="margin:4px 0 0;padding-left:18px">${e.map(([k, v]) => html`<li><span class="mono">${k}</span>: ${typeof v === 'string' ? v : 'missing'}</li>`)}</ul></div></div>`;
}

const caseNum = (id) => { const m = String(id).match(/(\d+)/); return m ? Number(m[1]) : 0; };
const scopeId = (x) => (x && x.scope && x.scope.scope_id) || (x && x.scope_id) || '';
const verdictKey = (v) => String(v || '').toLowerCase();
const plural = (n, one, many = one + 's') => `${fmt.int(n)} ${n === 1 ? one : many}`;
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

function announce(msg) {
  const el = $('#announcer');
  if (!el) return;
  el.textContent = '';
  setTimeout(() => { el.textContent = msg; }, 30);
}

/** Minimal, safe markdown: headings, lists, paragraphs, **bold**, *em*, `code`. Input is escaped first. */
function markdown(src) {
  if (!src) return '';
  const inline = (t) => esc(t)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>');
  const out = [];
  let list = null, para = [];
  const flushPara = () => { if (para.length) { out.push(`<p>${inline(para.join(' '))}</p>`); para = []; } };
  const flushList = () => { if (list) { out.push(`<${list.tag}>${list.items.map((i) => `<li>${inline(i)}</li>`).join('')}</${list.tag}>`); list = null; } };
  for (const line of String(src).split(/\r?\n/)) {
    const t = line.trim();
    let m;
    if (!t) { flushPara(); flushList(); continue; }
    if ((m = t.match(/^(#{1,6})\s+(.*)$/))) { flushPara(); flushList(); const lvl = Math.min(4, m[1].length + 2); out.push(`<h${lvl}>${inline(m[2])}</h${lvl}>`); continue; }
    if ((m = t.match(/^[-*+]\s+(.*)$/)) || (m = t.match(/^\d+[.)]\s+(.*)$/))) {
      flushPara();
      const tag = /^\d/.test(t) ? 'ol' : 'ul';
      if (!list || list.tag !== tag) { flushList(); list = { tag, items: [] }; }
      list.items.push(m[1]);
      continue;
    }
    flushList();
    para.push(t);
  }
  flushPara(); flushList();
  return out.join('');
}

/* =========================================================================
   Icons (inline SVG, decorative unless labelled by surrounding text)
   ========================================================================= */

const svg = (body, vb = '0 0 16 16') => `<svg viewBox="${vb}" aria-hidden="true" focusable="false">${body}</svg>`;
const ICON = {
  pass: svg('<circle cx="8" cy="8" r="7" fill="currentColor"/><path d="M4.8 8.3l2.1 2.1 4.3-4.6" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'),
  warn: svg('<path d="M8 1.2 15.2 14H.8z" fill="currentColor" stroke="currentColor" stroke-linejoin="round"/><path d="M8 5.8v3.8" stroke="#fff" stroke-width="1.7" stroke-linecap="round"/><circle cx="8" cy="11.7" r="1" fill="#fff"/>'),
  fail: svg('<circle cx="8" cy="8" r="7" fill="currentColor"/><path d="M5.5 5.5l5 5m0-5-5 5" stroke="#fff" stroke-width="1.8" stroke-linecap="round"/>'),
  skip: svg('<circle cx="8" cy="8" r="6.2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M5.3 8h5.4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'),
  pending: svg('<circle cx="8" cy="8" r="7" fill="currentColor"/><path d="M8 4.5V8l2.3 1.6" fill="none" stroke="#fff" stroke-width="1.6" stroke-linecap="round"/>'),
  search: svg('<circle cx="7" cy="7" r="4.6" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M10.5 10.5 14 14" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'),
  left: svg('<path d="M10 3.5 5.5 8l4.5 4.5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'),
  right: svg('<path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'),
  chev: svg('<path d="M3.5 6 8 10.5 12.5 6" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'),
  sort: svg('<path d="M5 1 9 6H1z" fill="currentColor"/>', '0 0 10 7'),
  info: svg('<circle cx="8" cy="8" r="6.4" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 7.2v4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><circle cx="8" cy="4.9" r=".95" fill="currentColor"/>'),
  clock: svg('<circle cx="8" cy="8" r="6.3" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 4.6V8l2.4 1.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>'),
  quote: svg('<path d="M3 9.5c0-2.8 1.4-4.6 3.6-5.3l.4 1C5.6 5.9 5 7 5 8h2v4H3zm6 0c0-2.8 1.4-4.6 3.6-5.3l.4 1C11.6 5.9 11 7 11 8h2v4H9z" fill="currentColor"/>'),
  step: {
    tool: svg('<circle cx="7" cy="7" r="4" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M10 10l3.5 3.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'),
    llm: svg('<path d="M8 1.5l1.5 4.6 4.9 1.9-4.9 1.9L8 14.5 6.5 9.9 1.6 8l4.9-1.9z" fill="currentColor"/>'),
    optimizer: svg('<path d="M3.5 13V8M8 13V3.5M12.5 13V6" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'),
    validator: svg('<path d="M3.5 8.4l3 3 6-6.6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'),
    fallback: svg('<path d="M6 3.2 2.8 6.4 6 9.6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M3.2 6.4h6.3a3.3 3.3 0 010 6.6H7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'),
    other: svg('<circle cx="8" cy="8" r="2.6" fill="currentColor"/>'),
  },
};

/* =========================================================================
   Mock data (?mock=1). Small, deterministic; mirrors the API contract.
   Add &nulls=1 to simulate missing source files.
   ========================================================================= */

const QS = new URLSearchParams(location.search);
const MOCK = QS.has('mock') && QS.get('mock') !== '0';
const MOCK_NULLS = MOCK && QS.has('nulls');

const mock = (() => {
  let seed = 7;
  const rnd = () => { seed = (seed * 1664525 + 1013904223) % 4294967296; return seed / 4294967296; };
  const pick = (a) => a[Math.floor(rnd() * a.length)];
  const round = (v) => Math.round(v * 100) / 100;

  const CAMPAIGNS = [
    ['campaign_01', 'Northwind Home', 'Dresser anchoring kit'],
    ['campaign_02', 'Lumen Dairy', 'Parlour visits'],
    ['campaign_03', 'Parla Languages', 'Streak reactivation'],
    ['campaign_04', 'Stride Athletics', 'Run club signups'],
    ['campaign_05', 'Cocoa & Co', 'Seasonal gifting'],
    ['campaign_06', 'Calmly', 'Trial starts'],
    ['campaign_07', 'Velo Bikes', 'Test ride bookings'],
  ];
  const OBJECTIVES = ['cost_per_outcome', 'confirmed_outcomes', 'net_value'];
  const TAGS = ['ad_cap', 'pending_secondary', 'ineligible_scope', 'played_window', 'refill_excluded', 'conditional_test', 'record_pricing', 'future_limit'];
  const QUESTIONS = [
    'Reserve the supported rollout in the two eligible metros first, then price a test from the signed placement quote and say whether both arms can report before the deadline.',
    'Fund only placements whose return rate is confirmed under the limit; leave anything unsupported unallocated and say what would release it.',
    'Explain the completed opening-line A/B test and recommend creative edits that cite the exact moments viewers saw.',
    'Recommend a follow-up creative test only if the current cohort has a settled count of zero.',
    'Shift budget toward the ad with the best net value per dollar without breaching the uninstall limit.',
  ];

  const cases = [];
  for (let i = 1; i <= 120; i++) {
    const [cid, brand] = CAMPAIGNS[(i * 5) % CAMPAIGNS.length];
    const budget = Math.round(60 + rnd() * 380);
    const unalloc = rnd() < 0.35 ? Math.round(rnd() * budget * 0.45) : 0;
    const verdict = i === 12 ? 'WARN' : i === 47 ? 'FAIL' : i === 88 ? 'WARN' : 'PASS';
    const tags = [];
    if (rnd() < 0.45) tags.push(pick(TAGS));
    if (rnd() < 0.2) tags.push(pick(TAGS));
    cases.push({
      case_id: `case_${i}`, campaign_id: cid, brand,
      objective: OBJECTIVES[i % 3], budget_usd: budget, allocated_usd: budget - unalloc, unallocated_usd: unalloc,
      n_allocations: 1 + Math.floor(rnd() * 3), verdict,
      reason: verdict === 'PASS' ? 'All checks passed.' : verdict === 'WARN' ? 'Request asks about a test but none is proposed.' : 'Funded pair breaches the secondary limit.',
      has_proposed_test: rnd() < 0.18, has_analyzed_test: i % 9 === 0, has_creative: i % 4 === 1, n_overrides: rnd() < 0.08 ? 1 : 0,
      models: ['gemini-3.5-flash'], tags: [...new Set(tags)], question_short: pick(QUESTIONS).slice(0, 110) + '…',
    });
  }

  const sum = (arr, k) => round(arr.reduce((a, c) => a + (c[k] || 0), 0));
  const count = (arr, v) => arr.filter((c) => c.verdict === v).length;

  const summary = {
    run: { run_id: 'run-20261212T164227Z', started_at: '2026-12-12T16:42:27+00:00', finished_at: '2026-12-13T08:07:06+00:00', git_commit: '8ee6be3', models: { gemini: 'gemini-3.5-flash', gemini_fallback: ['gemini-3.5-flash-lite'], groq: 'openai/gpt-oss-120b' }, prompts: { interpret: { version: '3', sha256: '6ef5526e' }, compose: { version: '4', sha256: '594b0543' } } },
    counts: { cases: cases.length, PASS: count(cases, 'PASS'), WARN: count(cases, 'WARN'), FAIL: count(cases, 'FAIL') },
    budget: { total_usd: sum(cases, 'budget_usd'), allocated_usd: sum(cases, 'allocated_usd'), unallocated_usd: sum(cases, 'unallocated_usd'), cases_with_unallocated: cases.filter((c) => c.unallocated_usd > 0).length },
    objectives: Object.fromEntries(OBJECTIVES.map((o) => [o, cases.filter((c) => c.objective === o).length])),
    outputs: { with_proposed_test: cases.filter((c) => c.has_proposed_test).length, with_analyzed_test: cases.filter((c) => c.has_analyzed_test).length, with_creative: cases.filter((c) => c.has_creative).length, with_overrides: cases.filter((c) => c.n_overrides).length },
    campaigns: CAMPAIGNS.map(([cid, brand, title]) => {
      const cs = cases.filter((c) => c.campaign_id === cid);
      return { campaign_id: cid, brand, title, cases: cs.length, budget_usd: sum(cs, 'budget_usd'), allocated_usd: sum(cs, 'allocated_usd'), unallocated_usd: sum(cs, 'unallocated_usd'), PASS: count(cs, 'PASS'), WARN: count(cs, 'WARN'), FAIL: count(cs, 'FAIL') };
    }),
    traps: { played_window: 9, refill_excluded: 4, conditional_met: 3, conditional_not_met: 3, record_pricing: 6, future_limits_skipped: 5 },
    check_rates: [
      { group: 'evidence', name: 'brief_and_scopes_retrieved', pass: 120, warn: 0, fail: 0, skip: 0 },
      { group: 'evidence', name: 'citations_visible_at_cutoff', pass: 119, warn: 1, fail: 0, skip: 0 },
      { group: 'evidence', name: 'funded_reports_cited', pass: 118, warn: 2, fail: 0, skip: 0 },
      { group: 'reasoning', name: 'metrics_recomputed', pass: 120, warn: 0, fail: 0, skip: 0 },
      { group: 'reasoning', name: 'analyzed_tests_real', pass: 13, warn: 0, fail: 0, skip: 107 },
      { group: 'reasoning', name: 'timestamps_in_played_window', pass: 28, warn: 0, fail: 0, skip: 92 },
      { group: 'reasoning', name: 'proposed_test_complete', pass: 20, warn: 1, fail: 0, skip: 99 },
      { group: 'decision', name: 'eligible_scopes_only', pass: 120, warn: 0, fail: 0, skip: 0 },
      { group: 'decision', name: 'caps_respected', pass: 120, warn: 0, fail: 0, skip: 0 },
      { group: 'decision', name: 'secondary_limit_for_funded', pass: 119, warn: 0, fail: 1, skip: 0 },
      { group: 'decision', name: 'ranking_sanity', pass: 120, warn: 0, fail: 0, skip: 0 },
    ],
    sample_scoring: [
      { measure: 'Allocations and unallocated', value: '37/37', detail: 'exact match on every sample' },
      { measure: 'Decision metrics', value: '270/270', detail: 'value, status and meets_limit' },
      { measure: 'Analyzed tests', value: '2/2', detail: 'comparison id and arms' },
      { measure: 'Proposed tests', value: '7/7', detail: 'present where requested' },
      { measure: 'Creative recommendations', value: '7/7', detail: '0/30 added where not requested' },
      { measure: 'Citation recall', value: 94.8, text: '94.8%', detail: 'source_id overlap' },
      { measure: 'Citation precision', value: 99.3, text: '99.3%', detail: 'source_id overlap' },
    ],
    usage: {
      run_id: 'run-20261212T164227Z', requests: 120, calls: 313, live_calls: 290, cache_hits: 23, failed_calls: 2,
      input_tokens: 812345, output_tokens: 290112, total_tokens: 1102457, avg_tokens_per_request: 9187.1,
      actual_cost_usd: 0, list_cost_usd: 0.5861, list_cost_per_request_usd: 0.00488,
      per_model: [
        { provider: 'gemini', model: 'gemini-3.5-flash', calls: 241, live: 222, cache_hits: 19, input_tokens: 655210, output_tokens: 231870, list_cost_usd: 0.4931 },
        { provider: 'gemini', model: 'gemini-3.5-flash-lite', calls: 58, live: 55, cache_hits: 3, input_tokens: 131552, output_tokens: 48311, list_cost_usd: 0.0802 },
        { provider: 'groq', model: 'openai/gpt-oss-120b', calls: 14, live: 13, cache_hits: 1, input_tokens: 25583, output_tokens: 9931, list_cost_usd: 0.0128 },
      ],
      by_task: [
        { task: 'interpret', calls: 121, input_tokens: 401230, output_tokens: 160220 },
        { task: 'compose', calls: 162, input_tokens: 371090, output_tokens: 118340 },
        { task: 'repair', calls: 30, input_tokens: 40025, output_tokens: 11552 },
      ],
    },
  };

  function detail(id) {
    const c = cases.find((x) => x.case_id === id);
    if (!c) return null;
    const n = caseNum(id);
    const odd = n % 2 === 1;
    const b = c.budget_usd;
    const a1 = Math.round(c.allocated_usd * 0.4), a2 = c.allocated_usd - a1;
    const scopes = [
      { scope_id: `scope_${280 + n}`, country: 'US', region: 'New York City', audience: 'Parents 25-44', channel: 'social_feed', os: 'any', language: 'en', eligible: true, max_spend_usd: a1 + 20 },
      { scope_id: `scope_${281 + n}`, country: 'US', region: 'Chicago', audience: 'Parents 25-44', channel: 'social_feed', os: 'any', language: 'en', eligible: true, max_spend_usd: a2 },
      { scope_id: `scope_${282 + n}`, country: 'US', region: 'Austin', audience: 'Spanish-language', channel: 'video', os: 'ios', language: 'es', eligible: false, max_spend_usd: 0 },
    ];
    const allocs = [
      { ad_variant_id: 'ad_01', scope: { scope_id: scopes[0].scope_id }, allocation_usd: a1 },
      { ad_variant_id: 'ad_05', scope: { scope_id: scopes[1].scope_id }, allocation_usd: a2 },
    ].filter((x) => x.allocation_usd > 0);
    const sec = (v, num, den, status = 'confirmed') => ({ name: 'kit_eligibility_rejection_rate', unit: 'percent', value: v, numerator: num, denominator: den, status, limit: 12.0, operator: '<=', meets_limit: status === 'pending' ? null : v <= 12 });
    const metrics = [
      { ad_variant_id: 'ad_01', scope: { scope_id: scopes[0].scope_id }, spend_usd: 91, qualifying_outcomes: 21, primary: { name: 'cost_per_outcome', value: 4.33, unit: 'USD', status: 'confirmed' }, secondary: sec(8.33, 4, 48) },
      { ad_variant_id: 'ad_05', scope: { scope_id: scopes[0].scope_id }, spend_usd: 91, qualifying_outcomes: 28, primary: { name: 'cost_per_outcome', value: 3.25, unit: 'USD', status: 'confirmed' }, secondary: sec(14.29, 8, 56) },
      { ad_variant_id: 'ad_05', scope: { scope_id: scopes[1].scope_id }, spend_usd: 91, qualifying_outcomes: 15, primary: { name: 'cost_per_outcome', value: 6.07, unit: 'USD', status: 'confirmed' }, secondary: sec(8.89, 4, 45) },
      { ad_variant_id: 'ad_07', scope: { scope_id: scopes[1].scope_id }, spend_usd: 64.5, qualifying_outcomes: 9, primary: { name: 'cost_per_outcome', value: 7.17, unit: 'USD', status: 'confirmed' }, secondary: sec(null, null, null, 'pending') },
    ];
    const proposed = {
      status: 'proposed', comparison_id: null, arms: ['ad_01 (model check prompt)', 'ad_05 (general safety)'],
      varied: ['upfront dresser model eligibility check in ad copy'], held_fixed: ['placement (New York City)', 'target audience', 'offer'],
      decision_rule: 'Switch if cost_per_outcome is lower and kit_eligibility_rejection_rate <= 12.0% after both arms settle.',
      estimated_cost_usd: 50, available_for_test_usd: c.unallocated_usd, fits_budget: c.unallocated_usd >= 50, fits_deadline: true,
      sample_per_arm: 15, delivery_days: 1, review_days: 2, result_date: '2026-01-31',
    };
    const analyzed = {
      status: 'analyzed', comparison_id: 'ab-test_41', arms: ['arm_01', 'arm_02'], varied: ['Added an opening line to the existing ad copy'],
      held_fixed: ['audience eligibility', 'platform', 'placement', 'delivery dates', 'media asset', 'offer', 'CTA label'],
      finding: 'arm_01 (ad_21, Greater London) cost $8.64 per outcome (77 outcomes on $665.35); rejected claim rate 7.27% (56/770), which meets the <= 8% limit. arm_02 (ad_147) cost $3.80 per outcome (175 outcomes on $665.35); 6.86% (49/714), which meets the limit.',
    };
    const step = (type, name, extra = {}) => ({ type, name, input_summary: '{}', output_summary: '', source_ids: [], provider: null, model: null, input_tokens: null, output_tokens: null, cache_hit: null, latency_ms: null, ...extra });
    const trace = {
      run_id: summary.run.run_id, started_at: '2026-12-13T08:05:06+00:00', finished_at: '2026-12-13T08:07:06+00:00',
      steps: [
        step('tool', 'get_request', { output_summary: 'case_id, campaign_id, question, as_of, decision_deadline, budget_usd, objective', source_ids: [id] }),
        step('tool', 'get_scope_performance', { output_summary: '3 items', source_ids: ['ad_01', scopes[0].scope_id, 'delivery_750', 'outcome-report_1499', 'secondary-report_819', 'ad_05', 'delivery_752', 'outcome-report_1503', 'secondary-report_821', scopes[1].scope_id, 'delivery_751'] }),
        step('tool', 'get_ad_limits', { output_summary: '1 items', source_ids: ['ad-limit_10'] }),
        step('optimizer', 'default_plan', { input_summary: '', output_summary: `${allocs.length} funded, unallocated ${c.unallocated_usd}` }),
        step('llm', 'interpret', { input_summary: 'prompt interpret-v3 sha256=6ef5526ef185843c chars=11648', output_summary: 'overrides, needs, test_pricing, question_intent, notes', provider: 'gemini', model: 'gemini-3.5-flash', input_tokens: 3334, output_tokens: 1800, cache_hit: false, latency_ms: 61905 }),
        step('optimizer', 'allocate', { output_summary: `${allocs.length} funded, unallocated ${c.unallocated_usd}` }),
        step('validator', 'required_outputs', { input_summary: 'interpret needs: {"propose_test": true}', output_summary: 'required: {"proposed_test": true, "creative_recommendation": false}' }),
        step('tool', 'estimate_test_cost', { input_summary: '{"per_arm_usd": 22.0, "fees_usd": 6.0, "arms": 2, "sample_per_arm": 15}', output_summary: '{"estimated_cost_usd": 50.0, "fits_budget": true}' }),
        step('llm', 'compose', { input_summary: 'prompt compose-v3 sha256=594b05435111c5de chars=15899', output_summary: 'creative_recommendations, comparisons, evidence_ref_details, rationale', provider: 'gemini', model: 'gemini-3.5-flash', input_tokens: 4518, output_tokens: 1529, cache_hit: true, latency_ms: 12 }),
        ...(odd ? [step('fallback', 'creative_fallback', { output_summary: 'best-engagement segment used as creative recommendation' })] : []),
        step('validator', 'validate_row', { input_summary: '', output_summary: '0 issues: []' }),
      ],
      overrides_applied: odd ? { excluded_scopes: [{ scope_id: scopes[2].scope_id, source_id: id, reason: 'Question closes the Austin market.' }] } : {},
      overrides_dropped: odd ? [{ field: 'value_per_unit', reason: 'source not visible at cutoff', source_id: 'brief_99' }] : [],
      validator_issues: [],
      required_outputs: { proposed_test: !odd, creative_recommendation: odd, new_creative_brief: false },
      interpret_needs: { creative_inspection: odd ? ['ad_01'] : [], comparisons_to_analyze: odd ? ['ab-test_41'] : [], propose_test: !odd, new_creative_brief: false },
    };
    const checks = [
      ['evidence', 'brief_and_scopes_retrieved', 'PASS', 'Brief and 3 case scopes retrieved.'],
      ['evidence', 'citations_visible_at_cutoff', 'PASS', '12 cited sources exist and are visible by as_of.'],
      ['evidence', 'funded_reports_cited', 'PASS', 'Reports behind both funded pairs are cited.'],
      ['reasoning', 'metrics_recomputed', 'PASS', '4/4 metrics agree with the raw records.'],
      ['reasoning', 'analyzed_tests_real', odd ? 'PASS' : 'SKIP', odd ? 'ab-test_41 exists with both arms in the case.' : 'No analyzed comparison.'],
      ['reasoning', 'proposed_test_complete', c.verdict === 'WARN' ? 'WARN' : odd ? 'SKIP' : 'PASS', c.verdict === 'WARN' ? 'Request asks about a test but none is proposed.' : 'Arms, varied, held fixed, rule and feasibility present.'],
      ['decision', 'eligible_scopes_only', 'PASS', 'Only eligible scopes funded.'],
      ['decision', 'caps_respected', 'PASS', 'Scope and ad caps respected.'],
      ['decision', 'secondary_limit_for_funded', c.verdict === 'FAIL' ? 'FAIL' : 'PASS', c.verdict === 'FAIL' ? 'ad_05 funded at 14.29% against a 12% limit.' : 'Every funded pair is confirmed within the limit.'],
      ['decision', 'ranking_sanity', 'PASS', 'No better unfunded pair with spare room.'],
    ].map(([group, name, status, msg]) => ({ group, name, status, msg }));
    return {
      case_id: id,
      request: { case_id: id, campaign_id: c.campaign_id, question: QUESTIONS[n % QUESTIONS.length] + ' Count each eligible request once after fulfillment confirms it.', as_of: '2026-01-27', decision_deadline: '2026-01-30', budget_usd: String(b), objective: c.objective, success_event: 'confirmed_eligible_kit_request', outcome_value_usd: c.objective === 'net_value' ? 40 : null, incentive_cost_usd: c.objective === 'net_value' ? 6 : null, secondary_metric: 'kit_eligibility_rejection_rate', secondary_operator: '<=', secondary_limit_pct: '12.0' },
      brief: { campaign_id: c.campaign_id, brand: c.brand, title: CAMPAIGNS.find((x) => x[0] === c.campaign_id)[2], text: `# ${c.brand} brief\n\nGoal: grow **confirmed** eligible requests while keeping rejections low.\n\n## Guardrails\n- Keep the rejection rate at or under 12%.\n- Only fund placements that are eligible for the audience.\n- Cite \`signed\` quotes for test prices.\n\nCreative must show the product within the first second.` },
      plan: {
        allocations: allocs, unallocated_budget_usd: c.unallocated_usd, decision_metrics: metrics,
        creative_recommendations: odd ? [
          { ad_variant_id: 'ad_01', element: 'opening shot', reference: '00:00.0-00:01.4', proposed_change: 'Open on the anchored dresser instead of the logo card so the product shows in the first second.', reason: 'Viewers in the played window dropped 31% before 00:02.', source_id: 'video-segment_603' },
          { ad_variant_id: 'ad_05', element: 'First sentence of the ad copy', reference: 'Is your dresser on the list? Check your model and request a free kit.', proposed_change: 'Lead with the model check instead of the general safety claim.', reason: 'The model-check line drove the lower rejection rate.', source_id: 'ad_05' },
        ] : [],
        comparisons: odd ? [analyzed] : [proposed],
        evidence_refs: [
          { source_id: id, detail: `Budget ${fmt.money(b, 0)}, objective ${fmt.human(c.objective).toLowerCase()}, cutoff 2026-01-27; rejection rate must be <= 12%.` },
          { source_id: scopes[0].scope_id, detail: 'Eligible placement in New York City. Spend cap $99.' },
          { source_id: scopes[1].scope_id, detail: 'Eligible placement in Chicago. Spend cap $68.' },
          { source_id: 'outcome-report_1499', detail: 'New York City qualifying outcome report for ad_01: 21 outcomes.' },
          { source_id: 'secondary-report_819', detail: 'Kit eligibility rejection rate was 4 of 48 over 3 days (ad_01, New York City).' },
          { source_id: 'delivery_750', detail: 'ad_01 ran in New York City on 2026-01-16. $91 spent, 5,365 impressions, 174 clicks.' },
          { source_id: 'ad-limit_10', detail: 'ad_01 in New York City is capped at $47.' },
        ],
        rationale: `We allocated ${fmt.money(a1)} to ad_01 in New York City and ${fmt.money(a2)} to ad_05 in Chicago, leaving ${fmt.money(c.unallocated_usd)} unallocated because ad_05 exceeded the 12.0% rejection limit in New York City and ad_01 reached its ad cap. Raising the ad cap on ad_01 or a passing result for ad_05 in New York City would release the remaining funds.`,
      },
      evaluation: { verdict: c.verdict, reason: c.reason, checks },
      trace: MOCK_NULLS && odd ? null : trace,
      scopes,
      tags: c.tags,
    };
  }

  const samples = {
    rows: ['case_1', 'case_2', 'case_3', 'case_4', 'case_5', 'case_6'].map((id, i) => {
      const exp = [{ ad_variant_id: 'ad_0' + (i + 1), scope: { scope_id: 'scope_' + (100 + i) }, allocation_usd: 60 + i * 5 }];
      const got = i === 3 ? [{ ad_variant_id: 'ad_09', scope: { scope_id: 'scope_103' }, allocation_usd: 60 }] : exp;
      return { case_id: id, allocation_match: i !== 3, expected_allocations: exp, got_allocations: got, expected_unallocated: i * 5, got_unallocated: i === 3 ? 20 : i * 5 };
    }),
  };

  summary.missing = {};
  if (MOCK_NULLS) { summary.traps = null; summary.usage = null; summary.check_rates = null; summary.sample_scoring = null; summary.missing = { sample_run: 'code/artifacts/sample_run_llm.csv not found', usage: 'usage ledger not found' }; }

  return {
    async get(path) {
      await new Promise((r) => setTimeout(r, 180));
      if (path === '/api/summary') return structuredClone(summary);
      if (path === '/api/cases') return { cases: structuredClone(cases) };
      if (path === '/api/samples') return MOCK_NULLS ? { rows: null } : structuredClone(samples);
      if (path === '/api/health') return { ok: true, sources: { requests: 'ok', dataset: 'ok', output: 'ok', traces: 'ok', manifest: 'ok', evaluation: 'ok', sample_expected: 'ok', sample_run: MOCK_NULLS ? 'missing' : 'ok' } };
      const m = path.match(/^\/api\/cases\/(.+)$/);
      if (m) {
        const d = detail(decodeURIComponent(m[1]));
        if (!d) { const e = new Error(`Unknown case_id: ${decodeURIComponent(m[1])}`); e.status = 404; e.fromApi = true; throw e; }
        return d;
      }
      const e = new Error('Not found'); e.status = 404; throw e;
    },
  };
})();

/* =========================================================================
   API (cached; failed requests are evicted so Retry refetches)
   ========================================================================= */

async function getJSON(path) {
  if (MOCK) return mock.get(path);
  let res;
  try {
    res = await fetch(path, { headers: { Accept: 'application/json' } });
  } catch (err) {
    const e = new Error('Could not reach the dashboard server. Start it with "python code/dashboard/server.py" and reload.');
    e.cause = err;
    throw e;
  }
  if (!res.ok) {
    let body = null;
    try { body = await res.json(); } catch { /* not JSON */ }
    const e = body && body.error
      ? new Error(body.error)
      : new Error(`The dashboard API did not answer ${path} (HTTP ${res.status}). Start it with "python code/dashboard/server.py", or add ?mock=1 to the URL to preview with sample data.`);
    e.status = res.status;
    e.fromApi = !!(body && body.error);
    throw e;
  }
  return res.json();
}

const cache = new Map();
function cached(key, path) {
  if (!cache.has(key)) {
    const p = getJSON(path).catch((err) => { cache.delete(key); throw err; });
    cache.set(key, p);
  }
  return cache.get(key);
}

const api = {
  summary: () => cached('summary', '/api/summary'),
  cases: () => cached('cases', '/api/cases'),
  case: (id) => cached('case:' + id, '/api/cases/' + encodeURIComponent(id)),
  samples: () => cached('samples', '/api/samples'),
  health: () => getJSON('/api/health'),
};

/* =========================================================================
   State
   ========================================================================= */

const DEFAULT_FILTERS = { q: '', verdict: '', objective: '', campaign: '', has: '', tag: '' };
const state = {
  renderId: 0,
  firstRender: true,
  route: { name: '', path: '', params: new URLSearchParams() },
  cases: {
    filters: { ...DEFAULT_FILTERS },
    sort: { key: 'case', dir: 'asc' },
    page: 1,
    pageSize: 50,
    lastIds: null, // ids of the current filtered + sorted list, for prev/next in case detail
  },
  overview: { campaignSort: 'budget' },
  samples: { onlyMismatch: false },
};

/* =========================================================================
   Router
   ========================================================================= */

const ROUTES = [
  { name: 'overview', re: /^\/overview$/, view: viewOverview, title: 'Overview' },
  { name: 'cases', re: /^\/cases$/, view: viewCases, title: 'Cases' },
  { name: 'case', re: /^\/case\/(.+)$/, view: viewCase, title: 'Case', nav: 'cases' },
  { name: 'samples', re: /^\/samples$/, view: viewSamples, title: 'Samples' },
  { name: 'evaluation', re: /^\/evaluation$/, view: viewEvaluation, title: 'Evaluation' },
];

function parseHash() {
  const h = decodeURI(location.hash.replace(/^#/, '')) || '/overview';
  const qi = h.indexOf('?');
  const path = qi >= 0 ? h.slice(0, qi) : h;
  const params = new URLSearchParams(qi >= 0 ? h.slice(qi + 1) : '');
  return { path: path.startsWith('/') ? path : '/' + path, params };
}

async function router() {
  const { path, params } = parseHash();
  let route = ROUTES.find((r) => r.re.test(path));
  if (!route) {
    if (path === '/' || path === '') { location.replace('#/overview'); return; }
    route = null;
  }
  const id = ++state.renderId;
  const main = $('#main');
  const ctx = {
    main, params,
    match: route ? path.match(route.re) : null,
    isCurrent: () => id === state.renderId,
    setTitle: (t) => { document.title = `${t} · CampaignIQ`; },
  };
  state.route = { name: route ? route.name : 'notfound', path, params };

  $$('.app-nav a').forEach((a) => {
    const on = route && (route.nav || route.name) === a.dataset.route;
    if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });

  if (!route) {
    ctx.setTitle('Not found');
    main.innerHTML = String(stateBlock('Page not found', html`There is no view at <code>${path}</code>. <a href="#/overview">Go to the overview</a>.`));
    focusMain(ctx);
    return;
  }

  ctx.setTitle(route.title);
  main.innerHTML = String(loadingBlock());
  try {
    await route.view(ctx);
  } catch (err) {
    if (!ctx.isCurrent()) return;
    console.error(err);
    main.innerHTML = String(errorBlock(err));
    $('[data-retry]', main)?.addEventListener('click', () => { cache.clear(); router(); });
  }
  if (ctx.isCurrent()) focusMain(ctx);
}

function focusMain(ctx) {
  if (state.firstRender) { state.firstRender = false; return; }
  window.scrollTo(0, 0);
  const h1 = $('h1', ctx.main);
  const target = h1 || ctx.main;
  if (h1) h1.setAttribute('tabindex', '-1');
  target.focus({ preventScroll: true });
  announce(`${document.title.replace(' · CampaignIQ', '')} loaded`);
}

/** Update the hash query without triggering a re-render (keeps deep links in sync). */
function replaceHashQuery(path, params) {
  const qs = params.toString();
  history.replaceState(null, '', `${location.pathname}${location.search}#${path}${qs ? '?' + qs : ''}`);
}

/* =========================================================================
   Components
   ========================================================================= */

function loadingBlock(label = 'Loading…') {
  return html`<div class="state" role="status"><span class="spinner" aria-hidden="true"></span>${label}</div>`;
}
function stateBlock(title, body) {
  return html`<div class="card"><div class="state state--block"><h1>${title}</h1><p>${body}</p></div></div>`;
}
function errorBlock(err) {
  const notFound = err && err.status === 404 && err.fromApi && state.route.name === 'case';
  return html`<div class="card"><div class="state state--block" role="alert">
    <h1>${notFound ? 'Not found' : 'Something went wrong'}</h1>
    <p>${err && err.message ? err.message : 'The data could not be loaded.'}</p>
    <p class="mt">${notFound ? html`<a class="btn" href="#/cases">Back to cases</a>` : html`<button type="button" class="btn" data-retry>Retry</button>`}</p>
  </div></div>`;
}
/** Inline note for a section whose source data is missing (null). */
function missingNote(what = 'This section') {
  return html`<div class="note">${raw(ICON.info)}<span>${what} unavailable. The source file was not found for this run.</span></div>`;
}
function emptyNote(text) {
  return html`<div class="note">${raw(ICON.info)}<span>${text}</span></div>`;
}

function card({ title, sub = '', right = '', body, flush = false, id = '', foot = '', count = null }) {
  const hid = id ? `${id}-h` : '';
  return html`<section class="card" ${raw(id ? `id="${esc(id)}" aria-labelledby="${esc(hid)}"` : '')}>
    <div class="card__head"><div><h2 ${raw(hid ? `id="${esc(hid)}"` : '')}>${title}${count != null ? html` <span class="count-pill">${fmt.int(count)}</span>` : ''}</h2>${sub ? html`<div class="card__sub">${sub}</div>` : ''}</div>${right}</div>
    <div class="${flush ? 'card__body card__body--flush' : 'card__body'}">${body}</div>
    ${foot ? html`<div class="card__foot">${foot}</div>` : ''}
  </section>`;
}

function disclosure({ title, body, open = false, count = null, sub = '' }) {
  return html`<details class="card disclosure" ${open ? raw('open') : ''}>
    <summary><div><h2>${title}${count != null ? html` <span class="count-pill">${fmt.int(count)}</span>` : ''}</h2>${sub ? html`<div class="card__sub">${sub}</div>` : ''}</div>${raw(ICON.chev.replace('<svg', '<svg class="chev"'))}</summary>
    <div class="card__body">${body}</div>
  </details>`;
}

const STATUS_LABEL = { pass: 'PASS', warn: 'WARN', fail: 'FAIL', skip: 'SKIP' };
function verdictBadge(v, lg = false) {
  const k = verdictKey(v);
  const cls = STATUS_LABEL[k] ? k : 'neutral';
  const icon = ICON[k] || ICON.skip;
  return html`<span class="badge badge--${cls}${lg ? ' badge--lg' : ''}">${raw(icon)}${STATUS_LABEL[k] || (v || 'n/a')}</span>`;
}
function statusIcon(s, label) {
  const k = verdictKey(s);
  const known = ['pass', 'warn', 'fail', 'skip'].includes(k) ? k : 'skip';
  return html`<span class="status-icon ico-${known}" role="img" aria-label="${label || STATUS_LABEL[known]}">${raw(ICON[known])}</span>`;
}

function yesNo(v) {
  if (v === true) return html`<span class="limit-chip limit-chip--pass">${raw(ICON.pass)}Yes</span>`;
  if (v === false) return html`<span class="limit-chip limit-chip--fail">${raw(ICON.fail)}No</span>`;
  return DASH;
}

function limitChip(sec) {
  if (!sec) return DASH;
  const lim = `${fmt.op(sec.operator)} ${fmt.pct(sec.limit)}`;
  const st = String(sec.status || '').toLowerCase();
  if (st === 'pending' || sec.meets_limit == null) {
    return html`<span class="limit-chip limit-chip--pending">${raw(ICON.pending)}Pending</span>`;
  }
  return sec.meets_limit
    ? html`<span class="limit-chip limit-chip--pass">${raw(ICON.pass)}Meets ${lim}</span>`
    : html`<span class="limit-chip limit-chip--fail">${raw(ICON.fail)}Fails ${lim}</span>`;
}

function chips(ids, max = 8, cls = 'chip') {
  const list = (ids || []).filter((x) => x != null && x !== '');
  if (!list.length) return '';
  const shown = list.slice(0, max), rest = list.slice(max);
  return html`<div class="chips">${shown.map((s) => html`<span class="${cls}" title="${s}">${s}</span>`)}${rest.length ? html`<details class="more"><summary aria-label="Show ${rest.length} more source ids">+${rest.length} more</summary><div class="chips">${rest.map((s) => html`<span class="${cls}" title="${s}">${s}</span>`)}</div></details>` : ''}</div>`;
}

/** Horizontal stacked split: allocated segments (2px gaps) + hatched unallocated remainder. */
function splitBar(parts, unallocated, total, label) {
  const W = 1000, H = 22, gap = 4;
  const sum = total > 0 ? total : parts.reduce((a, p) => a + p.value, 0) + (unallocated || 0);
  if (!(sum > 0)) return '';
  let x = 0;
  const segs = [];
  parts.filter((p) => p.value > 0).forEach((p) => {
    const w = (p.value / sum) * W;
    segs.push(`<rect x="${x.toFixed(1)}" y="0" width="${Math.max(1, w - gap).toFixed(1)}" height="${H}" rx="3" fill="${p.color || 'var(--series-alloc)'}"><title>${esc(p.label)}: ${esc(fmt.money(p.value))}</title></rect>`);
    x += w;
  });
  if (unallocated > 0) {
    const w = W - x;
    segs.push(`<rect x="${x.toFixed(1)}" y="0" width="${Math.max(1, w).toFixed(1)}" height="${H}" rx="3" fill="url(#hatch)"><title>Unallocated: ${esc(fmt.money(unallocated))}</title></rect>`);
  }
  return html`<div class="split-bar"><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${label}">
    <defs><pattern id="hatch" patternUnits="userSpaceOnUse" width="8" height="8" patternTransform="rotate(135)"><rect width="8" height="8" fill="#dfe3e8"/><rect width="4" height="8" fill="var(--series-unalloc)"/></pattern></defs>
    ${raw(segs.join(''))}
  </svg></div>`;
}

function sortHeader(label, key, sort, { num = false, cls = '' } = {}) {
  const active = sort.key === key;
  const aria = active ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none';
  return html`<th scope="col" class="${num ? 'num ' : ''}${cls}" aria-sort="${aria}"><button type="button" class="sort-btn" data-sort="${key}">${label}${raw(ICON.sort)}</button></th>`;
}

/* =========================================================================
   Header chrome: run chip + health
   ========================================================================= */

async function loadChrome() {
  const chip = $('#run-chip');
  try {
    const s = await api.summary();
    const run = s && s.run;
    chip.innerHTML = String(html`${MOCK ? html`<span class="mock-flag" title="Rendering inline mock data">Mock data</span>` : ''}
      ${run ? html`<span>Run <span class="mono">${run.run_id || DASH}</span></span><span class="run-dates">· ${fmt.dateTime(run.finished_at || run.started_at)}</span>` : ''}`);
  } catch { chip.innerHTML = MOCK ? '<span class="mock-flag">Mock data</span>' : ''; }
  try {
    const h = await api.health();
    const src = (h && h.sources) || {};
    const vals = Object.values(src);
    const ok = vals.filter(sourceOk).length;
    const cls = vals.length && ok === vals.length ? 'ok' : ok > 0 ? 'partial' : '';
    const missingNames = Object.entries(src).filter(([, v]) => !sourceOk(v)).map(([k]) => k);
    $('#health').innerHTML = String(html`<span class="dot ${cls}" aria-hidden="true"></span>Data sources: ${ok}/${vals.length} available${missingNames.length ? ` (missing: ${missingNames.join(', ')})` : ''}`);
  } catch { $('#health').textContent = 'Data sources: unknown'; }
}

/* =========================================================================
   View: Overview
   ========================================================================= */

const TRAP_INFO = {
  played_window: ['Played video window', 'A/B tests showed a cut of the video; timestamps are cited only inside the window viewers saw.'],
  refill_excluded: ['Non-randomized refill excluded', 'Treatment arms padded by an audience-expansion refill are compared on randomized blocks only.'],
  conditional_met: ['Conditional test: condition met', '"Test only if the settled count is zero" held at the cutoff, so a test was proposed.'],
  conditional_not_met: ['Conditional test: not met', 'The condition did not hold at the cutoff, so no test was proposed.'],
  record_pricing: ['Test priced from signed records', 'Per-arm prices, fees, sample sizes and review days parsed from limit records.'],
  future_limits_skipped: ['Future-dated limits skipped', '"Next release" limits effective after the decision deadline were not applied.'],
};
const OUTPUT_INFO = [
  ['with_proposed_test', 'Proposed tests', 'follow-up test with arms and decision rule'],
  ['with_analyzed_test', 'Analyzed A/B tests', 'completed test findings'],
  ['with_creative', 'Creative recommendations', 'edits citing timestamps or copy'],
  ['with_overrides', 'Validated overrides', 'question-driven, cited constraints'],
];

async function viewOverview(ctx) {
  const s = await api.summary();
  if (!ctx.isCurrent()) return;
  const run = s.run || {};
  const counts = s.counts;
  const budget = s.budget;
  const usage = s.usage;

  const head = html`<div class="page-head">
    <div class="page-head__title">
      <span class="eyebrow">Scored run</span>
      <h1>Run overview</h1>
      <div class="page-head__meta">
        <span>Run <b class="mono">${run.run_id || DASH}</b></span>
        <span>Started <b>${fmt.dateTime(run.started_at)}</b></span>
        <span>Finished <b>${fmt.dateTime(run.finished_at)}</b></span>
        ${run.git_commit ? html`<span title="${run.git_commit_in_history === false ? 'Commit recorded when the run started; the repository history was later rewritten, so this hash is not in the published history.' : 'Commit recorded when the run started'}">Commit <b class="mono">${String(run.git_commit).slice(0, 7)}</b>${run.git_commit_in_history === false ? ' (pre-rewrite)' : ''}</span>` : ''}
        ${(run.models_used && run.models_used.length) ? html`<span>Models used <b>${run.models_used.join(', ')}</b></span>` : listModels(run.models).length ? html`<span>Models <b>${listModels(run.models).join(', ')}</b></span>` : ''}
        ${listPrompts(run.prompts).length ? html`<span>Prompts <b>${listPrompts(run.prompts).join(', ')}</b></span>` : ''}
        ${s.run == null ? html`<span>Run manifest not found</span>` : ''}
      </div>
    </div>
    <a class="btn" href="#/cases">Browse all cases ${raw(ICON.right)}</a>
  </div>`;

  const hasVerdicts = counts && ['PASS', 'WARN', 'FAIL'].some((k) => isNum(counts[k]));
  ctx.main.innerHTML = String(html`${head}
    ${missingBanner(s.missing)}
    ${kpiRow(s)}
    <div class="grid grid--1-2">
      ${card({ id: 'verdicts', title: 'Evaluator verdicts', sub: 'One verdict per request', body: hasVerdicts ? verdictDonut(counts) : missingNote('Verdict data') })}
      ${card({ id: 'campaigns', title: 'Budget allocation by campaign', sub: 'Allocated vs held back, per client campaign. Select a row to see its cases.', flush: true,
        right: Array.isArray(s.campaigns) && s.campaigns.length ? html`<div class="seg" role="group" aria-label="Sort campaigns by">
          <button type="button" data-csort="budget" aria-pressed="${state.overview.campaignSort === 'budget'}">Budget</button>
          <button type="button" data-csort="unallocated" aria-pressed="${state.overview.campaignSort === 'unallocated'}">Unallocated</button>
          <button type="button" data-csort="brand" aria-pressed="${state.overview.campaignSort === 'brand'}">Brand</button></div>` : '',
        body: html`<div id="camp-chart">${campaignChart(s.campaigns)}</div>` })}
    </div>
    <div class="grid grid--2 mt">
      ${card({ id: 'outputs', title: 'Outputs mix', sub: counts ? `Share of ${fmt.int(counts.cases)} plans that include each output` : '', body: outputsMix(s.outputs, s.objectives, counts) })}
      ${card({ id: 'traps', title: 'Evidence traps handled', sub: 'Dataset patterns detected in code and explained in the plan', body: trapsList(s.traps) })}
    </div>
    <div class="mt">
      ${card({ id: 'models', title: 'Model usage', sub: usage ? `${fmt.int(usage.calls)} calls · ${fmt.int(usage.total_tokens)} tokens · ${fmt.int(usage.cache_hits)} cache hits` : '', flush: true,
        right: html`<a class="btn btn--sm btn--ghost" href="#/evaluation">Usage details ${raw(ICON.right)}</a>`,
        body: usage ? modelTable(usage.per_model, usage) : html`<div class="card__body">${missingNote('Usage data')}</div>` })}
    </div>`);

  $$('[data-csort]', ctx.main).forEach((b) => b.addEventListener('click', () => {
    state.overview.campaignSort = b.dataset.csort;
    $$('[data-csort]', ctx.main).forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    $('#camp-chart', ctx.main).innerHTML = String(campaignChart(s.campaigns));
  }));
}

function kpiRow(s) {
  const c = s.counts, b = s.budget, u = s.usage;
  const tile = (label, value, note, extra = '', wide = false) => html`<div class="card kpi${wide ? ' kpi--wide' : ''}"><span class="kpi__label">${label}</span><span class="kpi__value">${value}</span>${extra}${note ? html`<span class="kpi__note">${note}</span>` : ''}</div>`;
  const nCamp = Array.isArray(s.campaigns) ? s.campaigns.length : null;
  const tiles = [];
  tiles.push(c ? tile('Requests planned', fmt.int(c.cases), nCamp != null ? `${plural(nCamp, 'campaign')}` : '') : tile('Requests planned', DASH, 'Counts unavailable'));
  if (c && !isNum(c.PASS)) tiles.push(tile('Pass rate', DASH, 'Evaluation results not found'));
  else if (c) {
    const total = (c.PASS || 0) + (c.WARN || 0) + (c.FAIL || 0);
    tiles.push(tile('Pass rate', fmt.share(c.PASS, total), '', html`<div class="kpi__verdicts">
      <span class="ico-pass" title="PASS">${raw(ICON.pass.replace('<svg', '<svg width="13" height="13"'))}<span style="color:var(--good-ink)">${fmt.int(c.PASS)} PASS</span></span>
      <span class="ico-warn" title="WARN">${raw(ICON.warn.replace('<svg', '<svg width="13" height="13"'))}<span style="color:var(--warn-ink)">${fmt.int(c.WARN)} WARN</span></span>
      <span class="ico-fail" title="FAIL">${raw(ICON.fail.replace('<svg', '<svg width="13" height="13"'))}<span style="color:var(--bad-ink)">${fmt.int(c.FAIL)} FAIL</span></span></div>`, true));
  }
  if (b) {
    tiles.push(tile('Budget requested', fmt.money(b.total_usd), 'Sum of client budgets'));
    tiles.push(tile('Allocated', fmt.money(b.allocated_usd), `${fmt.share(b.allocated_usd, b.total_usd)} of budget`,
      html`<div class="meter" aria-hidden="true"><i style="width:${(100 * (b.allocated_usd || 0)) / (b.total_usd || 1)}%;background:var(--series-alloc)"></i><i style="flex:1" class="sw--unalloc"></i></div>`));
    tiles.push(tile('Unallocated', fmt.money(b.unallocated_usd), `Held back in ${plural(b.cases_with_unallocated || 0, 'case')}`));
  } else {
    tiles.push(tile('Budget', DASH, 'Budget data unavailable'));
  }
  if (u) {
    tiles.push(tile('Tokens per request', fmt.int(u.avg_tokens_per_request), `${fmt.int(u.total_tokens)} total over ${fmt.int(u.calls)} calls`));
    tiles.push(tile('Cost', fmt.money(u.actual_cost_usd), `${fmt.money(u.list_cost_usd)} at list prices · ${fmt.money(u.list_cost_per_request_usd, 4)} per request`));
  } else {
    tiles.push(tile('Tokens and cost', DASH, 'Usage report unavailable'));
  }
  return html`<div class="grid grid--kpi">${tiles}</div>`;
}

function verdictDonut(c) {
  const data = [
    { k: 'PASS', v: c.PASS || 0, color: 'var(--good)' },
    { k: 'WARN', v: c.WARN || 0, color: 'var(--warn)' },
    { k: 'FAIL', v: c.FAIL || 0, color: 'var(--bad)' },
  ];
  const total = data.reduce((a, d) => a + d.v, 0);
  const R = 62, SW = 18, C = 2 * Math.PI * R;
  const nonzero = data.filter((d) => d.v > 0);
  const gap = nonzero.length > 1 ? 3 : 0;
  const minLen = 6;
  // Lengths with a visible minimum for tiny non-zero slices, re-normalized to the circumference.
  let lens = data.map((d) => (d.v > 0 ? Math.max(minLen, (d.v / (total || 1)) * C) : 0));
  const over = lens.reduce((a, b) => a + b, 0) - C;
  if (over > 0) { const iMax = lens.indexOf(Math.max(...lens)); lens[iMax] -= over; }
  let offset = 0;
  const arcs = data.map((d, i) => {
    if (!lens[i]) return '';
    const len = Math.max(0.5, lens[i] - gap);
    const a = `<circle cx="80" cy="80" r="${R}" fill="none" stroke="${d.color}" stroke-width="${SW}" stroke-dasharray="${len.toFixed(2)} ${(C - len).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 80 80)"><title>${d.k}: ${fmt.int(d.v)} (${fmt.share(d.v, total)})</title></circle>`;
    offset += lens[i];
    return a;
  }).join('');
  const label = `Verdicts: ${data.map((d) => `${fmt.int(d.v)} ${d.k}`).join(', ')} of ${fmt.int(total)} requests`;
  return html`<div class="donut-wrap">
    <svg class="donut" viewBox="0 0 160 160" role="img" aria-label="${label}">
      <circle cx="80" cy="80" r="${R}" fill="none" stroke="var(--surface-3)" stroke-width="${SW}"/>
      ${raw(arcs)}
      <text x="80" y="80" text-anchor="middle" class="donut__center-value">${fmt.share(c.PASS, total)}</text>
      <text x="80" y="99" text-anchor="middle" class="donut__center-label">pass · ${fmt.int(total)} cases</text>
    </svg>
    <ul class="legend" style="flex:1;min-width:150px">
      ${data.map((d) => html`<li><span class="sw" style="background:${d.color}" aria-hidden="true"></span>
        <a href="#/cases?verdict=${d.k}" aria-label="${fmt.int(d.v)} ${d.k} cases, view them">${verdictBadge(d.k)}</a>
        <span class="val">${fmt.int(d.v)} <span class="muted" style="color:var(--text-3);font-weight:500">${fmt.share(d.v, total)}</span></span></li>`)}
    </ul>
  </div>`;
}

function campaignChart(campaigns) {
  if (campaigns == null) return html`<div class="card__body">${missingNote('Campaign data')}</div>`;
  if (!campaigns.length) return html`<div class="card__body">${emptyNote('No campaigns in this run.')}</div>`;
  const key = state.overview.campaignSort;
  const rows = [...campaigns].sort((a, b) => key === 'brand' ? String(a.brand).localeCompare(String(b.brand))
    : key === 'unallocated' ? (b.unallocated_usd || 0) - (a.unallocated_usd || 0) : (b.budget_usd || 0) - (a.budget_usd || 0));
  const max = Math.max(...rows.map((r) => r.budget_usd || 0), 1);
  const W = 1000, H = 14, gap = 4;
  const bar = (r) => {
    const wa = ((r.allocated_usd || 0) / max) * W;
    const wu = ((r.unallocated_usd || 0) / max) * W;
    return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true" focusable="false">
      <rect x="0" y="0" width="${W}" height="${H}" fill="var(--surface-2)"/>
      ${wa > 0 ? `<rect x="0" y="0" width="${Math.max(2, wa - (wu > 0 ? gap : 0)).toFixed(1)}" height="${H}" rx="2" fill="var(--series-alloc)"/>` : ''}
      ${wu > 0 ? `<rect x="${wa.toFixed(1)}" y="0" width="${Math.max(2, wu).toFixed(1)}" height="${H}" rx="2" fill="url(#hatch-c)"/>` : ''}
    </svg>`;
  };
  return html`
    <svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false"><defs><pattern id="hatch-c" patternUnits="userSpaceOnUse" width="8" height="8" patternTransform="rotate(135)"><rect width="8" height="8" fill="#dfe3e8"/><rect width="4" height="8" fill="var(--series-unalloc)"/></pattern></defs></svg>
    <div style="padding:0 18px 8px"><ul class="legend legend--row" aria-label="Legend">
      <li><span class="sw sw--alloc" aria-hidden="true"></span>Allocated</li>
      <li><span class="sw sw--unalloc" aria-hidden="true"></span>Unallocated (held back)</li>
    </ul></div>
    <div class="axis-row" aria-hidden="true"><span></span><span class="ticks"><span>$0</span><span>${fmt.moneyAxis(max / 2)}</span><span>${fmt.moneyAxis(max)}</span></span><span style="text-align:right">Allocated of budget</span></div>
    <ul class="camp-list" aria-label="Campaigns">
      ${rows.map((r) => html`<li><a class="camp-row" href="#/cases?campaign=${encodeURIComponent(r.campaign_id)}"
          aria-label="${r.brand}, ${r.title || r.campaign_id}: ${fmt.money(r.allocated_usd)} allocated, ${fmt.money(r.unallocated_usd)} unallocated of ${fmt.money(r.budget_usd)} over ${plural(r.cases || 0, 'case')}${r.WARN ? `, ${r.WARN} WARN` : ''}${r.FAIL ? `, ${r.FAIL} FAIL` : ''}">
        <span class="camp-row__name"><b>${r.brand || r.campaign_id}</b><span>${r.title || r.campaign_id} · ${plural(r.cases || 0, 'case')}</span></span>
        ${raw(bar(r))}
        <span class="camp-row__val"><b>${fmt.money(r.allocated_usd)}</b><span class="camp-row__of">of ${fmt.money(r.budget_usd)}${r.WARN ? html`<span class="warnmark">${r.WARN} WARN</span>` : ''}${r.FAIL ? html`<span class="failmark">${r.FAIL} FAIL</span>` : ''}</span></span>
      </a></li>`)}
    </ul>`;
}

function outputsMix(outputs, objectives, counts) {
  const total = counts ? counts.cases : null;
  const part1 = outputs == null ? missingNote('Output counts') : html`<ul class="hbars">
    ${OUTPUT_INFO.map(([k, label, hint]) => {
      const v = outputs[k] || 0;
      return html`<li class="hbar"><span class="hbar__label">${label}<small>${hint}</small></span>
        <span class="hbar__val">${fmt.int(v)}<small>${total ? fmt.share(v, total) : ''}</small></span>
        <span class="hbar__track" aria-hidden="true"><span class="hbar__fill" style="display:block;width:${total ? Math.max(0.4, (100 * v) / total) : 0}%"></span></span></li>`;
    })}
  </ul>`;
  let part2 = '';
  if (objectives && Object.keys(objectives).length) {
    const entries = Object.entries(objectives).sort((a, b) => b[1] - a[1]);
    const sum = entries.reduce((a, [, v]) => a + v, 0);
    part2 = html`<h3 class="sub-h" style="margin-top:20px">Client objectives</h3>
      <ul class="hbars">${entries.map(([k, v]) => html`<li class="hbar"><a class="hbar__label" href="#/cases?objective=${encodeURIComponent(k)}">${fmt.human(k)}</a>
        <span class="hbar__val">${fmt.int(v)}<small>${fmt.share(v, sum)}</small></span>
        <span class="hbar__track" aria-hidden="true"><span class="hbar__fill" style="display:block;width:${(100 * v) / (sum || 1)}%;background:var(--series-alloc-2)"></span></span></li>`)}</ul>`;
  } else if (objectives == null) {
    part2 = html`<div class="mt">${missingNote('Objective counts')}</div>`;
  }
  return html`${part1}${part2}`;
}

function trapsList(traps) {
  if (traps == null) return missingNote('Trap counts');
  const keys = [...Object.keys(TRAP_INFO).filter((k) => k in traps), ...Object.keys(traps).filter((k) => !(k in TRAP_INFO))];
  if (!keys.length) return emptyNote('No traps recorded.');
  return html`<ul class="traps">${keys.map((k) => {
    const [t, d] = TRAP_INFO[k] || [fmt.human(k), ''];
    return html`<li class="trap"><span class="trap__n">${fmt.int(traps[k])}</span><span class="trap__t">${t}</span><span class="trap__d">${d}</span></li>`;
  })}</ul>`;
}

function modelTable(perModel, usage) {
  if (!Array.isArray(perModel) || !perModel.length) return html`<div class="card__body">${emptyNote('No model calls recorded.')}</div>`;
  const tot = (m) => (m.input_tokens || 0) + (m.output_tokens || 0);
  const max = Math.max(...perModel.map(tot), 1);
  const rows = [...perModel].sort((a, b) => tot(b) - tot(a));
  return html`<div class="table-wrap" tabindex="0" role="region" aria-label="Model usage table"><table class="data">
    <thead><tr><th scope="col">Model</th><th scope="col" class="num">Calls</th><th scope="col" class="num col-opt-md">Live</th><th scope="col" class="num col-opt-md">Cache hits</th>
      <th scope="col" class="num">Input tokens</th><th scope="col" class="num">Output tokens</th><th scope="col">Share of tokens</th><th scope="col" class="num">List cost</th></tr></thead>
    <tbody>${rows.map((m) => html`<tr>
      <td class="nowrap"><span class="mono">${m.model}</span> <span class="muted">· ${m.provider || ''}</span></td>
      <td class="num">${fmt.int(m.calls)}</td><td class="num col-opt-md">${fmt.int(m.live)}</td><td class="num col-opt-md">${fmt.int(m.cache_hits)}</td>
      <td class="num">${fmt.int(m.input_tokens)}</td><td class="num">${fmt.int(m.output_tokens)}</td>
      <td><div class="inline-bar"><div class="inline-bar__track" aria-hidden="true"><i style="width:${(100 * (m.input_tokens || 0)) / max}%;background:var(--series-alloc)"></i><i style="width:${(100 * (m.output_tokens || 0)) / max}%;background:var(--step-llm)"></i></div><span class="inline-bar__val">${fmt.share(tot(m), usage.total_tokens || perModel.reduce((a, x) => a + tot(x), 0))}</span></div></td>
      <td class="num">${fmt.money(m.list_cost_usd, 4)}</td></tr>`)}</tbody>
  </table></div>
  <div class="card__foot"><ul class="legend legend--row"><li><span class="sw" style="background:var(--series-alloc)" aria-hidden="true"></span>Input tokens</li><li><span class="sw" style="background:var(--step-llm)" aria-hidden="true"></span>Output tokens</li></ul></div>`;
}

/* =========================================================================
   View: Cases (filter, search, sort, paginate)
   ========================================================================= */

const VERDICT_RANK = { FAIL: 0, WARN: 1, PASS: 2 };
const HAS_FILTERS = {
  proposed: ['Proposed test', (c) => c.has_proposed_test],
  analyzed: ['Analyzed A/B test', (c) => c.has_analyzed_test],
  creative: ['Creative recommendations', (c) => c.has_creative],
  overrides: ['Validated overrides', (c) => (c.n_overrides || 0) > 0],
  unallocated: ['Unallocated budget', (c) => (c.unallocated_usd || 0) > 0],
};
const SORTERS = {
  case: (c) => caseNum(c.case_id),
  brand: (c) => String(c.brand || '').toLowerCase(),
  objective: (c) => String(c.objective || ''),
  budget: (c) => c.budget_usd || 0,
  allocated: (c) => c.allocated_usd || 0,
  unallocated: (c) => c.unallocated_usd || 0,
  allocs: (c) => c.n_allocations || 0,
  verdict: (c) => VERDICT_RANK[String(c.verdict).toUpperCase()] ?? 3,
};

function filterCases(all) {
  const f = state.cases.filters;
  const q = f.q.trim().toLowerCase();
  const has = HAS_FILTERS[f.has];
  let list = all.filter((c) =>
    (!f.verdict || String(c.verdict).toUpperCase() === f.verdict) &&
    (!f.objective || c.objective === f.objective) &&
    (!f.campaign || c.campaign_id === f.campaign) &&
    (!f.tag || (c.tags || []).includes(f.tag)) &&
    (!has || has[1](c)) &&
    (!q || `${c.case_id} ${c.brand} ${c.campaign_id} ${c.question_short}`.toLowerCase().includes(q)));
  const { key, dir } = state.cases.sort;
  const get = SORTERS[key] || SORTERS.case;
  const mul = dir === 'asc' ? 1 : -1;
  list = list.slice().sort((a, b) => {
    const x = get(a), y = get(b);
    const r = x < y ? -1 : x > y ? 1 : 0;
    return r * mul || caseNum(a.case_id) - caseNum(b.case_id);
  });
  return list;
}

async function viewCases(ctx) {
  const data = await api.cases();
  if (!ctx.isCurrent()) return;
  const all = (data && data.cases) || [];
  const cs = state.cases;

  // Deep-link params override remembered filters.
  const p = ctx.params;
  if ([...p.keys()].length) {
    cs.filters = { ...DEFAULT_FILTERS };
    for (const k of Object.keys(DEFAULT_FILTERS)) if (p.get(k)) cs.filters[k] = p.get(k);
    if (p.get('sort')) { const [k, d] = p.get('sort').split(':'); if (SORTERS[k]) cs.sort = { key: k, dir: d === 'desc' ? 'desc' : 'asc' }; }
    cs.page = Math.max(1, Number(p.get('page')) || 1);
  }

  const uniq = (fn) => [...new Set(all.flatMap(fn).filter(Boolean))];
  const objectives = uniq((c) => [c.objective]).sort();
  const campaigns = [...new Map(all.map((c) => [c.campaign_id, c.brand])).entries()].sort((a, b) => String(a[1]).localeCompare(String(b[1])));
  const tags = uniq((c) => c.tags || []).sort();
  const f = cs.filters;
  const opt = (v, label, cur) => html`<option value="${v}" ${v === cur ? raw('selected') : ''}>${label}</option>`;

  ctx.main.innerHTML = String(html`
    <div class="page-head"><div class="page-head__title"><span class="eyebrow">Scored requests</span><h1>Cases</h1>
      <div class="page-head__meta"><span>${plural(all.length, 'client request')} · search, filter and sort, then open a case for its full plan, checks and trace</span></div></div></div>
    ${missingBanner(data && data.missing)}
    <section class="card" aria-labelledby="cases-h">
      <h2 id="cases-h" class="sr-only">Case list</h2>
      <form class="toolbar" role="search" aria-label="Filter cases" onsubmit="return false">
        <div class="field field--grow"><label for="f-q">Search</label>
          <div class="search">${raw(ICON.search)}<input id="f-q" class="input" type="search" placeholder="Case id, brand or question text" value="${f.q}" autocomplete="off"></div></div>
        <div class="field"><label for="f-verdict">Verdict</label><select id="f-verdict" class="select" data-f="verdict">
          ${opt('', 'All verdicts', f.verdict)}${['PASS', 'WARN', 'FAIL'].map((v) => opt(v, v, f.verdict))}</select></div>
        <div class="field"><label for="f-objective">Objective</label><select id="f-objective" class="select" data-f="objective">
          ${opt('', 'All objectives', f.objective)}${objectives.map((o) => opt(o, fmt.human(o), f.objective))}</select></div>
        <div class="field"><label for="f-campaign">Campaign</label><select id="f-campaign" class="select" data-f="campaign" style="max-width:200px">
          ${opt('', 'All campaigns', f.campaign)}${campaigns.map(([id, brand]) => opt(id, `${brand || id}`, f.campaign))}</select></div>
        <div class="field"><label for="f-has">Includes</label><select id="f-has" class="select" data-f="has">
          ${opt('', 'Anything', f.has)}${Object.entries(HAS_FILTERS).map(([k, [label]]) => opt(k, label, f.has))}</select></div>
        ${tags.length ? html`<div class="field"><label for="f-tag">Tag</label><select id="f-tag" class="select" data-f="tag" style="max-width:180px">
          ${opt('', 'All tags', f.tag)}${tags.map((t) => opt(t, fmt.human(t), f.tag))}</select></div>` : ''}
        <div class="field"><span class="sr-only">Reset</span><button type="button" class="btn btn--ghost" id="f-reset">Reset</button></div>
      </form>
      <div class="result-line" id="result-line" aria-live="polite"></div>
      <div class="table-wrap" id="cases-table" tabindex="-1"></div>
      <div class="pager" id="pager"></div>
    </section>`);

  const update = ({ resetPage = false, focusTable = false } = {}) => {
    if (resetPage) cs.page = 1;
    const list = filterCases(all);
    cs.lastIds = list.map((c) => c.case_id);
    const pages = Math.max(1, Math.ceil(list.length / cs.pageSize));
    cs.page = Math.min(cs.page, pages);
    const start = (cs.page - 1) * cs.pageSize;
    const rows = list.slice(start, start + cs.pageSize);

    const active = Object.entries(cs.filters).filter(([, v]) => v);
    $('#result-line', ctx.main).innerHTML = String(html`<span><strong>${fmt.int(list.length)}</strong> of ${fmt.int(all.length)} cases</span>
      ${active.length ? html`<span class="chips">${active.map(([k, v]) => html`<span class="tag">${k === 'q' ? `“${v}”` : k === 'has' ? HAS_FILTERS[v]?.[0] || v : k === 'campaign' ? (campaigns.find((c) => c[0] === v)?.[1] || v) : fmt.human(v)}</span>`)}</span>` : ''}
      <span style="margin-left:auto">${fmt.money(list.reduce((a, c) => a + (c.budget_usd || 0), 0))} budget · ${fmt.money(list.reduce((a, c) => a + (c.unallocated_usd || 0), 0))} unallocated</span>`);

    const s = cs.sort;
    $('#cases-table', ctx.main).innerHTML = String(list.length ? html`<table class="data" aria-describedby="result-line">
      <caption class="sr-only">Cases, sortable by column. Page ${cs.page} of ${pages}.</caption>
      <thead><tr>
        ${sortHeader('Case', 'case', s)}${sortHeader('Brand', 'brand', s)}${sortHeader('Objective', 'objective', s, { cls: 'col-opt' })}
        <th scope="col" class="col-opt-md">Question</th>
        ${sortHeader('Budget', 'budget', s, { num: true })}${sortHeader('Allocated', 'allocated', s, { num: true })}${sortHeader('Unallocated', 'unallocated', s, { num: true })}
        ${sortHeader('Allocs', 'allocs', s, { num: true, cls: 'col-opt' })}
        <th scope="col"><span aria-hidden="true">Outputs</span><span class="sr-only">Outputs: proposed test, analyzed test, creative, overrides</span></th>
        ${sortHeader('Verdict', 'verdict', s)}
      </tr></thead>
      <tbody>${rows.map((c) => html`<tr class="clickable" data-id="${c.case_id}">
        <td class="nowrap"><a href="#/case/${encodeURIComponent(c.case_id)}" class="mono">${c.case_id}</a></td>
        <td class="nowrap">${c.brand || DASH}</td>
        <td class="nowrap muted col-opt">${fmt.human(c.objective)}</td>
        <td class="col-opt-md"><div class="q-cell" title="${c.question_short || ''}">${c.question_short || DASH}</div></td>
        <td class="num">${fmt.money(c.budget_usd)}</td>
        <td class="num">${fmt.money(c.allocated_usd)}</td>
        <td class="num ${c.unallocated_usd > 0 ? '' : 'muted'}">${fmt.money(c.unallocated_usd)}</td>
        <td class="num col-opt">${fmt.int(c.n_allocations)}</td>
        <td>${outputIcons(c)}</td>
        <td title="${c.reason || ''}">${verdictBadge(c.verdict)}</td>
      </tr>`)}</tbody></table>` : html`<div class="card__body">${emptyNote('No cases match these filters.')} <p class="mt"><button type="button" class="btn" data-clear>Clear filters</button></p></div>`);

    $('#pager', ctx.main).innerHTML = String(html`<span>Showing ${list.length ? fmt.int(start + 1) : 0}–${fmt.int(Math.min(start + cs.pageSize, list.length))} of ${fmt.int(list.length)}</span>
      <div class="pager__ctrls">
        <label for="f-size" class="sr-only">Rows per page</label>
        <select id="f-size" class="select" style="height:28px">${[25, 50, 100, 250].map((n) => html`<option value="${n}" ${n === cs.pageSize ? raw('selected') : ''}>${n} per page</option>`)}</select>
        <button type="button" class="btn btn--sm" data-page="prev" ${cs.page <= 1 ? raw('disabled') : ''} aria-label="Previous page">${raw(ICON.left)}</button>
        <span aria-live="polite">Page ${cs.page} of ${pages}</span>
        <button type="button" class="btn btn--sm" data-page="next" ${cs.page >= pages ? raw('disabled') : ''} aria-label="Next page">${raw(ICON.right)}</button>
      </div>`);

    // Keep the URL in sync so the current list is shareable.
    const qp = new URLSearchParams();
    for (const [k, v] of Object.entries(cs.filters)) if (v) qp.set(k, v);
    if (cs.sort.key !== 'case' || cs.sort.dir !== 'asc') qp.set('sort', `${cs.sort.key}:${cs.sort.dir}`);
    if (cs.page > 1) qp.set('page', cs.page);
    replaceHashQuery('/cases', qp);
    if (focusTable) $('#cases-table', ctx.main).focus({ preventScroll: true });
  };

  const setFilter = (k, v) => { cs.filters[k] = v; update({ resetPage: true }); };
  let t;
  $('#f-q', ctx.main).addEventListener('input', (e) => { clearTimeout(t); t = setTimeout(() => setFilter('q', e.target.value), 120); });
  $$('select[data-f]', ctx.main).forEach((sel) => sel.addEventListener('change', () => setFilter(sel.dataset.f, sel.value)));
  const resetAll = () => {
    cs.filters = { ...DEFAULT_FILTERS };
    $('#f-q', ctx.main).value = '';
    $$('select[data-f]', ctx.main).forEach((sel) => { sel.value = ''; });
    update({ resetPage: true });
  };
  $('#f-reset', ctx.main).addEventListener('click', resetAll);

  ctx.main.addEventListener('click', (e) => {
    const sortBtn = e.target.closest('[data-sort]');
    if (sortBtn) {
      const k = sortBtn.dataset.sort;
      cs.sort = cs.sort.key === k ? { key: k, dir: cs.sort.dir === 'asc' ? 'desc' : 'asc' } : { key: k, dir: ['budget', 'allocated', 'unallocated', 'allocs'].includes(k) ? 'desc' : 'asc' };
      update({ resetPage: true });
      $(`[data-sort="${k}"]`, ctx.main)?.focus();
      return;
    }
    const pg = e.target.closest('[data-page]');
    if (pg) { cs.page += pg.dataset.page === 'next' ? 1 : -1; update(); $(`[data-page="${pg.dataset.page}"]`, ctx.main)?.focus(); if ($(`[data-page="${pg.dataset.page}"]`, ctx.main)?.disabled) $('#cases-table', ctx.main).focus(); return; }
    if (e.target.closest('[data-clear]')) { resetAll(); return; }
    const tr = e.target.closest('tr[data-id]');
    if (tr && !e.target.closest('a,button')) location.hash = `#/case/${encodeURIComponent(tr.dataset.id)}`;
  });
  ctx.main.addEventListener('change', (e) => {
    if (e.target.id === 'f-size') { cs.pageSize = Number(e.target.value) || 50; update({ resetPage: true }); $('#f-size', ctx.main)?.focus(); }
  });

  update();
}

function outputIcons(c) {
  const items = [
    ['T', 'Proposed test', c.has_proposed_test],
    ['A', 'Analyzed A/B test', c.has_analyzed_test],
    ['C', 'Creative recommendations', c.has_creative],
    ['O', `Overrides${c.n_overrides ? ` (${c.n_overrides})` : ''}`, (c.n_overrides || 0) > 0],
  ];
  const on = items.filter((i) => i[2]).map((i) => i[1]);
  return html`<span class="out-icons" role="img" aria-label="${on.length ? on.join(', ') : 'No extra outputs'}">${items.map(([l, t, v]) => html`<span class="out-icon${v ? ' on' : ''}" title="${t}${v ? '' : ': none'}">${l}</span>`)}</span>`;
}

/* =========================================================================
   View: Case detail
   ========================================================================= */

async function viewCase(ctx) {
  const id = decodeURIComponent(ctx.match[1]);
  ctx.setTitle(id);
  const [d, list] = await Promise.all([api.case(id), api.cases().catch(() => null)]);
  if (!ctx.isCurrent()) return;

  // Prev/next follows the last filtered list when it contains this case, else all cases by number.
  let ids = state.cases.lastIds && state.cases.lastIds.includes(id) ? state.cases.lastIds : null;
  let scopeLabel = 'filtered list';
  if (!ids && list && list.cases) { ids = list.cases.map((c) => c.case_id).sort((a, b) => caseNum(a) - caseNum(b)); scopeLabel = 'all cases'; }
  const pos = ids ? ids.indexOf(id) : -1;
  const prev = pos > 0 ? ids[pos - 1] : null;
  const next = pos >= 0 && pos < ids.length - 1 ? ids[pos + 1] : null;
  const row = list && list.cases ? list.cases.find((c) => c.case_id === id) : null;

  const req = d.request || {};
  const plan = d.plan;
  const ev = d.evaluation;
  const brief = d.brief;
  const scopes = Array.isArray(d.scopes) ? d.scopes : [];
  const scopeMap = new Map(scopes.map((s) => [s.scope_id, s]));
  const verdict = (ev && ev.verdict) || (row && row.verdict);
  const tags = d.tags || (row && row.tags) || [];

  const navBtn = (target, dir, label) => target
    ? html`<a class="btn btn--sm" href="#/case/${encodeURIComponent(target)}" rel="${dir}" aria-label="${label}: ${target}" title="${label} (${dir === 'prev' ? '[' : ']'})">${dir === 'prev' ? raw(ICON.left) : ''}${dir === 'prev' ? 'Prev' : 'Next'}${dir === 'next' ? raw(ICON.right) : ''}</a>`
    : html`<span class="btn btn--sm" aria-disabled="true">${dir === 'prev' ? raw(ICON.left) : ''}${dir === 'prev' ? 'Prev' : 'Next'}${dir === 'next' ? raw(ICON.right) : ''}</span>`;

  const head = html`<div class="page-head">
    <div class="page-head__title">
      <nav class="crumbs" aria-label="Breadcrumb"><a href="#/cases">Cases</a><span aria-hidden="true">/</span><span aria-current="page">${id}</span></nav>
      <div class="case-title"><h1>${id}</h1>${verdict ? verdictBadge(verdict, true) : ''}</div>
      <div class="page-head__meta">
        <span><b>${(brief && brief.brand) || (row && row.brand) || DASH}</b>${brief && brief.title ? ` · ${brief.title}` : ''}</span>
        <span class="mono">${req.campaign_id || (row && row.campaign_id) || ''}</span>
        ${ev && ev.reason && verdictKey(verdict) !== 'pass' ? html`<span style="color:var(--text-2)">${ev.reason}</span>` : ''}
      </div>
      ${tags.length ? html`<div class="chips" aria-label="Tags">${tags.map((t) => html`<a class="tag" href="#/cases?tag=${encodeURIComponent(t)}">${fmt.human(t)}</a>`)}</div>` : ''}
    </div>
    <div class="case-nav">
      ${ids ? html`<span class="case-nav__pos">${fmt.int(pos + 1)} of ${fmt.int(ids.length)} in ${scopeLabel}</span>` : ''}
      ${navBtn(prev, 'prev', 'Previous case')}${navBtn(next, 'next', 'Next case')}
    </div>
  </div>`;

  ctx.main.innerHTML = String(html`${head}
    ${missingBanner(d.missing)}
    <div class="grid grid--main-rail">
      <div class="stack">
        ${requestCard(req)}
        ${plan ? html`
          ${allocationCard(plan, req, scopeMap)}
          ${metricsCard(plan, scopeMap)}
          ${comparisonsCard(plan.comparisons)}
          ${creativesCard(plan.creative_recommendations)}
          ${card({ id: 'rationale', title: 'Rationale', body: plan.rationale ? html`<div class="prose"><p>${plan.rationale}</p></div>` : emptyNote('No rationale in this plan.') })}
        ` : card({ title: 'Plan', body: missingNote('The plan for this case') })}
        ${traceCard(d.trace)}
      </div>
      <div class="stack rail-split">
        ${checksCard(ev)}
        <div class="stack">
          ${evidenceCard(plan && plan.evidence_refs)}
          ${scopesCard(scopes, plan)}
          ${briefCard(brief)}
        </div>
      </div>
    </div>`);

  ctx.main.dataset.prev = prev || '';
  ctx.main.dataset.next = next || '';
}

function requestCard(req) {
  if (!req || !Object.keys(req).length) return card({ title: 'Request', body: missingNote('The request') });
  const secLimit = req.secondary_metric ? `${fmt.human(req.secondary_metric)} ${fmt.op(req.secondary_operator)} ${fmt.pct(req.secondary_limit_pct)}` : DASH;
  const fact = (k, v, mono = false) => html`<div><dt>${k}</dt><dd>${mono ? html`<span class="mono">${v}</span>` : v}</dd></div>`;
  return card({ id: 'request', title: 'Client request', body: html`
    <blockquote class="question">${req.question || DASH}</blockquote>
    <dl class="facts">
      ${fact('Objective', fmt.human(req.objective))}
      ${fact('Budget', fmt.money(req.budget_usd))}
      ${fact('Evidence cutoff (as of)', req.as_of || DASH)}
      ${fact('Decision deadline', req.decision_deadline || DASH)}
      ${fact('Secondary limit', secLimit)}
      ${fact('Success event', fmt.human(req.success_event))}
      ${isNum(req.outcome_value_usd) ? fact('Outcome value', fmt.money(req.outcome_value_usd)) : ''}
      ${isNum(req.incentive_cost_usd) ? fact('Incentive cost', fmt.money(req.incentive_cost_usd)) : ''}
    </dl>` });
}

function scopeText(s) {
  if (!s) return '';
  return [s.region || s.country, s.channel && fmt.human(s.channel), s.audience].filter(Boolean).join(' · ');
}

function allocationCard(plan, req, scopeMap) {
  const allocs = Array.isArray(plan.allocations) ? plan.allocations : [];
  const unalloc = plan.unallocated_budget_usd || 0;
  const allocated = allocs.reduce((a, x) => a + (x.allocation_usd || 0), 0);
  const budget = isNum(req.budget_usd) ? toNum(req.budget_usd) : allocated + unalloc;
  const shades = ['var(--series-alloc)', 'var(--series-alloc-2)'];
  const parts = allocs.map((a, i) => ({ value: a.allocation_usd || 0, label: `${a.ad_variant_id} in ${scopeId(a)}`, color: shades[i % 2] }));
  const body = html`
    <div class="budget-split">
      <div><div class="lbl">Budget</div><div class="big">${fmt.money(budget)}</div></div>
      <div><div class="lbl">Allocated</div><div class="big" style="color:var(--accent-strong)">${fmt.money(allocated)}</div></div>
      <div><div class="lbl">Unallocated</div><div class="big">${fmt.money(unalloc)}</div></div>
      <div style="justify-self:end;align-self:center"><ul class="legend legend--row"><li><span class="sw sw--alloc" aria-hidden="true"></span>Allocated <span class="val">${fmt.share(allocated, budget)}</span></li><li><span class="sw sw--unalloc" aria-hidden="true"></span>Unallocated <span class="val">${fmt.share(unalloc, budget)}</span></li></ul></div>
    </div>
    ${splitBar(parts, unalloc, budget, `Budget split: ${fmt.money(allocated)} allocated across ${plural(allocs.length, 'placement')}, ${fmt.money(unalloc)} unallocated of ${fmt.money(budget)}`)}
  `;
  const table = allocs.length ? html`<div class="table-wrap mt" tabindex="0" role="region" aria-label="Allocations table"><table class="data">
    <thead><tr><th scope="col">Ad</th><th scope="col">Scope</th><th scope="col">Placement</th><th scope="col" class="num">Allocation</th><th scope="col" class="num">Share of budget</th><th scope="col" class="num col-opt-md">Scope cap</th></tr></thead>
    <tbody>${allocs.map((a) => { const sc = scopeMap.get(scopeId(a)); return html`<tr>
      <td><span class="chip chip--accent">${a.ad_variant_id}</span></td><td><span class="chip">${scopeId(a)}</span></td>
      <td class="muted">${scopeText(sc) || DASH}</td>
      <td class="num"><b>${fmt.money(a.allocation_usd)}</b></td><td class="num">${fmt.share(a.allocation_usd, budget)}</td>
      <td class="num muted col-opt-md">${sc && isNum(sc.max_spend_usd) ? fmt.money(sc.max_spend_usd) : DASH}</td></tr>`; })}
    ${unalloc > 0 ? html`<tr><td colspan="3" class="muted">Unallocated (held back)</td><td class="num"><b>${fmt.money(unalloc)}</b></td><td class="num">${fmt.share(unalloc, budget)}</td><td class="col-opt-md"></td></tr>` : ''}
    </tbody></table></div>` : html`<div class="mt">${emptyNote('Nothing was funded: the evidence did not support any eligible placement, so the full budget stays unallocated.')}</div>`;
  return card({ id: 'allocations', title: 'Budget allocation', sub: 'Ads × eligible placements funded by the plan', count: allocs.length, body: html`${body}${table}` });
}

function metricsCard(plan, scopeMap) {
  const rows = Array.isArray(plan.decision_metrics) ? plan.decision_metrics : [];
  if (!rows.length) return card({ id: 'metrics', title: 'Decision metrics', body: emptyNote('No decision metrics in this plan.') });
  const allocs = new Map((plan.allocations || []).map((a) => [`${a.ad_variant_id}|${scopeId(a)}`, a.allocation_usd]));
  const p0 = rows.find((r) => r.primary)?.primary || {};
  const s0 = rows.find((r) => r.secondary)?.secondary || {};
  const funded = rows.filter((r) => allocs.has(`${r.ad_variant_id}|${scopeId(r)}`)).length;
  return card({ id: 'metrics', title: 'Decision metrics', sub: `Per ad × scope at the cutoff · ${funded} of ${rows.length} pairs funded`, flush: true, body: html`
    <div class="table-wrap" tabindex="0" role="region" aria-label="Decision metrics table"><table class="data">
      <thead><tr><th scope="col">Ad</th><th scope="col">Scope</th><th scope="col" class="num col-opt-md">Spend</th><th scope="col" class="num">Outcomes</th>
        <th scope="col" class="num wrap-h">${fmt.human(p0.name || 'Primary')}</th><th scope="col" class="num wrap-h">${fmt.human(s0.name || 'Secondary')}</th><th scope="col">Limit</th><th scope="col">Funding</th></tr></thead>
      <tbody>${rows.map((r) => {
        const key = `${r.ad_variant_id}|${scopeId(r)}`;
        const isF = allocs.has(key);
        const sc = scopeMap.get(scopeId(r));
        const sec = r.secondary || {};
        const pst = r.primary && String(r.primary.status || '').toLowerCase();
        return html`<tr class="${isF ? 'is-funded' : ''}">
          <td><span class="chip chip--accent">${r.ad_variant_id}</span></td>
          <td><span class="chip">${scopeId(r)}</span>${sc ? html`<span class="metric-sub">${sc.region || sc.country || ''}</span>` : ''}</td>
          <td class="num col-opt-md">${fmt.money(r.spend_usd)}</td><td class="num">${fmt.int(r.qualifying_outcomes)}</td>
          <td class="num">${r.primary ? fmt.metric(r.primary.value, r.primary.unit) : DASH}${pst && pst !== 'confirmed' ? html`<span class="metric-sub">${pst}</span>` : ''}</td>
          <td class="num">${r.secondary ? fmt.metric(sec.value, sec.unit) : DASH}${isNum(sec.numerator) && isNum(sec.denominator) ? html`<span class="metric-sub">${fmt.int(sec.numerator)} / ${fmt.int(sec.denominator)}</span>` : ''}</td>
          <td>${limitChip(r.secondary)}</td>
          <td>${isF ? html`<span class="funded">Funded ${fmt.money(allocs.get(key))}</span>` : html`<span class="unfunded">Not funded</span>`}</td>
        </tr>`;
      })}</tbody></table></div>` });
}

function comparisonsCard(list) {
  const items = Array.isArray(list) ? list : [];
  const body = items.length ? items.map((c) => {
    const proposed = String(c.status).toLowerCase() === 'proposed';
    const arms = Array.isArray(c.arms) ? c.arms : [];
    const feas = proposed ? [
      ['Estimated cost', isNum(c.estimated_cost_usd) ? fmt.money(c.estimated_cost_usd) : null],
      ['Available for test', isNum(c.available_for_test_usd) ? fmt.money(c.available_for_test_usd) : null],
      ['Fits budget', typeof c.fits_budget === 'boolean' ? yesNo(c.fits_budget) : null],
      ['Sample per arm', isNum(c.sample_per_arm) ? fmt.int(c.sample_per_arm) : null],
      ['Delivery days', isNum(c.delivery_days) ? fmt.int(c.delivery_days) : null],
      ['Review days', isNum(c.review_days) ? fmt.int(c.review_days) : null],
      ['Result date', c.result_date || null],
      ['Fits deadline', typeof c.fits_deadline === 'boolean' ? yesNo(c.fits_deadline) : null],
    ].filter(([, v]) => v != null) : [];
    return html`<article class="cmp">
      <div class="cmp__head">
        ${proposed ? html`<span class="badge badge--info">Proposed test</span>` : html`<span class="badge badge--neutral">Analyzed A/B</span>`}
        ${c.comparison_id ? html`<span class="chip">${c.comparison_id}</span>` : ''}
        <div class="cmp__arms">${arms.map((a, i) => html`${i ? html`<span class="vs">vs</span>` : ''}<span>${a}</span>`)}</div>
      </div>
      <div class="cmp__body">
        <div class="vh">
          <div><h4>Varied</h4>${(c.varied || []).length ? html`<ul class="varied">${c.varied.map((v) => html`<li>${v}</li>`)}</ul>` : html`<span class="muted">${DASH}</span>`}</div>
          <div><h4>Held fixed</h4>${(c.held_fixed || []).length ? html`<ul>${c.held_fixed.map((v) => html`<li>${v}</li>`)}</ul>` : html`<span class="muted">${DASH}</span>`}</div>
        </div>
        ${c.finding ? html`<div><h4 class="sub-h">Finding</h4><p class="finding">${c.finding}</p></div>` : ''}
        ${c.decision_rule ? html`<div><h4 class="sub-h">Decision rule</h4><p class="rule">${c.decision_rule}</p></div>` : ''}
        ${feas.length ? html`<div><h4 class="sub-h">Feasibility</h4><dl class="feas">${feas.map(([k, v]) => html`<div><dt>${k}</dt><dd>${v}</dd></div>`)}</dl></div>` : ''}
      </div>
    </article>`;
  }) : emptyNote('No A/B findings or proposed tests in this plan.');
  return card({ id: 'comparisons', title: 'Comparisons', sub: 'Completed A/B findings and proposed follow-up tests', count: items.length, body });
}

const TS_RE = /\b\d{1,2}:\d{2}(?:\.\d+)?(?:\s*[-–]\s*\d{1,2}:\d{2}(?:\.\d+)?)?(?:\s*s\b)?/g;
function highlightRef(ref) {
  const s = String(ref || '');
  if (!s) return { isTime: false, out: DASH };
  const parts = [];
  let last = 0, m, any = false;
  TS_RE.lastIndex = 0;
  while ((m = TS_RE.exec(s))) {
    any = true;
    parts.push(esc(s.slice(last, m.index)), `<mark class="ts">${esc(m[0])}</mark>`);
    last = m.index + m[0].length;
  }
  parts.push(esc(s.slice(last)));
  return { isTime: any, out: raw(parts.join('')) };
}

function creativesCard(list) {
  const items = Array.isArray(list) ? list : [];
  const body = items.length ? items.map((c) => {
    const { isTime, out } = highlightRef(c.reference);
    return html`<article class="creative">
      <div class="creative__head"><span class="chip chip--accent">${c.ad_variant_id}</span><span class="creative__el">${fmt.human(c.element)}</span>${c.source_id ? html`<span class="chip" title="Source">${c.source_id}</span>` : ''}</div>
      <div class="ref ${isTime ? '' : 'ref--quote'}"><span class="sr-only">${isTime ? 'Timestamp reference:' : 'Quoted reference:'}</span>${raw(isTime ? ICON.clock : ICON.quote)}<span>${out}</span></div>
      <p class="change"><b>Change:</b> ${c.proposed_change || DASH}</p>
      ${c.reason ? html`<p class="reason">${c.reason}</p>` : ''}
    </article>`;
  }) : emptyNote('No creative recommendations in this plan.');
  return card({ id: 'creatives', title: 'Creative recommendations', sub: 'Edits citing exact timestamps, image details or copy lines', count: items.length, body });
}

function evidenceCard(refs) {
  if (refs == null) return card({ title: 'Evidence', body: missingNote('Evidence references') });
  if (!refs.length) return card({ id: 'evidence', title: 'Evidence', body: emptyNote('No evidence cited.') });
  return card({ id: 'evidence', title: 'Evidence cited', count: refs.length, flush: true, body: html`<ul class="refs">${refs.map((r) => html`<li><span class="chip" title="${r.source_id}">${r.source_id}</span><span>${r.detail || ''}</span></li>`)}</ul>` });
}

function scopesCard(scopes, plan) {
  if (!scopes.length) return '';
  const funded = new Set((plan && plan.allocations || []).map(scopeId));
  return disclosure({ title: 'Case scopes', count: scopes.length, sub: 'Eligible placements and spend caps', body: html`<div class="table-wrap" style="margin:0 -18px"><table class="data">
    <thead><tr><th scope="col">Scope</th><th scope="col">Placement</th><th scope="col">Eligible</th><th scope="col" class="num">Cap</th></tr></thead>
    <tbody>${scopes.map((s) => html`<tr class="${funded.has(s.scope_id) ? 'is-funded' : ''}"><td><span class="chip">${s.scope_id}</span></td>
      <td class="muted" style="white-space:normal">${[s.region || s.country, s.audience, s.channel && fmt.human(s.channel), s.os && s.os !== 'any' ? s.os : '', s.language].filter(Boolean).join(' · ')}</td>
      <td>${s.eligible ? html`<span class="limit-chip limit-chip--pass">${raw(ICON.pass)}Yes</span>` : html`<span class="limit-chip limit-chip--fail">${raw(ICON.fail)}No</span>`}</td>
      <td class="num">${fmt.money(s.max_spend_usd)}</td></tr>`)}</tbody></table></div>` });
}

function briefCard(brief) {
  if (!brief) return disclosure({ title: 'Campaign brief', body: missingNote('The campaign brief') });
  return disclosure({ title: 'Campaign brief', sub: [brief.brand, brief.title].filter(Boolean).join(' · '), body: brief.text ? html`<div class="prose">${raw(markdown(brief.text))}</div>` : emptyNote('The brief is empty.') });
}

const GROUP_ORDER = ['evidence', 'reasoning', 'decision'];
function checksCard(ev) {
  if (!ev) return card({ id: 'checks', title: 'Evaluator checks', body: missingNote('The evaluation for this case') });
  const checks = Array.isArray(ev.checks) ? ev.checks : [];
  const groups = new Map();
  for (const c of checks) { const g = String(c.group || 'other').toLowerCase(); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(c); }
  const order = [...GROUP_ORDER.filter((g) => groups.has(g)), ...[...groups.keys()].filter((g) => !GROUP_ORDER.includes(g))];
  const vk = verdictKey(ev.verdict);
  const tally = (arr) => ['pass', 'warn', 'fail', 'skip'].map((k) => [k, arr.filter((c) => verdictKey(c.status) === k).length]).filter(([, n]) => n);
  return card({ id: 'checks', title: 'Evaluator checks', count: checks.length, body: html`
    <div class="checks-verdict checks-verdict--${['pass', 'warn', 'fail'].includes(vk) ? vk : 'pass'}">${verdictBadge(ev.verdict)}<span>${ev.reason || ''}</span></div>
    ${order.length ? order.map((g) => html`<div class="check-group">
      <div class="check-group__head"><h3>${fmt.human(g)}</h3><span class="mini-counts">${tally(groups.get(g)).map(([k, n]) => html`<span>${n} ${k}</span>`)}</span></div>
      <ul class="check-list">${groups.get(g).map((c) => html`<li>${statusIcon(c.status)}<div><span class="nm">${fmt.human(c.name)}</span>${c.msg ? html`<span class="msg">${c.msg}</span>` : ''}</div></li>`)}</ul>
    </div>`) : emptyNote('No individual checks recorded.')}` });
}

const STEP_TYPES = ['tool', 'llm', 'optimizer', 'validator', 'fallback'];
function traceCard(trace) {
  if (!trace) return card({ id: 'trace', title: 'Agent trace', body: missingNote('The trace for this case') });
  const steps = Array.isArray(trace.steps) ? trace.steps : [];
  const llm = steps.filter((s) => s.type === 'llm');
  const tokens = llm.reduce((a, s) => a + (s.input_tokens || 0) + (s.output_tokens || 0), 0);
  const latency = llm.reduce((a, s) => a + (s.latency_ms || 0), 0);
  const typeCounts = STEP_TYPES.map((t) => [t, steps.filter((s) => s.type === t).length]).filter(([, n]) => n);
  const isEmptyIO = (v) => v == null || v === '' || v === '{}' || v === '[]';

  const timeline = steps.length ? html`<ol class="timeline">${steps.map((s, i) => {
    const t = STEP_TYPES.includes(s.type) ? s.type : 'other';
    const meta = [];
    if (s.provider || s.model) meta.push(html`<span><span class="k">model</span> <span class="mono">${[s.provider, s.model].filter(Boolean).join(' / ')}</span></span>`);
    if (isNum(s.input_tokens) || isNum(s.output_tokens)) meta.push(html`<span><span class="k">tokens</span> ${fmt.int(s.input_tokens)} in · ${fmt.int(s.output_tokens)} out</span>`);
    if (isNum(s.latency_ms)) meta.push(html`<span><span class="k">latency</span> ${fmt.ms(s.latency_ms)}</span>`);
    if (s.cache_hit === true) meta.push(html`<span class="tag">cache hit</span>`);
    else if (s.cache_hit === false && t === 'llm') meta.push(html`<span class="tag">live call</span>`);
    return html`<li class="step step--${t}">
      <span class="step__dot" aria-hidden="true">${raw(ICON.step[t])}</span>
      <div class="step__body">
        <div class="step__title"><span class="sr-only">Step ${i + 1}, ${t}:</span><span class="step__name">${s.name || DASH}</span><span class="step__type" aria-hidden="true">${t === 'other' ? s.type || 'step' : t}</span></div>
        ${meta.length ? html`<div class="step__meta">${meta}</div>` : ''}
        ${!isEmptyIO(s.input_summary) ? html`<div class="io"><span class="k">in</span>${s.input_summary}</div>` : ''}
        ${!isEmptyIO(s.output_summary) ? html`<div class="io"><span class="k">out</span>${s.output_summary}</div>` : ''}
        ${chips(s.source_ids, 6)}
      </div>
    </li>`;
  })}</ol>` : emptyNote('The trace has no steps.');

  const applied = trace.overrides_applied;
  const dropped = Array.isArray(trace.overrides_dropped) ? trace.overrides_dropped : [];
  const issues = Array.isArray(trace.validator_issues) ? trace.validator_issues : [];
  const valueOf = (v) => (v != null && typeof v === 'object') ? html`<pre class="json">${JSON.stringify(v, null, 2)}</pre>` : String(v);
  const appliedEntries = applied && typeof applied === 'object' ? Object.entries(applied).filter(([, v]) => !(v == null || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length))) : [];
  const flags = (o) => o && typeof o === 'object' ? html`<div class="chips">${Object.entries(o).map(([k, v]) => {
    const on = Array.isArray(v) ? v.length > 0 : !!v;
    return html`<span class="tag" style="${on ? 'background:var(--accent-soft);color:var(--accent-strong);border-color:#c9dbf4' : ''}">${fmt.human(k)}: ${Array.isArray(v) ? (v.length ? v.join(', ') : 'none') : on ? 'yes' : 'no'}</span>`;
  })}</div>` : html`<span class="muted">${DASH}</span>`;

  const extras = html`<div class="grid grid--2 mt" style="gap:12px 24px">
    <div><h3 class="sub-h">Overrides applied</h3>${appliedEntries.length ? html`<dl class="kv">${appliedEntries.map(([k, v]) => html`<dt>${k}</dt><dd>${valueOf(v)}</dd>`)}</dl>` : html`<p class="muted" style="color:var(--text-3);font-size:12.5px">None applied.</p>`}</div>
    <div><h3 class="sub-h">Overrides dropped</h3>${dropped.length ? html`<ul class="check-list">${dropped.map((x) => html`<li>${statusIcon('skip', 'Dropped')}<div>${typeof x === 'object' ? html`${x.reason ? html`<span class="nm">${x.reason}</span>` : ''}<pre class="json" style="margin-top:4px">${JSON.stringify(x, null, 2)}</pre>` : String(x)}</div></li>`)}</ul>` : html`<p style="color:var(--text-3);font-size:12.5px">None dropped.</p>`}</div>
    <div><h3 class="sub-h">Required outputs</h3>${flags(trace.required_outputs)}</div>
    <div><h3 class="sub-h">Interpret needs</h3>${flags(trace.interpret_needs)}</div>
    <div style="grid-column:1/-1"><h3 class="sub-h">Validator issues</h3>${issues.length ? html`<ul class="check-list">${issues.map((x) => html`<li>${statusIcon('fail', 'Issue')}<div class="msg">${typeof x === 'object' ? JSON.stringify(x) : String(x)}</div></li>`)}</ul>` : html`<p style="color:var(--text-3);font-size:12.5px">${statusIcon('pass', 'No issues')} <span style="vertical-align:3px">No validator issues.</span></p>`}</div>
  </div>`;

  return card({ id: 'trace', title: 'Agent trace', count: steps.length, sub: html`Run <span class="mono">${trace.run_id || DASH}</span> · ${fmt.dateTime(trace.started_at)} → ${fmt.dateTime(trace.finished_at)}`, body: html`
    <div class="trace-stats">
      ${typeCounts.map(([t, n]) => html`<span><b>${n}</b> ${t === 'llm' ? 'LLM' : t} ${n === 1 ? 'step' : 'steps'}</span>`)}
      <span><b>${fmt.int(tokens)}</b> LLM tokens</span>
      <span><b>${fmt.ms(latency)}</b> LLM latency</span>
    </div>
    ${timeline}
    ${extras}` });
}

/* =========================================================================
   View: Samples
   ========================================================================= */

function normAllocs(v) {
  if (typeof v === 'string') { try { v = JSON.parse(v); } catch { return v; } }
  return Array.isArray(v) ? v : v == null ? [] : v;
}
function allocKey(a) { return `${a.ad_variant_id}|${scopeId(a)}|${Number(a.allocation_usd)}`; }
function allocList(list, other) {
  if (typeof list === 'string') return html`<span class="mono">${list}</span>`;
  if (!list.length) return html`<span class="muted">none</span>`;
  const otherKeys = new Set(Array.isArray(other) ? other.map(allocKey) : []);
  return html`<ul class="alloc-list">${list.map((a) => html`<li class="${Array.isArray(other) && !otherKeys.has(allocKey(a)) ? 'diff' : ''}">${a.ad_variant_id} · ${scopeId(a)} <span class="amt">${fmt.money(a.allocation_usd)}</span></li>`)}</ul>`;
}

/** Numbers are percentages per the API (unless the original text says otherwise); strings like "37/37" pass through. */
function sampleValue(m) {
  if (typeof m.value === 'number') return m.text && !/%/.test(m.text) ? m.text : fmt.pct(m.value);
  if (m.value != null && m.value !== '') return String(m.value);
  return m.text || 'n/a';
}

async function viewSamples(ctx) {
  const [data, s] = await Promise.all([api.samples(), api.summary().catch(() => null)]);
  if (!ctx.isCurrent()) return;
  const rows = data ? data.rows : null;
  const scoring = s ? s.sample_scoring : null;

  const render = () => {
    const only = state.samples.onlyMismatch;
    const list = Array.isArray(rows) ? rows.filter((r) => !only || !r.allocation_match).sort((a, b) => caseNum(a.case_id) - caseNum(b.case_id)) : [];
    const matched = Array.isArray(rows) ? rows.filter((r) => r.allocation_match).length : 0;
    return html`
      <div class="page-head"><div class="page-head__title"><span class="eyebrow">Worked samples</span><h1>Samples</h1>
        <div class="page-head__meta"><span>Expected vs produced allocations for the worked samples${Array.isArray(rows) ? html` · <b>${fmt.int(matched)}/${fmt.int(rows.length)}</b> exact` : ''}</span></div></div></div>
      ${missingBanner(data && data.missing)}
      ${card({ id: 'scoring', title: 'Sample scoring', sub: 'Scored against the reference sample output', body: scoring == null ? missingNote('Sample scoring') : !scoring.length ? emptyNote('No sample measures.') : html`<div class="measures">${scoring.map((m) => html`<div class="measure"><div class="measure__name">${m.measure}</div><div class="measure__value">${sampleValue(m)}</div>${m.detail ? html`<div class="measure__detail">${m.detail}</div>` : ''}</div>`)}</div>` })}
      <div class="mt">${card({ id: 'samples', title: 'Allocations: expected vs got', count: Array.isArray(rows) ? list.length : null, flush: true,
        right: Array.isArray(rows) ? html`<div class="seg" role="group" aria-label="Rows to show"><button type="button" data-only="0" aria-pressed="${!only}">All</button><button type="button" data-only="1" aria-pressed="${only}">Mismatches only</button></div>` : '',
        body: rows == null ? html`<div class="card__body">${missingNote('Sample comparison')}</div>` : !list.length ? html`<div class="card__body">${emptyNote(only ? 'Every sample matches exactly.' : 'No sample rows.')}</div>` : html`
          <div class="table-wrap" tabindex="0" role="region" aria-label="Samples table"><table class="data">
            <thead><tr><th scope="col">Case</th><th scope="col">Match</th><th scope="col">Expected allocations</th><th scope="col">Got allocations</th><th scope="col" class="num">Expected unallocated</th><th scope="col" class="num">Got unallocated</th></tr></thead>
            <tbody>${list.map((r) => {
              const exp = normAllocs(r.expected_allocations), got = normAllocs(r.got_allocations);
              const uMatch = Number(r.expected_unallocated) === Number(r.got_unallocated);
              return html`<tr>
                <td><a class="mono" href="#/case/${encodeURIComponent(r.case_id)}">${r.case_id}</a></td>
                <td>${r.allocation_match ? html`<span class="match" style="color:var(--good-ink)">${statusIcon('pass', 'Match')}Exact</span>` : html`<span class="match" style="color:var(--bad-ink)">${statusIcon('fail', 'Mismatch')}Differs</span>`}</td>
                <td>${allocList(exp, null)}</td><td>${allocList(got, exp)}</td>
                <td class="num">${fmt.money(Number(r.expected_unallocated))}</td>
                <td class="num"><span class="${uMatch ? '' : 'diff'}">${fmt.money(Number(r.got_unallocated))}</span></td>
              </tr>`;
            })}</tbody></table></div>
          <div class="card__foot">Highlighted values differ from the expected sample output.</div>` })}</div>`;
  };
  ctx.main.innerHTML = String(render());
  ctx.main.addEventListener('click', (e) => {
    const b = e.target.closest('[data-only]');
    if (!b || state.route.name !== 'samples') return;
    state.samples.onlyMismatch = b.dataset.only === '1';
    ctx.main.innerHTML = String(render());
    $(`[data-only="${b.dataset.only}"]`, ctx.main)?.focus();
  });
}

/* =========================================================================
   View: Evaluation (check pass rates + usage/cost)
   ========================================================================= */

async function viewEvaluation(ctx) {
  const s = await api.summary();
  if (!ctx.isCurrent()) return;
  const rates = s.check_rates;
  const u = s.usage;
  const c = s.counts;

  let ratesBody;
  if (rates == null) ratesBody = html`<div class="card__body">${missingNote('Check pass rates')}</div>`;
  else if (!rates.length) ratesBody = html`<div class="card__body">${emptyNote('No checks recorded.')}</div>`;
  else {
    const groups = new Map();
    for (const r of rates) { const g = String(r.group || 'other').toLowerCase(); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(r); }
    const order = [...GROUP_ORDER.filter((g) => groups.has(g)), ...[...groups.keys()].filter((g) => !GROUP_ORDER.includes(g))];
    const bar = (r) => {
      const applied = (r.pass || 0) + (r.warn || 0) + (r.fail || 0);
      if (!applied) return html`<span class="muted">not applicable</span>`;
      const w = (n) => (100 * n) / applied;
      return html`<div class="inline-bar"><div class="inline-bar__track" role="img" aria-label="${r.pass} pass, ${r.warn} warn, ${r.fail} fail of ${applied} applied">
        <i style="width:${w(r.pass || 0)}%;background:var(--good)"></i><i style="width:${w(r.warn || 0)}%;background:var(--warn)"></i><i style="width:${w(r.fail || 0)}%;background:var(--bad)"></i></div>
        <span class="inline-bar__val">${fmt.share(r.pass || 0, applied)}</span></div>`;
    };
    ratesBody = html`<div class="table-wrap" tabindex="0" role="region" aria-label="Check pass rates"><table class="data">
      <thead><tr><th scope="col">Check</th><th scope="col" class="num">Pass</th><th scope="col" class="num">Warn</th><th scope="col" class="num">Fail</th><th scope="col" class="num">Skip</th><th scope="col" style="min-width:200px">Pass rate (where applied)</th></tr></thead>
      ${order.map((g) => html`<tbody><tr class="group-row"><th scope="rowgroup" colspan="6" style="position:static;background:var(--surface-2);text-transform:uppercase;letter-spacing:.05em">${fmt.human(g)}</th></tr>
        ${groups.get(g).map((r) => html`<tr><th scope="row" style="position:static;background:none;font-weight:500;color:var(--text);font-size:13px;white-space:normal">${fmt.human(r.name)}</th>
          <td class="num">${fmt.int(r.pass)}</td><td class="num ${r.warn ? '' : 'muted'}">${r.warn ? html`<b style="color:var(--warn-ink)">${fmt.int(r.warn)}</b>` : fmt.int(r.warn)}</td>
          <td class="num ${r.fail ? '' : 'muted'}">${r.fail ? html`<b style="color:var(--bad-ink)">${fmt.int(r.fail)}</b>` : fmt.int(r.fail)}</td>
          <td class="num muted">${fmt.int(r.skip)}</td><td>${bar(r)}</td></tr>`)}</tbody>`)}
    </table></div>
    <div class="card__foot"><ul class="legend legend--row"><li><span class="sw" style="background:var(--good)" aria-hidden="true"></span>Pass</li><li><span class="sw" style="background:var(--warn)" aria-hidden="true"></span>Warn</li><li><span class="sw" style="background:var(--bad)" aria-hidden="true"></span>Fail</li><li>Skip = check not applicable to the case</li></ul></div>`;
  }

  let usageBody = '';
  if (u) {
    const tasks = Array.isArray(u.by_task) ? u.by_task : [];
    const tmax = Math.max(...tasks.map((t) => (t.input_tokens || 0) + (t.output_tokens || 0)), 1);
    const mini = (k, v, note = '') => html`<div class="measure"><div class="measure__name">${k}</div><div class="measure__value">${v}</div>${note ? html`<div class="measure__detail">${note}</div>` : ''}</div>`;
    usageBody = html`
      <div class="measures">
        ${mini('Requests', fmt.int(u.requests))}
        ${mini('Model calls', fmt.int(u.calls), `${fmt.int(u.live_calls)} live · ${fmt.int(u.cache_hits)} cache hits · ${fmt.int(u.failed_calls)} failed`)}
        ${mini('Input tokens', fmt.int(u.input_tokens))}
        ${mini('Output tokens', fmt.int(u.output_tokens))}
        ${mini('Tokens per request', fmt.int(u.avg_tokens_per_request), `${fmt.int(u.total_tokens)} total`)}
        ${mini('Actual cost', fmt.money(u.actual_cost_usd), 'Free-tier keys')}
        ${mini('List-price cost', fmt.money(u.list_cost_usd), `${fmt.money(u.list_cost_per_request_usd, 4)} per request`)}
      </div>`;
    var tasksTable = tasks.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="Usage by task"><table class="data">
      <thead><tr><th scope="col">Task</th><th scope="col" class="num">Calls</th><th scope="col" class="num">Input tokens</th><th scope="col" class="num">Output tokens</th><th scope="col" style="min-width:180px">Tokens</th></tr></thead>
      <tbody>${tasks.map((t) => html`<tr><td class="mono">${t.task}</td><td class="num">${fmt.int(t.calls)}</td><td class="num">${fmt.int(t.input_tokens)}</td><td class="num">${fmt.int(t.output_tokens)}</td>
        <td><div class="inline-bar"><div class="inline-bar__track" aria-hidden="true"><i style="width:${(100 * (t.input_tokens || 0)) / tmax}%;background:var(--series-alloc)"></i><i style="width:${(100 * (t.output_tokens || 0)) / tmax}%;background:var(--step-llm)"></i></div><span class="inline-bar__val">${fmt.share((t.input_tokens || 0) + (t.output_tokens || 0), u.total_tokens)}</span></div></td></tr>`)}</tbody></table></div>
      <div class="card__foot"><ul class="legend legend--row"><li><span class="sw" style="background:var(--series-alloc)" aria-hidden="true"></span>Input tokens</li><li><span class="sw" style="background:var(--step-llm)" aria-hidden="true"></span>Output tokens</li></ul></div>` : html`<div class="card__body">${emptyNote('No per-task breakdown.')}</div>`;
  }

  ctx.main.innerHTML = String(html`
    <div class="page-head"><div class="page-head__title"><span class="eyebrow">Evaluator and usage</span><h1>Evaluation</h1>
      <div class="page-head__meta">${c ? html`<span><b>${fmt.int(c.PASS)}</b> PASS · <b>${fmt.int(c.WARN)}</b> WARN · <b>${fmt.int(c.FAIL)}</b> FAIL over ${fmt.int(c.cases)} cases</span>` : ''}
        <a href="#/cases?verdict=WARN">View WARN cases</a><a href="#/cases?verdict=FAIL">View FAIL cases</a></div></div></div>
    ${missingBanner(s.missing)}
    ${s.usage_note ? html`<div class="note" style="margin-bottom:16px">${raw(ICON.info)}<span>${s.usage_note}</span></div>` : ''}
    ${card({ id: 'rates', title: 'Check pass rates', sub: 'Every check the evaluator runs, grouped by evidence, reasoning and decision', flush: true, body: ratesBody })}
    <div class="mt">${card({ id: 'usage', title: 'Usage and cost', sub: u && u.run_id ? html`Usage ledger for run <span class="mono">${u.run_id}</span>` : '', body: u ? usageBody : missingNote('The usage report') })}</div>
    ${u ? html`<div class="stack mt">
      ${card({ id: 'per-model', title: 'Per model', flush: true, body: modelTable(u.per_model, u) })}
      ${card({ id: 'by-task', title: 'By task', flush: true, body: tasksTable })}
    </div>` : ''}`);
}

/* =========================================================================
   Boot
   ========================================================================= */

document.addEventListener('keydown', (e) => {
  if (state.route.name !== 'case' || e.ctrlKey || e.metaKey || e.altKey) return;
  const tag = (e.target && e.target.tagName) || '';
  if (/INPUT|SELECT|TEXTAREA/.test(tag) || e.target.isContentEditable) return;
  const main = $('#main');
  if (e.key === '[' && main.dataset.prev) location.hash = `#/case/${encodeURIComponent(main.dataset.prev)}`;
  if (e.key === ']' && main.dataset.next) location.hash = `#/case/${encodeURIComponent(main.dataset.next)}`;
});

window.addEventListener('hashchange', () => {
  // Clear per-view data hooks; views attach listeners to #main, so replace it to drop them.
  const old = $('#main');
  const fresh = old.cloneNode(false);
  old.replaceWith(fresh);
  router();
});

if (!location.hash) history.replaceState(null, '', `${location.pathname}${location.search}#/overview`);
router();
loadChrome();
