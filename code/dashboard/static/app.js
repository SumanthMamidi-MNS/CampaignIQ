// CampaignIQ dashboard v2: read-only views over the scored run (spec: docs/dashboard_design.md).
// Plain ES module, no framework, no network access beyond the local /api/*.
// Sections: utils · icons · tooltip · theme · mock · api · state · router · components · views · boot.
// All data text reaches the DOM escaped (html`` tagged template) or via textContent.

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
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const fmt = {
  money(v, d = 2) {
    if (!isNum(v)) return DASH;
    const f = d === 0 ? NF0 : d === 4 ? NF4 : NF2;
    return (v < 0 ? '-$' : '$') + f.format(Math.abs(v));
  },
  /** Whole dollars when the amount is whole, cents otherwise ($63,658 / $8.46). */
  usd(v) {
    if (!isNum(v)) return DASH;
    return fmt.money(v, Number.isInteger(Math.round(v * 100) / 100) ? 0 : 2);
  },
  moneyAxis(v) {
    if (v >= 1e6) return '$' + NF1.format(v / 1e6) + 'M';
    if (v >= 1e4) return '$' + NF0.format(v / 1e3) + 'K';
    if (v >= 1e3) return '$' + NF1.format(v / 1e3).replace(/\.0$/, '') + 'K';
    return '$' + NF0.format(v);
  },
  compact(v) {
    if (!isNum(v)) return DASH;
    if (Math.abs(v) >= 1e6) return NF1.format(v / 1e6) + 'M';
    if (Math.abs(v) >= 1e4) return NF0.format(v / 1e3) + 'K';
    return NF0.format(v);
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
  day(s) {
    const m = String(s || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
    return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : DASH;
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
for (const k of ['money', 'usd', 'compact', 'pct', 'int', 'num', 'ms', 'metric']) { const f = fmt[k]; fmt[k] = (v, ...a) => f(toNum(v), ...a); }
{ const f = fmt.share; fmt.share = (n, d) => f(toNum(n), toNum(d)); }

/** Models may arrive as a list or as a {role: model} map; prompts as {name: {version, sha256}} or {name: "v"}. */
const listModels = (m) => [...new Set((Array.isArray(m) ? m : m && typeof m === 'object' ? Object.values(m).flat() : m ? [m] : []).flatMap((x) => String(x || '').split(',')).map((x) => x.trim()).filter(Boolean))];
const listPrompts = (p) => (p && typeof p === 'object' ? Object.entries(p).map(([k, v]) => `${k} ${v && typeof v === 'object' ? (v.version != null ? 'v' + String(v.version).replace(/^v/, '') : '') : v}`.trim()) : []);
const sourceOk = (v) => v === true || v === 'ok' || (v && typeof v === 'object' && (v.ok || v.exists));

const caseNum = (id) => { const m = String(id).match(/(\d+)/); return m ? Number(m[1]) : 0; };
const scopeId = (x) => (x && x.scope && x.scope.scope_id) || (x && x.scope_id) || '';
const verdictKey = (v) => String(v || '').toLowerCase();
const plural = (n, one, many = one + 's') => `${fmt.int(n)} ${n === 1 ? one : many}`;
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const sum = (arr, fn) => arr.reduce((a, x) => a + (Number(fn(x)) || 0), 0);

/** Tooltip payload for data-tt: a title plus [value, label] rows (values lead). Rendered with textContent. */
const tt = (title, rows = []) => JSON.stringify({ t: title, r: rows });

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

/** Findings: split into sentences (readable measure) and emphasise key numbers. Escapes first. */
const KEY_NUM_RE = /(\$\d[\d,]*(?:\.\d+)?|\d+(?:\.\d+)?%|\b\d[\d,]*\/\d[\d,]*\b|[<>]=?\s?\d+(?:\.\d+)?%?)/g;
function findingHtml(text) {
  const s = String(text || '').trim();
  if (!s) return '';
  const sentences = s.split(/(?<=[.!?])\s+(?=[A-Za-z(“"])/);
  // Group into short paragraphs of up to two sentences.
  const paras = [];
  for (let i = 0; i < sentences.length; i += 2) paras.push(sentences.slice(i, i + 2).join(' '));
  return paras.map((p) => `<p>${esc(p).replace(KEY_NUM_RE, '<strong>$1</strong>')}</p>`).join('');
}

/* =========================================================================
   Icons (inline SVG, decorative unless labelled by surrounding text)
   ========================================================================= */

const svg = (body, vb = '0 0 16 16') => `<svg viewBox="${vb}" aria-hidden="true" focusable="false">${body}</svg>`;
const ICON = {
  pass: svg('<circle cx="8" cy="8" r="7" fill="currentColor"/><path d="M4.8 8.3l2.1 2.1 4.3-4.6" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'),
  warn: svg('<path d="M8 1.2 15.2 14H.8z" fill="currentColor" stroke="currentColor" stroke-linejoin="round"/><path d="M8 5.8v3.8" stroke="#191919" stroke-width="1.7" stroke-linecap="round"/><circle cx="8" cy="11.7" r="1" fill="#191919"/>'),
  fail: svg('<circle cx="8" cy="8" r="7" fill="currentColor"/><path d="M5.5 5.5l5 5m0-5-5 5" stroke="#fff" stroke-width="1.8" stroke-linecap="round"/>'),
  skip: svg('<circle cx="8" cy="8" r="6.2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M5.3 8h5.4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'),
  pending: svg('<circle cx="8" cy="8" r="7" fill="currentColor"/><path d="M8 4.5V8l2.3 1.6" fill="none" stroke="#191919" stroke-width="1.6" stroke-linecap="round"/>'),
  search: svg('<circle cx="7" cy="7" r="4.6" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M10.5 10.5 14 14" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'),
  left: svg('<path d="M10 3.5 5.5 8l4.5 4.5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'),
  right: svg('<path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'),
  chev: svg('<path d="M3.5 6 8 10.5 12.5 6" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'),
  sort: svg('<path d="M5 1 9 6H1z" fill="currentColor"/>', '0 0 10 7'),
  info: svg('<circle cx="8" cy="8" r="6.4" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 7.2v4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><circle cx="8" cy="4.9" r=".95" fill="currentColor"/>'),
  clock: svg('<circle cx="8" cy="8" r="6.3" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 4.6V8l2.4 1.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>'),
  quote: svg('<path d="M3 9.5c0-2.8 1.4-4.6 3.6-5.3l.4 1C5.6 5.9 5 7 5 8h2v4H3zm6 0c0-2.8 1.4-4.6 3.6-5.3l.4 1C11.6 5.9 11 7 11 8h2v4H9z" fill="currentColor"/>'),
  table: svg('<rect x="1.8" y="2.8" width="12.4" height="10.4" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M1.8 6.3h12.4M1.8 9.7h12.4M6 6.3v6.9" stroke="currentColor" stroke-width="1.4"/>'),
  out: {
    proposed: svg('<path d="M6 1.8h4M6.6 1.8v4.3L2.9 12.6a1.1 1.1 0 0 0 1 1.6h8.2a1.1 1.1 0 0 0 1-1.6L9.4 6.1V1.8" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
    analyzed: svg('<path d="M2.5 13.5h11M4.5 11V7M8 11V3.5M11.5 11V8.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'),
    creative: svg('<path d="M10.8 2.4l2.8 2.8-7.9 7.9-3.4.6.6-3.4z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
    overrides: svg('<path d="M2 4.5h7M12.5 4.5H14M2 11.5h2M7.5 11.5H14" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><circle cx="10.8" cy="4.5" r="1.7" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="5.8" cy="11.5" r="1.7" fill="none" stroke="currentColor" stroke-width="1.5"/>'),
  },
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
   Tooltip: one floating element; hover and keyboard focus show the same
   content; Escape or scroll hides it. Content is set with textContent.
   ========================================================================= */

const tip = { el: null, anchor: null };
function tipEl() {
  if (!tip.el) {
    const d = document.createElement('div');
    d.className = 'tt';
    d.id = 'tt';
    d.setAttribute('role', 'tooltip');
    d.hidden = true;
    document.body.appendChild(d);
    tip.el = d;
  }
  return tip.el;
}
function fillTip(spec) {
  const el = tipEl();
  el.textContent = '';
  let data;
  try { data = JSON.parse(spec); } catch { data = null; }
  if (!data || typeof data !== 'object') {
    const p = document.createElement('div');
    p.className = 'tt__text';
    p.textContent = spec;
    el.append(p);
    return;
  }
  if (data.t) { const h = document.createElement('div'); h.className = 'tt__head'; h.textContent = data.t; el.append(h); }
  for (const r of data.r || []) {
    const row = document.createElement('div');
    row.className = 'tt__row';
    if (Array.isArray(r)) {
      const v = document.createElement('span'); v.className = 'tt__v'; v.textContent = String(r[0]); row.append(v);
      if (r[1] != null) { const l = document.createElement('span'); l.className = 'tt__l'; l.textContent = String(r[1]); row.append(l); }
    } else { row.classList.add('tt__text'); row.textContent = String(r); }
    el.append(row);
  }
}
function placeTip(x, y, rect) {
  const el = tipEl();
  const w = el.offsetWidth, h = el.offsetHeight, vw = innerWidth, vh = innerHeight, m = 8;
  let left, top;
  if (rect) {
    left = rect.left + rect.width / 2 - w / 2;
    top = rect.top - h - m;
    if (top < 64) top = rect.bottom + m;
  } else {
    left = x + 12;
    top = y - h - 12;
    if (top < 64) top = y + 16;
    if (left + w > vw - m) left = x - w - 12;
  }
  left = Math.max(m, Math.min(left, vw - w - m));
  top = Math.max(m, Math.min(top, vh - h - m));
  el.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
}
function showTip(anchor, ev) {
  const spec = anchor.getAttribute('data-tt');
  if (!spec) return;
  tip.anchor = anchor;
  fillTip(spec);
  const el = tipEl();
  el.hidden = false;
  if (ev && ev.clientX != null && ev.type !== 'focusin') placeTip(ev.clientX, ev.clientY);
  else placeTip(0, 0, anchor.getBoundingClientRect());
}
function hideTip() { if (tip.el) tip.el.hidden = true; tip.anchor = null; }
function initTooltips() {
  document.addEventListener('pointerover', (e) => {
    if (e.pointerType === 'touch') return;
    const a = e.target.closest && e.target.closest('[data-tt]');
    if (a && a !== tip.anchor) showTip(a, e);
  });
  document.addEventListener('pointermove', (e) => {
    if (!tip.anchor || e.pointerType === 'touch') return;
    const a = e.target.closest && e.target.closest('[data-tt]');
    if (a === tip.anchor) placeTip(e.clientX, e.clientY);
  });
  document.addEventListener('pointerout', (e) => {
    if (!tip.anchor) return;
    const to = e.relatedTarget;
    if (!to || !tip.anchor.contains(to)) {
      const next = to && to.closest && to.closest('[data-tt]');
      if (next) showTip(next, e); else hideTip();
    }
  });
  document.addEventListener('focusin', (e) => {
    const a = e.target.closest && e.target.closest('[data-tt]');
    if (a && a === e.target) showTip(a, e); else hideTip();
  });
  document.addEventListener('focusout', () => hideTip());
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') hideTip(); });
  window.addEventListener('scroll', hideTip, { passive: true, capture: true });
}

/* =========================================================================
   Theme: explicit choice in localStorage beats prefers-color-scheme both ways.
   ========================================================================= */

const THEME_KEY = 'ciq-theme';
const media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
function effectiveTheme() {
  const t = document.documentElement.getAttribute('data-theme');
  if (t === 'light' || t === 'dark') return t;
  return media && media.matches ? 'dark' : 'light';
}
function syncThemeButton() {
  const b = $('#theme-toggle');
  if (!b) return;
  const next = effectiveTheme() === 'dark' ? 'light' : 'dark';
  b.setAttribute('aria-label', `Switch to ${next} theme`);
  b.setAttribute('data-tt', `Switch to ${next} theme`);
}
function initTheme() {
  const b = $('#theme-toggle');
  if (b) b.addEventListener('click', () => {
    const next = effectiveTheme() === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem(THEME_KEY, next); } catch { /* storage blocked */ }
    syncThemeButton();
    if (tip.anchor === b) showTip(b);
    announce(`${next === 'dark' ? 'Dark' : 'Light'} theme`);
  });
  if (media && media.addEventListener) media.addEventListener('change', syncThemeButton);
  syncThemeButton();
}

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
const PAGE_SIZES = [25, 50, 100, 250];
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
  tables: new Set(), // chart keys currently shown as tables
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
  hideTip();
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
    if (!(err && err.status === 404 && err.fromApi)) console.error(err);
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
    <h1>${notFound ? 'Case not found' : 'Something went wrong'}</h1>
    <p>${err && err.message ? err.message : 'The data could not be loaded.'}</p>
    <p style="margin-top:16px">${notFound ? html`<a class="btn" href="#/cases">Back to cases</a>` : html`<button type="button" class="btn" data-retry>Retry</button>`}</p>
  </div></div>`;
}
/** Banner for sources the server reported missing ({source: reason}). */
function missingBanner(missing) {
  const e = missing && typeof missing === 'object' ? Object.entries(missing) : [];
  if (!e.length) return '';
  return html`<div class="note banner" role="note">${raw(ICON.info)}<div><b>Some data sources are missing,</b> so parts of this view are empty.<ul>${e.map(([k, v]) => html`<li><span class="mono">${k}</span>: ${typeof v === 'string' ? v : 'missing'}</li>`)}</ul></div></div>`;
}
/** Inline note for a section whose source data is missing (null). */
function missingNote(what = 'This section') {
  return html`<div class="note">${raw(ICON.info)}<span><b>${what}</b> not available: its source file was not found for this run.</span></div>`;
}
function emptyNote(text) {
  return html`<div class="note">${raw(ICON.info)}<span>${text}</span></div>`;
}

function card({ id = '', title, sub = '', tools = '', body, flush = false, foot = '', cls = '', count = null }) {
  const hid = id ? `${id}-h` : '';
  return html`<section class="card ${cls}" ${raw(id ? `id="${esc(id)}" aria-labelledby="${esc(hid)}"` : '')}>
    <div class="card__head"><div><h2 ${raw(hid ? `id="${esc(hid)}"` : '')}>${title}${count != null ? html`<span class="count-pill">${fmt.int(count)}</span>` : ''}</h2>${sub ? html`<div class="card__sub">${sub}</div>` : ''}</div>${tools ? html`<div class="card__tools">${tools}</div>` : ''}</div>
    <div class="${flush ? 'card__body card__body--flush' : 'card__body'}">${body}</div>
    ${foot ? html`<div class="card__foot">${foot}</div>` : ''}
  </section>`;
}

function disclosure({ title, body, open = false, count = null, sub = '', cls = '', id = '' }) {
  return html`<details class="card disclosure ${cls}" ${open ? raw('open') : ''} ${raw(id ? `id="${esc(id)}"` : '')}>
    <summary><div><h2>${title}${count != null ? html`<span class="count-pill">${fmt.int(count)}</span>` : ''}</h2>${sub ? html`<div class="card__sub">${sub}</div>` : ''}</div>${raw(ICON.chev.replace('<svg', '<svg class="chev"'))}</summary>
    <div class="card__body">${body}</div>
  </details>`;
}

/** Chart + its table twin; the Table toggle (tableToggle) swaps which one shows. */
function chartFrame(key, chart, table) {
  const on = state.tables.has(key);
  return html`<div class="cf" data-cf="${key}"><div class="cf__chart" ${on ? raw('hidden') : ''}>${chart}</div><div class="cf__table" ${on ? '' : raw('hidden')}>${table}</div></div>`;
}
function tableToggle(key, what) {
  return html`<button type="button" class="btn btn--sm btn--toggle" data-table-toggle="${key}" aria-pressed="${state.tables.has(key)}" aria-label="Show ${what} as a table">${raw(ICON.table)}Table</button>`;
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
  if (st === 'pending' || sec.meets_limit == null) return html`<span class="limit-chip limit-chip--pending">${raw(ICON.pending)}Pending</span>`;
  return sec.meets_limit
    ? html`<span class="limit-chip limit-chip--pass">${raw(ICON.pass)}Meets ${lim}</span>`
    : html`<span class="limit-chip limit-chip--fail">${raw(ICON.fail)}Fails ${lim}</span>`;
}
function chips(ids, max = 8) {
  const list = (ids || []).filter((x) => x != null && x !== '');
  if (!list.length) return '';
  const shown = list.slice(0, max), rest = list.slice(max);
  return html`<div class="chips">${shown.map((s) => html`<span class="chip">${s}</span>`)}${rest.length ? html`<details class="more"><summary aria-label="Show ${rest.length} more source ids">+${rest.length} more</summary><div class="chips">${rest.map((s) => html`<span class="chip">${s}</span>`)}</div></details>` : ''}</div>`;
}
function sortHeader(label, key, sort, { num = false, cls = '' } = {}) {
  const active = sort.key === key;
  const aria = active ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none';
  return html`<th scope="col" class="${num ? 'num ' : ''}${cls}" aria-sort="${aria}"><button type="button" class="sort-btn" data-sort="${key}">${label}${raw(ICON.sort)}</button></th>`;
}

/** Stat tile: label · value (proportional figures) · sub · optional meter. */
function tile({ label, value, sub = '', meter = '', cls = '' }) {
  return html`<div class="card tile ${cls}"><span class="tile__label">${label}</span><span class="tile__value">${value}</span>${sub ? html`<span class="tile__sub">${sub}</span>` : ''}${meter ? html`<div class="tile__meter">${meter}</div>` : ''}</div>`;
}

/** Meter: accent fill on a lighter same-ramp remainder. Flex weights keep the 2px surface gap exact. */
function meterBar(fill, rest, { label = '', tip = '', focusable = false } = {}) {
  const f = Math.max(0, Number(fill) || 0), r = Math.max(0, Number(rest) || 0);
  if (!(f + r > 0)) return html`<div class="meter segbar--empty" aria-hidden="true"></div>`;
  return html`<div class="meter" role="img" aria-label="${label}" ${tip ? raw(`data-tt="${esc(tip)}"`) : ''} ${focusable ? raw('tabindex="0"') : ''}>${f > 0 ? html`<i class="fill" style="flex:${f} 1 0"></i>` : ''}${r > 0 ? html`<i class="rest" style="flex:${r} 1 0"></i>` : ''}</div>`;
}

/** Thin segmented bar (8px): parts = [{value, cls, tip}]; a zero part draws nothing. */
function segBar(parts, label, { focusable = false } = {}) {
  const live = parts.filter((p) => (Number(p.value) || 0) > 0);
  if (!live.length) return html`<div class="segbar segbar--empty" role="img" aria-label="${label}"></div>`;
  return html`<div class="segbar" role="img" aria-label="${label}" ${focusable ? raw(`tabindex="0" data-tt="${esc(tt(label))}"`) : ''}>${live.map((p) => html`<i class="${p.cls}" style="flex:${p.value} 1 0" ${p.tip ? raw(`data-tt="${esc(p.tip)}"`) : ''}></i>`)}</div>`;
}

/* =========================================================================
   Header chrome: run chip + health
   ========================================================================= */

async function loadChrome() {
  const chip = $('#run-chip');
  try {
    const s = await api.summary();
    const run = s && s.run;
    const rows = [];
    if (run) {
      rows.push([fmt.dateTime(run.started_at), 'started']);
      rows.push([fmt.dateTime(run.finished_at), 'finished']);
      if (run.git_commit) rows.push([String(run.git_commit).slice(0, 7), run.git_commit_in_history === false ? 'commit (pre-rewrite)' : 'commit']);
      const models = (run.models_used && run.models_used.length) ? run.models_used : listModels(run.models);
      if (models.length) rows.push([String(models.length), `models: ${models.join(', ')}`]);
      const prompts = listPrompts(run.prompts);
      if (prompts.length) rows.push([prompts.join(', '), 'prompts']);
    }
    chip.innerHTML = String(html`${MOCK ? html`<span class="mock-flag" data-tt="Rendering inline mock data (?mock=1)">Mock data</span>` : ''}
      ${run ? html`<span class="run-chip__btn" tabindex="0" role="note" aria-label="Run ${run.run_id || ''}, finished ${fmt.day(run.finished_at || run.started_at)}. ${rows.map((r) => `${r[1]} ${r[0]}`).join('; ')}" data-tt="${tt(run.run_id || 'Run', rows)}"><span class="mono">${run.run_id || DASH}</span><span class="run-chip__date">· ${fmt.day(run.finished_at || run.started_at)}</span></span>` : ''}`);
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
  played_window: ['Played video window', 'Timestamps are cited only inside the part of the video viewers saw.'],
  refill_excluded: ['Non-randomized refill excluded', 'A/B arms padded by a refill are compared on randomized blocks only.'],
  conditional_met: ['Conditional test: met', 'The test condition held at the cutoff, so a test was proposed.'],
  conditional_not_met: ['Conditional test: not met', 'The condition did not hold at the cutoff, so no test was proposed.'],
  record_pricing: ['Test priced from records', 'Per-arm prices and fees were read from signed limit records.'],
  future_limits_skipped: ['Future-dated limits skipped', 'Limits effective after the cutoff were visible but not applied.'],
};
const OUTPUT_INFO = [
  ['with_proposed_test', 'proposed', 'Proposed tests', 'Follow-up test with arms and a decision rule'],
  ['with_analyzed_test', 'analyzed', 'Analyzed A/B tests', 'Completed test findings'],
  ['with_creative', 'creative', 'Creative edits', 'Edits citing timestamps or copy'],
  ['with_overrides', 'overrides', 'Validated overrides', 'Question-driven, cited constraints'],
];
const CAMPAIGN_SORTS = [['budget', 'Budget'], ['held', 'Held back'], ['name', 'Name']];

async function viewOverview(ctx) {
  const s = await api.summary();
  if (!ctx.isCurrent()) return;
  const counts = s.counts;
  const nCamp = Array.isArray(s.campaigns) ? s.campaigns.length : null;
  const cs = ctx.params.get('csort');
  if (cs) state.overview.campaignSort = cs === 'unallocated' ? 'held' : CAMPAIGN_SORTS.some(([k]) => k === cs) ? cs : 'budget';

  const head = html`<div class="page-head"><div class="page-head__title"><h1>Run overview</h1>
    <p class="page-head__sub">${counts ? `${plural(counts.cases, 'client request')}` : 'Client requests'}${nCamp != null ? ` across ${plural(nCamp, 'campaign')}` : ''} · <a href="#/cases">Browse all cases</a></p></div></div>`;

  const sortTools = Array.isArray(s.campaigns) && s.campaigns.length ? html`<div class="seg" role="group" aria-label="Sort campaigns by">${CAMPAIGN_SORTS.map(([k, l]) => html`<button type="button" data-csort="${k}" aria-pressed="${state.overview.campaignSort === k}">${l}</button>`)}</div>${tableToggle('campaigns', 'budget by campaign')}` : '';

  ctx.main.innerHTML = String(html`${head}
    ${missingBanner(s.missing)}
    <div class="grid">
      ${heroCard(counts)}
      <div class="s-7 tiles-col tiles">${statTiles(s)}</div>
    </div>
    <div class="grid">
      ${card({ id: 'campaigns', cls: 's-12', title: 'Budget by campaign', sub: 'Allocated on a track of the campaign budget; the lighter part is held back. Select a row to see its cases.', flush: true, tools: sortTools, body: html`<div id="camp-chart">${campaignChart(s.campaigns)}</div>` })}
    </div>
    <div class="grid">
      ${card({ id: 'traps', cls: 's-7 traps-col', title: 'Evidence traps handled', sub: 'Cases where a dataset pattern was detected and explained', tools: s.traps ? tableToggle('traps', 'evidence traps') : '', body: trapsList(s.traps, counts) })}
      ${card({ id: 'outputs', cls: 's-5 outputs-col', title: 'Plan outputs', sub: counts ? `Plans that include each output, of ${fmt.int(counts.cases)}` : '', body: outputsList(s.outputs, s.objectives, counts) })}
    </div>
    <div class="grid">
      ${card({ id: 'models', cls: 's-12', title: 'Model usage', sub: s.usage ? `${fmt.int(s.usage.calls)} calls · ${fmt.compact(s.usage.total_tokens)} tokens · ${fmt.int(s.usage.cache_hits)} cache hits` : '', flush: true,
        tools: s.usage ? html`${tableToggle('models', 'model usage')}<a class="btn btn--sm btn--ghost" href="#/evaluation">Usage details ${raw(ICON.right)}</a>` : '',
        body: s.usage ? modelUsage(s.usage) : html`<div class="card__body">${missingNote('Usage data')}</div>` })}
    </div>
    <div class="grid">${runDetails(s.run, s.usage)}</div>`);

  $$('[data-csort]', ctx.main).forEach((b) => b.addEventListener('click', () => {
    state.overview.campaignSort = b.dataset.csort;
    $$('[data-csort]', ctx.main).forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    $('#camp-chart', ctx.main).innerHTML = String(campaignChart(s.campaigns));
    const qp = new URLSearchParams();
    if (state.overview.campaignSort !== 'budget') qp.set('csort', state.overview.campaignSort);
    replaceHashQuery('/overview', qp);
  }));
}

function heroCard(c) {
  const hasVerdicts = c && ['PASS', 'WARN', 'FAIL'].some((k) => isNum(c[k]));
  if (!hasVerdicts) return html`<section class="card hero s-5 hero-col" aria-labelledby="hero-h"><span class="hero__label" id="hero-h">Evaluator verdicts</span>${missingNote('Verdict data')}</section>`;
  const P = c.PASS || 0, W = c.WARN || 0, F = c.FAIL || 0, total = P + W + F;
  const parts = [
    { k: 'PASS', key: 'pass', n: P, cls: 'seg-pass', word: 'pass' },
    { k: 'WARN', key: 'warn', n: W, cls: 'seg-warn', word: W === 1 ? 'warning' : 'warnings' },
    { k: 'FAIL', key: 'fail', n: F, cls: 'seg-fail', word: 'fail' },
  ];
  const tipFor = (p) => tt(p.k, [[fmt.int(p.n), 'plans'], [fmt.share(p.n, total), `of ${fmt.int(total)}`]]);
  const label = `Verdicts: ${parts.map((p) => `${fmt.int(p.n)} ${p.k}`).join(', ')} of ${fmt.int(total)} plans`;
  const chart = html`
    ${segBar(parts.map((p) => ({ value: p.n, cls: p.cls, tip: tipFor(p) })), label)}
    <ul class="legend" aria-label="Verdict legend">${parts.map((p) => html`<li><a href="#/cases?verdict=${p.k}" data-tt="${tipFor(p)}" aria-label="${fmt.int(p.n)} ${p.k} plans, view them">${statusIcon(p.key, p.k)}${fmt.human(p.key)} <b>${fmt.int(p.n)}</b></a></li>`)}</ul>`;
  const table = html`<table class="data"><thead><tr><th scope="col">Verdict</th><th scope="col" class="num">Plans</th><th scope="col" class="num">Share</th></tr></thead>
    <tbody>${parts.map((p) => html`<tr><th scope="row">${verdictBadge(p.k)}</th><td class="num">${fmt.int(p.n)}</td><td class="num">${fmt.share(p.n, total)}</td></tr>`)}</tbody></table>`;
  return html`<section class="card hero s-5 hero-col" aria-labelledby="hero-h">
    <div class="hero__top"><div><h2 class="hero__label" id="hero-h">Evaluator verdicts</h2>
      <p class="hero__fig"><span>${fmt.int(P)} of ${fmt.int(total)}</span> <span>plans pass</span></p></div>${tableToggle('verdicts', 'verdicts')}</div>
    <p class="hero__sub"><b>${fmt.int(F)}</b> fail · ${W ? html`<a href="#/cases?verdict=WARN"><b>${fmt.int(W)}</b> ${W === 1 ? 'warning' : 'warnings'}</a>` : html`<b>0</b> warnings`} · ${fmt.share(P, total)} pass rate</p>
    <div class="hero__foot">${chartFrame('verdicts', chart, table)}</div>
  </section>`;
}

function statTiles(s) {
  const b = s.budget, u = s.usage;
  const out = [];
  if (b) {
    const label = `${fmt.usd(b.allocated_usd)} allocated, ${fmt.usd(b.unallocated_usd)} held back of ${fmt.usd(b.total_usd)}`;
    out.push(tile({ label: 'Allocated', value: fmt.usd(b.allocated_usd), sub: `${fmt.share(b.allocated_usd, b.total_usd)} of ${fmt.usd(b.total_usd)} requested`,
      meter: meterBar(b.allocated_usd, b.unallocated_usd, { label, focusable: true, tip: tt('Budget requested', [[fmt.usd(b.allocated_usd), `allocated · ${fmt.share(b.allocated_usd, b.total_usd)}`], [fmt.usd(b.unallocated_usd), `held back · ${fmt.share(b.unallocated_usd, b.total_usd)}`], [fmt.usd(b.total_usd), 'total']]) }) }));
    out.push(tile({ label: 'Held back', value: fmt.usd(b.unallocated_usd), sub: html`in <a href="#/cases?has=unallocated">${plural(b.cases_with_unallocated || 0, 'case')}</a> where the evidence did not support spending` }));
  } else {
    out.push(tile({ label: 'Allocated', value: DASH, sub: 'Budget data unavailable' }));
    out.push(tile({ label: 'Held back', value: DASH, sub: 'Budget data unavailable' }));
  }
  if (u) {
    out.push(tile({ label: 'Tokens per request', value: fmt.int(u.avg_tokens_per_request), sub: `${fmt.compact(u.total_tokens)} total over ${fmt.int(u.calls)} calls` }));
    out.push(tile({ label: 'Cost', value: fmt.money(u.actual_cost_usd), sub: `Free tier · ${fmt.money(u.list_cost_usd)} at list price` }));
  } else {
    out.push(tile({ label: 'Tokens per request', value: DASH, sub: 'Usage report unavailable' }));
    out.push(tile({ label: 'Cost', value: DASH, sub: 'Usage report unavailable' }));
  }
  return out;
}

function niceScale(max) {
  if (!(max > 0)) return { top: 1, ticks: [0, 1] };
  // Smallest clean step that keeps the axis to at most 8 ticks (7 intervals).
  const mag = 10 ** Math.floor(Math.log10(max / 7));
  const step = [1, 2, 2.5, 5, 10, 20].map((m) => m * mag).find((s) => Math.ceil(max / s) <= 7) || 20 * mag;
  const top = Math.ceil(max / step) * step;
  const ticks = [];
  for (let v = 0; v <= top + step / 2; v += step) ticks.push(v);
  return { top, ticks };
}

function campaignChart(campaigns) {
  if (campaigns == null) return html`<div class="card__body">${missingNote('Campaign data')}</div>`;
  if (!campaigns.length) return html`<div class="card__body">${emptyNote('No campaigns in this run.')}</div>`;
  const key = state.overview.campaignSort;
  const rows = [...campaigns].sort((a, b) => key === 'name' ? String(a.brand).localeCompare(String(b.brand))
    : key === 'held' ? (b.unallocated_usd || 0) - (a.unallocated_usd || 0) || (b.budget_usd || 0) - (a.budget_usd || 0)
      : (b.budget_usd || 0) - (a.budget_usd || 0));
  const { top, ticks } = niceScale(Math.max(...rows.map((r) => r.budget_usd || 0)));
  const pct = (v) => `${((100 * v) / top).toFixed(3)}%`;
  const rowTip = (r) => tt(`${r.brand || r.campaign_id} · ${r.title || r.campaign_id}`, [
    [fmt.usd(r.allocated_usd), `allocated · ${fmt.share(r.allocated_usd, r.budget_usd)}`],
    [fmt.usd(r.unallocated_usd), 'held back'],
    [fmt.usd(r.budget_usd), 'budget'],
    [fmt.int(r.cases), `cases · ${fmt.int(r.PASS)} pass${r.WARN ? `, ${fmt.int(r.WARN)} warn` : ''}${r.FAIL ? `, ${fmt.int(r.FAIL)} fail` : ''}`],
  ]);
  const chart = html`<div class="rbars">
    <div class="rbars__axis" aria-hidden="true"><span>Campaign</span><span class="rbars__ticks">${ticks.map((t) => html`<span style="left:${pct(t)}">${fmt.moneyAxis(t)}</span>`)}</span><span class="rbars__axis-end">Allocated of budget</span></div>
    <div class="rbars__grid" aria-hidden="true">${ticks.map((t) => html`<i style="left:${pct(t)}"></i>`)}</div>
    <ul aria-label="Campaigns, ${key === 'name' ? 'by name' : key === 'held' ? 'by held back' : 'by budget'}">${rows.map((r) => html`<li><a class="rbar" href="#/cases?campaign=${encodeURIComponent(r.campaign_id)}" data-tt="${rowTip(r)}"
        aria-label="${r.brand}, ${r.title || r.campaign_id}: ${fmt.usd(r.allocated_usd)} allocated of ${fmt.usd(r.budget_usd)}, ${fmt.usd(r.unallocated_usd)} held back, ${plural(r.cases || 0, 'case')}${r.WARN ? `, ${r.WARN} WARN` : ''}${r.FAIL ? `, ${r.FAIL} FAIL` : ''}. View cases.">
      <span class="rbar__name"><span>${r.brand || r.campaign_id}</span>${r.FAIL ? html`<span class="rbar__flag rbar__flag--fail">${raw(ICON.fail)}${r.FAIL}</span>` : ''}${r.WARN ? html`<span class="rbar__flag rbar__flag--warn">${raw(ICON.warn)}${r.WARN}</span>` : ''}</span>
      <span class="rbar__track"><span style="display:block;width:${pct(r.budget_usd || 0)}">${meterBar(r.allocated_usd, r.unallocated_usd)}</span></span>
      <span class="rbar__val"><b>${fmt.usd(r.allocated_usd)}</b> <span>of ${fmt.usd(r.budget_usd)}</span></span>
    </a></li>`)}</ul></div>
    <div class="rbars__legend"><ul class="legend"><li><span class="sw seg-alloc" aria-hidden="true"></span>Allocated</li><li><span class="sw seg-held" aria-hidden="true"></span>Held back (rest of the budget)</li><li>${statusIcon('warn', 'Warning')}Cases with a warning</li></ul></div>`;
  const table = html`<div class="table-wrap" tabindex="0" role="region" aria-label="Budget by campaign table"><table class="data">
    <thead><tr><th scope="col">Brand</th><th scope="col">Campaign</th><th scope="col" class="num">Cases</th><th scope="col" class="num">Budget</th><th scope="col" class="num">Allocated</th><th scope="col" class="num">Held back</th><th scope="col">Verdicts</th></tr></thead>
    <tbody>${rows.map((r) => html`<tr><th scope="row"><a href="#/cases?campaign=${encodeURIComponent(r.campaign_id)}">${r.brand || r.campaign_id}</a></th><td>${r.title || DASH}</td>
      <td class="num">${fmt.int(r.cases)}</td><td class="num">${fmt.usd(r.budget_usd)}</td><td class="num">${fmt.usd(r.allocated_usd)}</td><td class="num">${fmt.usd(r.unallocated_usd)}</td>
      <td class="nowrap">${fmt.int(r.PASS)} pass${r.WARN ? ` · ${fmt.int(r.WARN)} warn` : ''}${r.FAIL ? ` · ${fmt.int(r.FAIL)} fail` : ''}</td></tr>`)}</tbody></table></div>`;
  return chartFrame('campaigns', chart, table);
}

function trapsList(traps, counts) {
  if (traps == null) return missingNote('Trap counts');
  const keys = [...Object.keys(TRAP_INFO).filter((k) => k in traps), ...Object.keys(traps).filter((k) => !(k in TRAP_INFO))];
  if (!keys.length) return emptyNote('No traps recorded.');
  const total = counts && counts.cases;
  const max = Math.max(...keys.map((k) => traps[k] || 0), 1);
  const rows = keys.map((k) => ({ k, n: traps[k] || 0, t: (TRAP_INFO[k] || [fmt.human(k)])[0], d: (TRAP_INFO[k] || [, ''])[1] }));
  const chart = html`<ul class="mlist">${rows.map((r) => html`<li><a class="mrow" href="#/cases?tag=${encodeURIComponent(r.k)}"
      data-tt="${tt(r.t, [[fmt.int(r.n), 'cases'], ...(total ? [[fmt.share(r.n, total), `of ${fmt.int(total)} requests`]] : [])])}" aria-label="${r.t}: ${plural(r.n, 'case')}. ${r.d} View cases.">
    <span class="mrow__name">${r.t}</span>
    <span class="bar1" aria-hidden="true"><i style="width:${((100 * r.n) / max).toFixed(2)}%"></i></span>
    <span class="mrow__fig">${fmt.int(r.n)}</span>
    <span class="mrow__desc">${r.d}</span></a></li>`)}</ul>`;
  const table = html`<table class="data"><thead><tr><th scope="col">Trap</th><th scope="col" class="num">Cases</th><th scope="col" class="num">Share</th></tr></thead>
    <tbody>${rows.map((r) => html`<tr><th scope="row">${r.t}</th><td class="num">${fmt.int(r.n)}</td><td class="num">${total ? fmt.share(r.n, total) : DASH}</td></tr>`)}</tbody></table>`;
  return chartFrame('traps', chart, table);
}

function outputsList(outputs, objectives, counts) {
  const total = counts ? counts.cases : null;
  const part1 = outputs == null ? missingNote('Output counts') : html`<ul class="slist">${OUTPUT_INFO.map(([k, has, label, hint]) => html`<li>
    <a class="srow" href="#/cases?has=${has}"><span class="srow__name">${label}<span class="srow__hint">${hint}</span></span>
    <span class="srow__fig">${fmt.int(outputs[k] || 0)}${total ? html`<small>${fmt.share(outputs[k] || 0, total)}</small>` : ''}</span></a></li>`)}</ul>`;
  let part2 = '';
  if (objectives && Object.keys(objectives).length) {
    const entries = Object.entries(objectives).sort((a, b) => b[1] - a[1]);
    const n = entries.reduce((a, [, v]) => a + v, 0);
    part2 = html`<h3 class="sub-h sub-h--gap">Client objectives</h3><ul class="slist">${entries.map(([k, v]) => html`<li>
      <a class="srow" href="#/cases?objective=${encodeURIComponent(k)}"><span class="srow__name">${fmt.human(k)}</span>
      <span class="srow__fig">${fmt.int(v)}<small>${fmt.share(v, n)}</small></span></a></li>`)}</ul>`;
  } else if (objectives == null) {
    part2 = html`<div style="margin-top:16px">${missingNote('Objective counts')}</div>`;
  }
  return html`${part1}${part2}`;
}

function modelUsage(u) {
  const per = Array.isArray(u.per_model) ? u.per_model : [];
  if (!per.length) return html`<div class="card__body">${emptyNote('No model calls recorded.')}</div>`;
  const rows = [...per].sort((a, b) => (b.calls || 0) - (a.calls || 0));
  const max = Math.max(...rows.map((m) => m.calls || 0), 1);
  const tokens = (m) => (m.input_tokens || 0) + (m.output_tokens || 0);
  const chart = html`<div class="table-wrap"><table class="data usage-table">
    <colgroup><col class="u-name"><col style="width:34%"><col class="u-in"><col class="u-out"><col class="u-last"></colgroup>
    <thead><tr><th scope="col">Model</th><th scope="col">Calls</th><th scope="col" class="num">Input tokens</th><th scope="col" class="num">Output tokens</th><th scope="col" class="num">List cost</th></tr></thead>
    <tbody>${rows.map((m) => html`<tr>
      <th scope="row"><span class="mono">${m.model}</span><span class="sub-num">${m.provider || ''}</span></th>
      <td><div class="cell-bar"><span class="bar1" tabindex="0" role="img" aria-label="${m.model}: ${fmt.int(m.calls)} calls" data-tt="${tt(m.model, [[fmt.int(m.calls), `calls · ${fmt.share(m.calls, u.calls)} of all`], [fmt.int(m.cache_hits), 'cache hits'], [fmt.compact(tokens(m)), 'tokens']])}"><i style="width:${((100 * (m.calls || 0)) / max).toFixed(2)}%"></i></span><span class="val">${fmt.int(m.calls)}</span></div></td>
      <td class="num">${fmt.int(m.input_tokens)}</td><td class="num">${fmt.int(m.output_tokens)}</td><td class="num">${fmt.money(m.list_cost_usd, 4)}</td></tr>`)}</tbody></table></div>`;
  return chartFrame('models', chart, modelTable(rows, u));
}

/** Full per-model table (Overview table view and Evaluation). Shares the usage-table column grid. */
function modelTable(rows, u) {
  const tot = (m) => (m.input_tokens || 0) + (m.output_tokens || 0);
  const all = u.total_tokens || rows.reduce((a, x) => a + tot(x), 0);
  const max = Math.max(...rows.map(tot), 1);
  return html`<div class="table-wrap" tabindex="0" role="region" aria-label="Usage per model"><table class="data usage-table">
    <colgroup><col class="u-name"><col class="u-calls"><col class="u-in"><col class="u-out"><col class="u-bar"><col class="u-last"></colgroup>
    <thead><tr><th scope="col">Model</th><th scope="col" class="num">Calls</th><th scope="col" class="num">Input tokens</th><th scope="col" class="num">Output tokens</th><th scope="col">Share of tokens</th><th scope="col" class="num">List cost</th></tr></thead>
    <tbody>${rows.map((m) => html`<tr>
      <th scope="row"><span class="mono">${m.model}</span><span class="sub-num">${m.provider || ''}</span></th>
      <td class="num">${fmt.int(m.calls)}<span class="sub-num">${fmt.int(m.live)} live · ${fmt.int(m.cache_hits)} cached</span></td>
      <td class="num">${fmt.int(m.input_tokens)}</td><td class="num">${fmt.int(m.output_tokens)}</td>
      <td><div class="cell-bar"><span class="bar1" role="img" aria-label="${fmt.share(tot(m), all)} of tokens" data-tt="${tt(m.model, [[fmt.int(tot(m)), 'tokens'], [fmt.share(tot(m), all), 'of all tokens']])}"><i style="width:${((100 * tot(m)) / max).toFixed(2)}%"></i></span><span class="val">${fmt.share(tot(m), all)}</span></div></td>
      <td class="num">${fmt.money(m.list_cost_usd, 4)}</td></tr>`)}</tbody></table></div>`;
}

function runDetails(run, usage) {
  if (!run) return html`<div class="s-12">${disclosure({ title: 'Run details', body: missingNote('The run manifest') })}</div>`;
  const models = listModels(run.models);
  const used = Array.isArray(run.models_used) ? run.models_used : [];
  const pre = run.git_commit_in_history === false;
  const item = (k, v) => html`<div><dt>${k}</dt><dd>${v}</dd></div>`;
  return html`<div class="s-12">${disclosure({ id: 'run-details', title: 'Run details', sub: html`<span class="mono">${run.run_id || DASH}</span> · finished ${fmt.day(run.finished_at)}`, body: html`<dl class="dl2">
    ${item('Run id', html`<span class="mono">${run.run_id || DASH}</span>`)}
    ${item('Requests', usage ? fmt.int(usage.requests) : DASH)}
    ${item('Started', fmt.dateTime(run.started_at))}
    ${item('Finished', fmt.dateTime(run.finished_at))}
    ${item('Commit', run.git_commit ? html`<span class="mono">${String(run.git_commit).slice(0, 7)}</span>${pre ? html` <span class="tag" data-tt="Recorded when the run started; the repository history was later rewritten, so this hash is not in the published history.">pre-rewrite</span>` : ''}` : DASH)}
    ${item('Prompt versions', listPrompts(run.prompts).join(', ') || DASH)}
    ${item('Models configured', models.length ? html`<span class="mono">${models.join(', ')}</span>` : DASH)}
    ${item('Models used', used.length ? html`<span class="mono">${used.join(', ')}</span>` : DASH)}
  </dl>` })}</div>`;
}

/* =========================================================================
   View: Cases (filter, search, sort, paginate; state lives in the URL)
   ========================================================================= */

const VERDICT_RANK = { FAIL: 0, WARN: 1, PASS: 2 };
const HAS_FILTERS = {
  proposed: ['Proposed test', (c) => c.has_proposed_test],
  analyzed: ['Analyzed A/B test', (c) => c.has_analyzed_test],
  creative: ['Creative edits', (c) => c.has_creative],
  overrides: ['Validated overrides', (c) => (c.n_overrides || 0) > 0],
  unallocated: ['Held-back budget', (c) => (c.unallocated_usd || 0) > 0],
};
const OBJ_SHORT = { cost_per_outcome: 'Cost/outcome', max_confirmed_outcomes: 'Max outcomes', confirmed_outcomes: 'Outcomes', net_value: 'Net value' };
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
const NUM_SORTS = ['budget', 'allocated', 'unallocated', 'allocs'];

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

function outputChips(c) {
  const items = [
    ['proposed', 'Proposed test', c.has_proposed_test],
    ['analyzed', 'Analyzed A/B test', c.has_analyzed_test],
    ['creative', 'Creative edits', c.has_creative],
    ['overrides', `Validated overrides${c.n_overrides ? ` (${c.n_overrides})` : ''}`, (c.n_overrides || 0) > 0],
  ];
  const on = items.filter((i) => i[2]).map((i) => i[1]);
  return html`<span class="outs" role="img" aria-label="${on.length ? `Outputs: ${on.join(', ')}` : 'No extra outputs'}">${items.map(([k, t, v]) => html`<span class="out${v ? ' on' : ''}" data-tt="${v ? t : `${t}: none`}">${raw(ICON.out[k])}</span>`)}</span>`;
}

async function viewCases(ctx) {
  const data = await api.cases();
  if (!ctx.isCurrent()) return;
  const all = (data && data.cases) || [];
  const cs = state.cases;

  // Deep-link params override remembered state.
  const p = ctx.params;
  if ([...p.keys()].length) {
    cs.filters = { ...DEFAULT_FILTERS };
    for (const k of Object.keys(DEFAULT_FILTERS)) if (p.get(k)) cs.filters[k] = p.get(k);
    cs.sort = { key: 'case', dir: 'asc' };
    if (p.get('sort')) { const [k, d] = p.get('sort').split(':'); if (SORTERS[k]) cs.sort = { key: k, dir: d === 'desc' ? 'desc' : 'asc' }; }
    cs.page = Math.max(1, Number(p.get('page')) || 1);
    if (PAGE_SIZES.includes(Number(p.get('size')))) cs.pageSize = Number(p.get('size'));
  }

  const uniq = (fn) => [...new Set(all.flatMap(fn).filter(Boolean))];
  const objectives = uniq((c) => [c.objective]).sort();
  const campaigns = [...new Map(all.map((c) => [c.campaign_id, c.brand])).entries()].sort((a, b) => String(a[1]).localeCompare(String(b[1])));
  const tags = uniq((c) => c.tags || []).sort();
  const f = cs.filters;
  const opt = (v, label, cur) => html`<option value="${v}" ${v === cur ? raw('selected') : ''}>${label}</option>`;
  const sel = (id, key, label, options) => html`<label for="${id}" class="sr-only">${label}</label><select id="${id}" class="select${f[key] ? ' is-set' : ''}" data-f="${key}">${options}</select>`;
  const sortOpts = [['case:asc', 'Case number'], ['budget:desc', 'Budget, high first'], ['unallocated:desc', 'Held back, high first'], ['verdict:asc', 'Verdict, failing first'], ['brand:asc', 'Brand']];

  ctx.main.innerHTML = String(html`
    <div class="page-head"><div class="page-head__title"><h1>Cases</h1>
      <p class="page-head__sub">${plural(all.length, 'client request')}. Search, filter and sort, then open a case for its plan, checks and trace.</p></div></div>
    ${missingBanner(data && data.missing)}
    <section class="card" aria-labelledby="cases-h">
      <h2 id="cases-h" class="sr-only">Case list</h2>
      <form class="filters" role="search" aria-label="Filter cases" onsubmit="return false">
        <div class="search">${raw(ICON.search)}<label for="f-q" class="sr-only">Search cases</label><input id="f-q" class="input" type="search" placeholder="Search cases" title="Search by case id, brand or question text" value="${f.q}" autocomplete="off"></div>
        ${sel('f-verdict', 'verdict', 'Verdict', html`${opt('', 'All verdicts', f.verdict)}${['PASS', 'WARN', 'FAIL'].map((v) => opt(v, v, f.verdict))}`)}
        ${sel('f-objective', 'objective', 'Objective', html`${opt('', 'All objectives', f.objective)}${objectives.map((o) => opt(o, fmt.human(o), f.objective))}`)}
        ${sel('f-campaign', 'campaign', 'Campaign', html`${opt('', 'All campaigns', f.campaign)}${campaigns.map(([id, brand]) => opt(id, `${brand || id}`, f.campaign))}`)}
        ${sel('f-has', 'has', 'Includes', html`${opt('', 'Any output', f.has)}${Object.entries(HAS_FILTERS).map(([k, [label]]) => opt(k, label, f.has))}`)}
        ${tags.length ? sel('f-tag', 'tag', 'Tag', html`${opt('', 'All tags', f.tag)}${tags.map((t) => opt(t, fmt.human(t), f.tag))}`) : ''}
        <label for="f-sort" class="sr-only">Sort</label><select id="f-sort" class="select only-narrow">${sortOpts.map(([v, l]) => opt(v, l, `${cs.sort.key}:${cs.sort.dir}`))}</select>
        <button type="button" class="btn btn--ghost" id="f-reset">Reset</button>
        <span class="filters__count" id="result-line" aria-live="polite"></span>
      </form>
      <div class="table-wrap cases-wrap" id="cases-table" tabindex="-1"></div>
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

    $('#result-line', ctx.main).innerHTML = String(html`<b>${fmt.int(list.length)}</b> of ${fmt.int(all.length)}<span class="sr-only"> cases</span> · ${fmt.usd(sum(list, (c) => c.budget_usd))} budget · ${fmt.usd(sum(list, (c) => c.unallocated_usd))} held back`);
    $$('select[data-f]', ctx.main).forEach((s) => s.classList.toggle('is-set', !!cs.filters[s.dataset.f]));
    const fs = $('#f-sort', ctx.main); if (fs) fs.value = `${cs.sort.key}:${cs.sort.dir}`;

    const s = cs.sort;
    $('#cases-table', ctx.main).innerHTML = String(list.length ? html`<table class="data cases-table" aria-describedby="result-line">
      <caption class="sr-only">Cases, sortable by column. Page ${cs.page} of ${pages}.</caption>
      <colgroup><col class="c-case"><col class="c-brand"><col><col class="c-obj"><col class="c-money"><col class="c-money c-alloc"><col class="c-held"><col class="c-outs"><col class="c-verdict"></colgroup>
      <thead><tr>
        ${sortHeader('Case', 'case', s)}${sortHeader('Brand', 'brand', s)}<th scope="col">Question</th>${sortHeader('Objective', 'objective', s, { cls: 'col-obj' })}
        ${sortHeader('Budget', 'budget', s, { num: true })}${sortHeader('Allocated', 'allocated', s, { num: true, cls: 'col-alloc' })}${sortHeader('Held back', 'unallocated', s, { num: true })}
        <th scope="col" class="col-outs">Outputs</th>${sortHeader('Verdict', 'verdict', s)}
      </tr></thead>
      <tbody>${rows.map((c) => html`<tr data-id="${c.case_id}">
        <td class="col-case"><a href="#/case/${encodeURIComponent(c.case_id)}" class="mono">${c.case_id}</a></td>
        <td class="col-brand">${c.brand || DASH}</td>
        <td class="col-q"><div class="q-cell" data-tt="${c.question_short || ''}">${c.question_short || DASH}</div></td>
        <td class="col-obj muted">${OBJ_SHORT[c.objective] || fmt.human(c.objective)}</td>
        <td class="num col-budget">${fmt.usd(c.budget_usd)}</td>
        <td class="num col-alloc">${fmt.usd(c.allocated_usd)}</td>
        <td class="num col-held${c.unallocated_usd > 0 ? '' : ' muted'}">${fmt.usd(c.unallocated_usd)}</td>
        <td class="col-outs">${outputChips(c)}</td>
        <td class="col-verdict" ${c.reason && verdictKey(c.verdict) !== 'pass' ? raw(`data-tt="${esc(c.reason)}"`) : ''}>${verdictBadge(c.verdict)}</td>
      </tr>`)}</tbody></table>` : html`<div class="card__body">${emptyNote('No cases match these filters.')}<p style="margin-top:16px"><button type="button" class="btn" data-clear>Clear filters</button></p></div>`);

    $('#pager', ctx.main).innerHTML = String(html`<span class="tnum">Showing ${list.length ? fmt.int(start + 1) : 0}–${fmt.int(Math.min(start + cs.pageSize, list.length))} of ${fmt.int(list.length)}</span>
      <div class="pager__ctrls">
        <label for="f-size" class="sr-only">Rows per page</label>
        <select id="f-size" class="select">${PAGE_SIZES.map((n) => html`<option value="${n}" ${n === cs.pageSize ? raw('selected') : ''}>${n} per page</option>`)}</select>
        <button type="button" class="btn btn--sm" data-page="prev" ${cs.page <= 1 ? raw('disabled') : ''} aria-label="Previous page">${raw(ICON.left)}</button>
        <span class="tnum" aria-live="polite">Page ${cs.page} of ${pages}</span>
        <button type="button" class="btn btn--sm" data-page="next" ${cs.page >= pages ? raw('disabled') : ''} aria-label="Next page">${raw(ICON.right)}</button>
      </div>`);

    // Keep the URL in sync so the current list is shareable.
    const qp = new URLSearchParams();
    for (const [k, v] of Object.entries(cs.filters)) if (v) qp.set(k, v);
    if (cs.sort.key !== 'case' || cs.sort.dir !== 'asc') qp.set('sort', `${cs.sort.key}:${cs.sort.dir}`);
    if (cs.page > 1) qp.set('page', cs.page);
    if (cs.pageSize !== 50) qp.set('size', cs.pageSize);
    replaceHashQuery('/cases', qp);
    if (focusTable) $('#cases-table', ctx.main).focus({ preventScroll: true });
  };

  const setFilter = (k, v) => { cs.filters[k] = v; update({ resetPage: true }); };
  let timer;
  $('#f-q', ctx.main).addEventListener('input', (e) => { clearTimeout(timer); timer = setTimeout(() => setFilter('q', e.target.value), 120); });
  $$('select[data-f]', ctx.main).forEach((s) => s.addEventListener('change', () => setFilter(s.dataset.f, s.value)));
  const resetAll = () => {
    cs.filters = { ...DEFAULT_FILTERS };
    $('#f-q', ctx.main).value = '';
    $$('select[data-f]', ctx.main).forEach((s) => { s.value = ''; });
    update({ resetPage: true });
  };
  $('#f-reset', ctx.main).addEventListener('click', resetAll);

  ctx.main.addEventListener('click', (e) => {
    const sortBtn = e.target.closest('[data-sort]');
    if (sortBtn) {
      const k = sortBtn.dataset.sort;
      cs.sort = cs.sort.key === k ? { key: k, dir: cs.sort.dir === 'asc' ? 'desc' : 'asc' } : { key: k, dir: NUM_SORTS.includes(k) ? 'desc' : 'asc' };
      update({ resetPage: true });
      $(`[data-sort="${k}"]`, ctx.main)?.focus();
      return;
    }
    const pg = e.target.closest('[data-page]');
    if (pg) {
      cs.page += pg.dataset.page === 'next' ? 1 : -1;
      update();
      const again = $(`[data-page="${pg.dataset.page}"]`, ctx.main);
      if (again && !again.disabled) again.focus(); else $('#cases-table', ctx.main).focus();
      return;
    }
    if (e.target.closest('[data-clear]')) { resetAll(); return; }
    const tr = e.target.closest('tr[data-id]');
    if (tr && !e.target.closest('a,button')) location.hash = `#/case/${encodeURIComponent(tr.dataset.id)}`;
  });
  ctx.main.addEventListener('change', (e) => {
    if (e.target.id === 'f-size') { cs.pageSize = Number(e.target.value) || 50; update({ resetPage: true }); $('#f-size', ctx.main)?.focus(); }
    if (e.target.id === 'f-sort') { const [k, d] = e.target.value.split(':'); cs.sort = { key: k, dir: d }; update({ resetPage: true }); }
  });

  update();
}

/* =========================================================================
   View: Case detail
   ========================================================================= */

const GROUP_ORDER = ['evidence', 'reasoning', 'decision'];
const tally = (arr) => {
  const t = { pass: 0, warn: 0, fail: 0, skip: 0 };
  for (const c of arr) { const k = verdictKey(c.status); if (k in t) t[k]++; else t.skip++; }
  t.applied = t.pass + t.warn + t.fail;
  return t;
};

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

  const navBtn = (target, dir, label) => {
    const inner = dir === 'prev' ? html`${raw(ICON.left)}Prev` : html`Next${raw(ICON.right)}`;
    return target
      ? html`<a class="btn btn--sm" href="#/case/${encodeURIComponent(target)}" rel="${dir}" aria-label="${label}: ${target}" data-tt="${tt(`${label}: ${target}`, [[dir === 'prev' ? '[' : ']', 'keyboard shortcut']])}">${inner}</a>`
      : html`<span class="btn btn--sm" aria-disabled="true">${inner}</span>`;
  };

  const head = html`<div class="page-head">
    <div class="page-head__title">
      <nav class="crumbs" aria-label="Breadcrumb"><a href="#/cases">Cases</a><span aria-hidden="true">/</span><span aria-current="page">${id}</span></nav>
      <div class="case-title"><h1>${id}</h1>${verdict ? verdictBadge(verdict, true) : ''}</div>
      <p class="case-meta"><b>${(brief && brief.brand) || (row && row.brand) || DASH}</b>${brief && brief.title ? ` · ${brief.title}` : ''} · <span class="mono">${req.campaign_id || (row && row.campaign_id) || ''}</span></p>
      ${tags.length ? html`<div class="chips" aria-label="Tags">${tags.map((t) => html`<a class="tag" href="#/cases?tag=${encodeURIComponent(t)}">${fmt.human(t)}</a>`)}</div>` : ''}
    </div>
    <div class="case-nav">
      ${ids ? html`<span class="case-nav__pos">${fmt.int(pos + 1)} of ${fmt.int(ids.length)} in ${scopeLabel}</span>` : ''}
      ${navBtn(prev, 'prev', 'Previous case')}${navBtn(next, 'next', 'Next case')}
    </div>
  </div>`;

  ctx.main.innerHTML = String(html`${head}
    ${missingBanner(d.missing)}
    ${ev && ev.reason && verdictKey(verdict) !== 'pass' ? html`<div class="note note--${verdictKey(verdict) === 'fail' ? 'fail' : 'warn'} banner" role="note">${raw(ICON[verdictKey(verdict) === 'fail' ? 'fail' : 'warn'])}<span><b>${STATUS_LABEL[verdictKey(verdict)] || verdict}:</b> ${ev.reason}</span></div>` : ''}
    ${statStrip(req, plan, ev, row)}
    <div class="detail">
      <div class="detail__main stack">
        ${requestCard(req)}
        ${plan ? html`
          ${allocationCard(plan, req, scopeMap)}
          ${metricsCard(plan, scopeMap)}
          ${comparisonsCard(plan.comparisons)}
          ${creativesCard(plan.creative_recommendations)}
          ${card({ id: 'rationale', title: 'Rationale', body: plan.rationale ? html`<div class="prose"><p>${plan.rationale}</p></div>` : emptyNote('No rationale in this plan.') })}
        ` : card({ title: 'Plan', body: missingNote('The plan for this case') })}
        ${traceCard(d.trace)}
        ${scopesCard(scopes, plan)}
        ${briefCard(brief)}
      </div>
      <aside class="detail__rail" aria-label="Evaluator checks and evidence">
        <div class="stack">
          <div class="rail-checks">${checksCard(ev)}</div>
          <div class="rail-evidence">${evidenceCard(plan && plan.evidence_refs)}</div>
        </div>
      </aside>
    </div>`);

  ctx.main.dataset.prev = prev || '';
  ctx.main.dataset.next = next || '';

  const more = $('[data-trace-more]', ctx.main);
  if (more) more.addEventListener('click', () => {
    const open = more.getAttribute('aria-expanded') === 'true';
    $$('.step--extra', ctx.main).forEach((li) => { li.hidden = open; });
    more.setAttribute('aria-expanded', String(!open));
    more.textContent = open ? more.dataset.showLabel : 'Show first 6 steps';
    if (!open) $$('.step--extra', ctx.main)[0]?.querySelector('.step__name')?.scrollIntoView({ block: 'nearest' });
  });
}

function statStrip(req, plan, ev, row) {
  const allocs = plan && Array.isArray(plan.allocations) ? plan.allocations : null;
  const allocated = allocs ? sum(allocs, (a) => a.allocation_usd) : row ? row.allocated_usd : null;
  const held = plan ? plan.unallocated_budget_usd : row ? row.unallocated_usd : null;
  const budget = isNum(req.budget_usd) ? toNum(req.budget_usd) : row ? row.budget_usd : null;
  const t = ev && Array.isArray(ev.checks) ? tally(ev.checks) : null;
  const tiles = [
    tile({ label: 'Budget', value: fmt.usd(budget), sub: fmt.human(req.objective) }),
    tile({ label: 'Allocated', value: fmt.usd(allocated), sub: allocs ? `${fmt.share(allocated, budget)} · ${plural(allocs.length, 'placement')}` : '' }),
    tile({ label: 'Held back', value: fmt.usd(held), sub: isNum(held) && held > 0 ? `${fmt.share(held, budget)} of budget` : 'Fully allocated' }),
    t ? tile({ label: 'Evaluator checks passed', value: html`${fmt.int(t.pass)}<small>/${fmt.int(t.applied)}</small>`, sub: `${t.skip ? `${fmt.int(t.skip)} not applicable` : 'All applicable'}${t.warn ? ` · ${t.warn} warn` : ''}${t.fail ? ` · ${t.fail} fail` : ''}` })
      : tile({ label: 'Evaluator checks passed', value: DASH, sub: 'Evaluation unavailable' }),
  ];
  return html`<div class="tiles tiles--4 stat-strip">${tiles}</div>`;
}

function requestCard(req) {
  if (!req || !Object.keys(req).length) return card({ title: 'Client request', body: missingNote('The request') });
  const secLimit = req.secondary_metric ? `${fmt.human(req.secondary_metric)} ${fmt.op(req.secondary_operator)} ${fmt.pct(req.secondary_limit_pct)}` : DASH;
  const fact = (k, v) => html`<div><dt>${k}</dt><dd>${v}</dd></div>`;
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
  const held = plan.unallocated_budget_usd || 0;
  const allocated = sum(allocs, (a) => a.allocation_usd);
  const budget = isNum(req.budget_usd) ? toNum(req.budget_usd) : allocated + held;
  const parts = [
    ...allocs.map((a) => ({ value: a.allocation_usd || 0, cls: 'seg-alloc', tip: tt(`${a.ad_variant_id} in ${scopeId(a)}`, [[fmt.money(a.allocation_usd), 'allocated'], [fmt.share(a.allocation_usd, budget), 'of budget'], ...(scopeMap.get(scopeId(a)) ? [[scopeText(scopeMap.get(scopeId(a))), null]] : [])]) })),
    { value: held, cls: 'seg-held', tip: tt('Held back', [[fmt.money(held), 'not allocated'], [fmt.share(held, budget), 'of budget']]) },
  ];
  const label = `Budget split: ${fmt.money(allocated)} allocated across ${plural(allocs.length, 'placement')}, ${fmt.money(held)} held back of ${fmt.money(budget)}`;
  const body = html`
    ${segBar(parts, label, { focusable: true })}
    <div class="alloc-legend"><ul class="legend"><li><span class="sw seg-alloc" aria-hidden="true"></span>Allocated <b>${fmt.money(allocated)}</b> ${fmt.share(allocated, budget)}</li><li><span class="sw seg-held" aria-hidden="true"></span>Held back <b>${fmt.money(held)}</b> ${fmt.share(held, budget)}</li></ul>
      <span class="muted tnum" style="font-size:13px">Budget ${fmt.money(budget)}</span></div>`;
  const table = allocs.length ? html`<div class="table-wrap" style="margin:16px -24px -24px" tabindex="0" role="region" aria-label="Allocations table"><table class="data">
    <thead><tr><th scope="col">Ad</th><th scope="col">Scope</th><th scope="col">Placement</th><th scope="col" class="num">Allocation</th><th scope="col" class="num">Share</th><th scope="col" class="num">Scope cap</th></tr></thead>
    <tbody>${allocs.map((a) => { const sc = scopeMap.get(scopeId(a)); return html`<tr>
      <td><span class="chip chip--accent">${a.ad_variant_id}</span></td><td><span class="chip">${scopeId(a)}</span></td>
      <td class="muted">${scopeText(sc) || DASH}</td>
      <td class="num"><b>${fmt.money(a.allocation_usd)}</b></td><td class="num">${fmt.share(a.allocation_usd, budget)}</td>
      <td class="num muted">${sc && isNum(sc.max_spend_usd) ? fmt.money(sc.max_spend_usd) : DASH}</td></tr>`; })}
    ${held > 0 ? html`<tr><td colspan="3" class="muted">Held back</td><td class="num"><b>${fmt.money(held)}</b></td><td class="num">${fmt.share(held, budget)}</td><td></td></tr>` : ''}
    </tbody></table></div>` : html`<div style="margin-top:16px">${emptyNote('Nothing was funded: the evidence did not support any eligible placement, so the full budget is held back.')}</div>`;
  return card({ id: 'allocations', title: 'Allocation', sub: 'Ads × eligible placements funded by the plan', count: allocs.length, body: html`${body}${table}` });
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
      <thead><tr><th scope="col">Ad</th><th scope="col">Scope</th><th scope="col" class="num col-spend">Spend</th><th scope="col" class="num">Outcomes</th>
        <th scope="col" class="num wrap-h">${fmt.human(p0.name || 'Primary')}</th><th scope="col" class="num wrap-h">${fmt.human(s0.name || 'Secondary')}</th><th scope="col">Limit</th><th scope="col">Funding</th></tr></thead>
      <tbody>${rows.map((r) => {
        const key = `${r.ad_variant_id}|${scopeId(r)}`;
        const isF = allocs.has(key);
        const sc = scopeMap.get(scopeId(r));
        const sec = r.secondary || {};
        const pst = r.primary && String(r.primary.status || '').toLowerCase();
        return html`<tr class="${isF ? 'is-funded' : ''}">
          <td><span class="chip chip--accent">${r.ad_variant_id}</span></td>
          <td><span class="chip">${scopeId(r)}</span>${sc ? html`<span class="sub-num">${sc.region || sc.country || ''}</span>` : ''}</td>
          <td class="num col-spend">${fmt.money(r.spend_usd)}</td><td class="num">${fmt.int(r.qualifying_outcomes)}</td>
          <td class="num">${r.primary ? fmt.metric(r.primary.value, r.primary.unit) : DASH}${pst && pst !== 'confirmed' ? html`<span class="sub-num">${pst}</span>` : ''}</td>
          <td class="num">${r.secondary ? fmt.metric(sec.value, sec.unit) : DASH}${isNum(sec.numerator) && isNum(sec.denominator) ? html`<span class="sub-num">${fmt.int(sec.numerator)} / ${fmt.int(sec.denominator)}</span>` : ''}</td>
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
      ['Fits sample', typeof c.fits_sample === 'boolean' ? yesNo(c.fits_sample) : null],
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
          <div><h4 class="sub-h">Varied</h4>${(c.varied || []).length ? html`<ul class="varied">${c.varied.map((v) => html`<li>${v}</li>`)}</ul>` : html`<span class="muted">${DASH}</span>`}</div>
          <div><h4 class="sub-h">Held fixed</h4>${(c.held_fixed || []).length ? html`<ul>${c.held_fixed.map((v) => html`<li>${v}</li>`)}</ul>` : html`<span class="muted">${DASH}</span>`}</div>
        </div>
        ${c.finding ? html`<div><h4 class="sub-h">Finding</h4><div class="finding measure-72">${raw(findingHtml(c.finding))}</div></div>` : ''}
        ${c.decision_rule ? html`<div><h4 class="sub-h">Decision rule</h4><p class="rule">${c.decision_rule}</p></div>` : ''}
        ${feas.length ? html`<div><h4 class="sub-h">Feasibility</h4><dl class="feas">${feas.map(([k, v]) => html`<div><dt>${k}</dt><dd>${v}</dd></div>`)}</dl></div>` : ''}
      </div>
    </article>`;
  }) : emptyNote('No A/B findings or proposed tests in this plan.');
  return card({ id: 'comparisons', title: 'Comparisons', sub: 'Completed A/B findings and proposed follow-up tests', count: items.length, body });
}

const TS_RE = /\b\d{1,2}:\d{2}(?:\.\d+)?(?:\s*[-–]\s*\d{1,2}:\d{2}(?:\.\d+)?)?(?:\s*s\b)?/;
function creativesCard(list) {
  const items = Array.isArray(list) ? list : [];
  const body = items.length ? items.map((c) => {
    const ref = String(c.reference || '');
    const isTime = TS_RE.test(ref);
    return html`<article class="creative">
      <div class="creative__head"><span class="chip chip--accent">${c.ad_variant_id}</span><span class="creative__el">${fmt.human(c.element)}</span>${c.source_id ? html`<span class="chip" data-tt="Source">${c.source_id}</span>` : ''}</div>
      ${ref ? html`<div><span class="chip chip--wrap${isTime ? '' : ''}"><span class="sr-only">${isTime ? 'Timestamp reference:' : 'Quoted reference:'}</span>${raw(isTime ? ICON.clock : ICON.quote)}<span${isTime ? raw(' class="mono"') : ''}>${ref}</span></span></div>` : ''}
      <p class="creative__change"><b>Change:</b> ${c.proposed_change || DASH}</p>
      ${c.reason ? html`<p class="creative__reason">${c.reason}</p>` : ''}
    </article>`;
  }) : emptyNote('No creative recommendations in this plan.');
  return card({ id: 'creatives', title: 'Creative recommendations', sub: 'Edits citing exact timestamps, image details or copy lines', count: items.length, body });
}

function evidenceCard(refs) {
  if (refs == null) return card({ title: 'Evidence cited', body: missingNote('Evidence references') });
  if (!refs.length) return card({ id: 'evidence', title: 'Evidence cited', body: emptyNote('No evidence cited.') });
  return card({ id: 'evidence', cls: 'evidence', title: 'Evidence cited', count: refs.length, body: html`<ul class="refs">${refs.map((r) => html`<li><span class="chip" data-tt="${r.source_id}">${r.source_id}</span><span>${r.detail || ''}</span></li>`)}</ul>` });
}

function scopesCard(scopes, plan) {
  if (!scopes.length) return '';
  const funded = new Set((plan && plan.allocations || []).map(scopeId));
  return disclosure({ title: 'Case scopes', count: scopes.length, sub: 'Eligible placements and spend caps', body: html`<div class="table-wrap" style="margin:0 -24px" tabindex="0" role="region" aria-label="Case scopes table"><table class="data">
    <thead><tr><th scope="col">Scope</th><th scope="col">Placement</th><th scope="col">Eligible</th><th scope="col" class="num">Cap</th></tr></thead>
    <tbody>${scopes.map((s) => html`<tr class="${funded.has(s.scope_id) ? 'is-funded' : ''}"><td><span class="chip">${s.scope_id}</span></td>
      <td class="muted">${[s.region || s.country, s.audience, s.channel && fmt.human(s.channel), s.os && s.os !== 'any' ? s.os : '', s.language].filter(Boolean).join(' · ')}</td>
      <td>${yesNo(!!s.eligible)}</td>
      <td class="num">${fmt.money(s.max_spend_usd)}</td></tr>`)}</tbody></table></div>` });
}

function briefCard(brief) {
  if (!brief) return disclosure({ title: 'Campaign brief', body: missingNote('The campaign brief') });
  return disclosure({ title: 'Campaign brief', sub: [brief.brand, brief.title].filter(Boolean).join(' · '), body: brief.text ? html`<div class="prose">${raw(markdown(brief.text))}</div>` : emptyNote('The brief is empty.') });
}

function checksCard(ev) {
  if (!ev) return card({ id: 'checks', title: 'Evaluator', body: missingNote('The evaluation for this case') });
  const checks = Array.isArray(ev.checks) ? ev.checks : [];
  const groups = new Map();
  for (const c of checks) { const g = String(c.group || 'other').toLowerCase(); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(c); }
  const order = [...GROUP_ORDER.filter((g) => groups.has(g)), ...[...groups.keys()].filter((g) => !GROUP_ORDER.includes(g))];
  const rank = { fail: 0, warn: 1, pass: 2, skip: 3 };
  return card({ id: 'checks', title: 'Evaluator', count: checks.length, body: html`
    <div class="verdict-line">${verdictBadge(ev.verdict)}<span>${ev.reason || ''}</span></div>
    ${order.length ? html`<div class="cgroups">${order.map((g) => {
      const list = groups.get(g).slice().sort((a, b) => (rank[verdictKey(a.status)] ?? 3) - (rank[verdictKey(b.status)] ?? 3));
      const t = tally(list);
      const worst = t.fail ? 'fail' : t.warn ? 'warn' : t.applied ? 'pass' : 'skip';
      return html`<details class="cgroup" ${t.fail || t.warn ? raw('open') : ''}>
        <summary>${statusIcon(worst, worst === 'pass' ? 'All passed' : worst === 'skip' ? 'Not applicable' : STATUS_LABEL[worst])}<span class="cgroup__name">${fmt.human(g)}</span>
          <span class="cgroup__fig"><b>${fmt.int(t.pass)}/${fmt.int(t.applied)}</b> passed${t.skip ? ` · ${t.skip} n/a` : ''}</span>${raw(ICON.chev.replace('<svg', '<svg class="chev"'))}</summary>
        <ul class="check-list">${list.map((c) => html`<li>${statusIcon(c.status)}<div><span class="nm">${fmt.human(c.name)}</span>${c.msg ? html`<span class="msg">${c.msg}</span>` : ''}</div></li>`)}</ul>
      </details>`;
    })}</div>` : html`<div style="margin-top:16px">${emptyNote('No individual checks recorded.')}</div>`}` });
}

const STEP_TYPES = ['tool', 'llm', 'optimizer', 'validator', 'fallback'];
const TRACE_VISIBLE = 6;
function traceCard(trace) {
  if (!trace) return card({ id: 'trace', title: 'Agent trace', body: missingNote('The trace for this case') });
  const steps = Array.isArray(trace.steps) ? trace.steps : [];
  const llm = steps.filter((s) => s.type === 'llm');
  const tokens = sum(llm, (s) => (s.input_tokens || 0) + (s.output_tokens || 0));
  const latency = sum(llm, (s) => s.latency_ms);
  const typeCounts = STEP_TYPES.map((t) => [t, steps.filter((s) => s.type === t).length]).filter(([, n]) => n);
  const isEmptyIO = (v) => v == null || v === '' || v === '{}' || v === '[]';

  const timeline = steps.length ? html`<ol class="timeline">${steps.map((s, i) => {
    const t = STEP_TYPES.includes(s.type) ? s.type : 'other';
    const meta = [];
    if (s.provider || s.model) meta.push(html`<span>model <b class="mono">${[s.provider, s.model].filter(Boolean).join(' / ')}</b></span>`);
    if (isNum(s.input_tokens) || isNum(s.output_tokens)) meta.push(html`<span>tokens <b class="tnum">${fmt.int(s.input_tokens)} in · ${fmt.int(s.output_tokens)} out</b></span>`);
    if (isNum(s.latency_ms)) meta.push(html`<span>latency <b class="tnum">${fmt.ms(s.latency_ms)}</b></span>`);
    if (s.cache_hit === true) meta.push(html`<span class="tag">cache hit</span>`);
    else if (s.cache_hit === false && t === 'llm') meta.push(html`<span class="tag">live call</span>`);
    return html`<li class="step step--${t}${i >= TRACE_VISIBLE ? ' step--extra' : ''}" ${i >= TRACE_VISIBLE ? raw('hidden') : ''}>
      <span class="step__dot" aria-hidden="true">${raw(ICON.step[t])}</span>
      <div class="step__body">
        <div class="step__title"><span class="sr-only">Step ${i + 1}, ${t}:</span><span class="step__name">${s.name || DASH}</span><span class="step__type" aria-hidden="true">${t === 'llm' ? 'LLM' : t === 'other' ? s.type || 'step' : t}</span></div>
        ${meta.length ? html`<div class="step__meta">${meta}</div>` : ''}
        ${!isEmptyIO(s.input_summary) ? html`<div class="io"><span class="k">in</span>${s.input_summary}</div>` : ''}
        ${!isEmptyIO(s.output_summary) ? html`<div class="io"><span class="k">out</span>${s.output_summary}</div>` : ''}
        ${chips(s.source_ids, 6)}
      </div>
    </li>`;
  })}</ol>
  ${steps.length > TRACE_VISIBLE ? html`<div class="trace-more"><button type="button" class="btn btn--sm" data-trace-more aria-expanded="false" data-show-label="Show all ${steps.length} steps">Show all ${steps.length} steps</button></div>` : ''}` : emptyNote('The trace has no steps.');

  const applied = trace.overrides_applied;
  const dropped = Array.isArray(trace.overrides_dropped) ? trace.overrides_dropped : [];
  const issues = Array.isArray(trace.validator_issues) ? trace.validator_issues : [];
  const valueOf = (v) => (v != null && typeof v === 'object') ? html`<pre class="json">${JSON.stringify(v, null, 2)}</pre>` : String(v);
  const appliedEntries = applied && typeof applied === 'object' ? Object.entries(applied).filter(([, v]) => !(v == null || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length))) : [];
  const flags = (o) => o && typeof o === 'object' && Object.keys(o).length ? html`<div class="chips">${Object.entries(o).map(([k, v]) => {
    const on = Array.isArray(v) ? v.length > 0 : !!v;
    return html`<span class="tag${on ? ' tag--on' : ''}">${fmt.human(k)}: ${Array.isArray(v) ? (v.length ? v.join(', ') : 'none') : on ? 'yes' : 'no'}</span>`;
  })}</div>` : html`<span class="muted">${DASH}</span>`;

  const extras = html`<div class="trace-extras">
    <div><h3 class="sub-h">Overrides applied</h3>${appliedEntries.length ? html`<dl class="kv">${appliedEntries.map(([k, v]) => html`<dt>${k}</dt><dd>${valueOf(v)}</dd>`)}</dl>` : html`<p class="empty-line">None applied.</p>`}</div>
    <div><h3 class="sub-h">Overrides dropped</h3>${dropped.length ? html`<ul class="check-list">${dropped.map((x) => html`<li>${statusIcon('skip', 'Dropped')}<div>${typeof x === 'object' ? html`${x.reason ? html`<span class="nm">${x.reason}</span>` : ''}<pre class="json" style="margin-top:4px">${JSON.stringify(x, null, 2)}</pre>` : String(x)}</div></li>`)}</ul>` : html`<p class="empty-line">None dropped.</p>`}</div>
    <div><h3 class="sub-h">Required outputs</h3>${flags(trace.required_outputs)}</div>
    <div><h3 class="sub-h">Interpret needs</h3>${flags(trace.interpret_needs)}</div>
    <div class="full"><h3 class="sub-h">Validator issues</h3>${issues.length ? html`<ul class="check-list">${issues.map((x) => html`<li>${statusIcon('fail', 'Issue')}<div class="msg">${typeof x === 'object' ? JSON.stringify(x) : String(x)}</div></li>`)}</ul>` : html`<p class="empty-line">${statusIcon('pass', 'No issues')}No validator issues.</p>`}</div>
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
  return html`<ul class="alloc-list">${list.map((a) => { const d = Array.isArray(other) && !otherKeys.has(allocKey(a)); return html`<li class="${d ? 'is-diff' : ''}"><span>${a.ad_variant_id}</span><span>${scopeId(a)}</span><span class="amt">${fmt.money(a.allocation_usd)}</span>${d ? html`<span class="sr-only"> (differs)</span>` : ''}</li>`; })}</ul>`;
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

  const hero = () => {
    if (!Array.isArray(rows)) return html`<section class="card hero s-12" aria-labelledby="sh-h"><h2 class="hero__label" id="sh-h">Worked samples</h2>${missingNote('Sample comparison')}</section>`;
    const n = rows.length, ok = rows.filter((r) => r.allocation_match).length;
    const uOk = rows.filter((r) => Number(r.expected_unallocated) === Number(r.got_unallocated)).length;
    const label = `${ok} of ${n} sample allocations exact, ${n - ok} differ`;
    return html`<section class="card hero s-12" aria-labelledby="sh-h">
      <div><h2 class="hero__label" id="sh-h">Worked samples</h2>
      <p class="hero__fig"><span>${fmt.int(ok)}/${fmt.int(n)}</span> <span>allocations exact</span></p></div>
      <p class="hero__sub">Expected vs produced allocations for every worked sample · unallocated budget matches in <b>${fmt.int(uOk)}/${fmt.int(n)}</b></p>
      <div class="hero__foot">${segBar([{ value: ok, cls: 'seg-pass', tip: tt('Exact', [[fmt.int(ok), 'samples'], [fmt.share(ok, n), 'of samples']]) }, { value: n - ok, cls: 'seg-fail', tip: tt('Differs', [[fmt.int(n - ok), 'samples'], [fmt.share(n - ok, n), 'of samples']]) }], label, { focusable: true })}
        <ul class="legend"><li>${statusIcon('pass', 'Exact')}Exact <b>${fmt.int(ok)}</b></li><li>${statusIcon('fail', 'Differs')}Differs <b>${fmt.int(n - ok)}</b></li></ul></div>
    </section>`;
  };

  const render = () => {
    const only = state.samples.onlyMismatch;
    const list = Array.isArray(rows) ? rows.filter((r) => !only || !r.allocation_match).sort((a, b) => caseNum(a.case_id) - caseNum(b.case_id)) : [];
    return html`
      <div class="page-head"><div class="page-head__title"><h1>Samples</h1>
        <p class="page-head__sub">The run scored against the reference sample output.</p></div></div>
      ${missingBanner(data && data.missing)}
      <div class="grid">${hero()}</div>
      <div class="section">
        <h2 class="sub-h" style="font-size:16px;color:var(--ink);margin-bottom:16px">Sample scoring</h2>
        ${scoring == null ? missingNote('Sample scoring') : !scoring.length ? emptyNote('No sample measures.') : html`<div class="tiles tiles--3 tiles--align">${scoring.map((m) => tile({ label: m.measure, value: sampleValue(m), sub: m.detail || ' ' }))}</div>`}
      </div>
      <div class="grid">${card({ id: 'samples', cls: 's-12', title: 'Allocations: expected vs got', count: Array.isArray(rows) ? list.length : null, flush: true,
        tools: Array.isArray(rows) ? html`<div class="seg" role="group" aria-label="Rows to show"><button type="button" data-only="0" aria-pressed="${!only}">All</button><button type="button" data-only="1" aria-pressed="${only}">Mismatches only</button></div>` : '',
        body: rows == null ? html`<div class="card__body">${missingNote('Sample comparison')}</div>` : !list.length ? html`<div class="card__body">${emptyNote(only ? 'Every sample matches exactly.' : 'No sample rows.')}</div>` : html`
          <div class="table-wrap" tabindex="0" role="region" aria-label="Samples table"><table class="data">
            <thead><tr><th scope="col">Case</th><th scope="col">Match</th><th scope="col">Expected allocations</th><th scope="col">Got allocations</th><th scope="col" class="num">Unallocated</th></tr></thead>
            <tbody>${list.map((r) => {
              const exp = normAllocs(r.expected_allocations), got = normAllocs(r.got_allocations);
              const uMatch = Number(r.expected_unallocated) === Number(r.got_unallocated);
              return html`<tr>
                <td><a class="mono" href="#/case/${encodeURIComponent(r.case_id)}">${r.case_id}</a></td>
                <td>${r.allocation_match ? html`<span class="match t-pass">${statusIcon('pass', 'Match')}Exact</span>` : html`<span class="match t-fail">${statusIcon('fail', 'Mismatch')}Differs</span>`}</td>
                <td>${allocList(exp, null)}</td><td>${allocList(got, exp)}</td>
                <td class="num">${uMatch ? fmt.money(Number(r.got_unallocated)) : html`<span class="diff">${fmt.money(Number(r.got_unallocated))}</span><span class="sub-num">expected ${fmt.money(Number(r.expected_unallocated))}</span>`}</td>
              </tr>`;
            })}</tbody></table></div>`,
        foot: Array.isArray(rows) && list.length ? 'Highlighted values differ from the expected sample output.' : '' })}</div>`;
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
    const applied = (r) => (r.pass || 0) + (r.warn || 0) + (r.fail || 0);
    const chart = html`${order.map((g) => {
      const list = groups.get(g);
      const gp = sum(list, (r) => r.pass), ga = sum(list, applied);
      return html`<div class="rates-group"><span>${fmt.human(g)} · ${plural(list.length, 'check')}</span><span class="tnum">${fmt.share(gp, ga)} pass where applied</span></div>
      <ul class="rates" aria-label="${fmt.human(g)} checks">${list.map((r) => {
        const a = applied(r);
        const name = fmt.human(r.name);
        const label = `${name}: ${fmt.int(r.pass)} pass, ${fmt.int(r.warn)} warn, ${fmt.int(r.fail)} fail of ${fmt.int(a)} applied; ${fmt.int(r.skip)} not applicable`;
        const tip = tt(name, [[fmt.share(r.pass || 0, a), 'pass where applied'], [fmt.int(r.pass), 'pass'], [fmt.int(r.warn), 'warn'], [fmt.int(r.fail), 'fail'], [fmt.int(r.skip), 'not applicable']]);
        return html`<li class="rate">
          <span class="rate__name">${name}</span>
          ${a ? html`<div class="segbar" role="img" aria-label="${label}" tabindex="0" data-tt="${tip}">${['pass', 'warn', 'fail'].filter((k) => r[k] > 0).map((k) => html`<i class="seg-${k}" style="flex:${r[k]} 1 0"></i>`)}</div>` : html`<div class="segbar segbar--empty" role="img" aria-label="${name}: not applicable to any case" tabindex="0" data-tt="${tip}"></div>`}
          <span class="rate__share">${a ? fmt.share(r.pass || 0, a) : 'n/a'}</span>
          <span class="rate__counts">${r.warn ? html`<b class="t-warn">${fmt.int(r.warn)} warn</b> · ` : ''}${r.fail ? html`<b class="t-fail">${fmt.int(r.fail)} fail</b> · ` : ''}${fmt.int(a)} applied${r.skip ? ` · ${fmt.int(r.skip)} skipped` : ''}</span>
        </li>`;
      })}</ul>`;
    })}
    <div class="card__foot"><ul class="legend"><li>${statusIcon('pass', 'Pass')}Pass</li><li>${statusIcon('warn', 'Warn')}Warn</li><li>${statusIcon('fail', 'Fail')}Fail</li><li>Skipped = the check does not apply to the case</li></ul></div>`;
    const table = html`<div class="table-wrap" tabindex="0" role="region" aria-label="Check pass rates table"><table class="data">
      <thead><tr><th scope="col">Check</th><th scope="col" class="num">Pass</th><th scope="col" class="num">Warn</th><th scope="col" class="num">Fail</th><th scope="col" class="num">Skipped</th><th scope="col" class="num">Pass rate</th></tr></thead>
      ${order.map((g) => html`<tbody><tr class="group-row"><th scope="rowgroup" colspan="6">${fmt.human(g)}</th></tr>
        ${groups.get(g).map((r) => html`<tr><th scope="row">${fmt.human(r.name)}</th>
          <td class="num">${fmt.int(r.pass)}</td><td class="num ${r.warn ? 't-warn' : 'muted'}">${fmt.int(r.warn)}</td>
          <td class="num ${r.fail ? 't-fail' : 'muted'}">${fmt.int(r.fail)}</td><td class="num muted">${fmt.int(r.skip)}</td>
          <td class="num">${applied(r) ? fmt.share(r.pass || 0, applied(r)) : 'n/a'}</td></tr>`)}</tbody>`)}
    </table></div>`;
    ratesBody = chartFrame('rates', chart, table);
  }

  let usageTiles = '', perModel = '', byTask = '';
  if (u) {
    usageTiles = html`<div class="tiles tiles--3 tiles--align">
      ${tile({ label: 'Requests', value: fmt.int(u.requests), sub: `${fmt.int(u.calls)} model calls` })}
      ${tile({ label: 'Model calls', value: fmt.int(u.calls), sub: `${fmt.int(u.live_calls)} live · ${fmt.int(u.cache_hits)} cache hits · ${fmt.int(u.failed_calls)} failed` })}
      ${tile({ label: 'Tokens', value: fmt.compact(u.total_tokens), sub: `${fmt.int(u.input_tokens)} in · ${fmt.int(u.output_tokens)} out` })}
      ${tile({ label: 'Tokens per request', value: fmt.int(u.avg_tokens_per_request), sub: 'Average over all requests' })}
      ${tile({ label: 'Actual cost', value: fmt.money(u.actual_cost_usd), sub: 'Free-tier keys' })}
      ${tile({ label: 'List-price cost', value: fmt.money(u.list_cost_usd), sub: `${fmt.money(u.list_cost_per_request_usd, 4)} per request` })}
    </div>`;
    const models = Array.isArray(u.per_model) ? [...u.per_model].sort((a, b) => (b.calls || 0) - (a.calls || 0)) : [];
    perModel = card({ id: 'per-model', cls: 's-12', title: 'Per model', flush: true, body: models.length ? modelTable(models, u) : html`<div class="card__body">${emptyNote('No model calls recorded.')}</div>` });
    const tasks = Array.isArray(u.by_task) ? [...u.by_task].sort((a, b) => (b.input_tokens || 0) + (b.output_tokens || 0) - (a.input_tokens || 0) - (a.output_tokens || 0)) : [];
    const ttot = (t) => (t.input_tokens || 0) + (t.output_tokens || 0);
    const tmax = Math.max(...tasks.map(ttot), 1);
    byTask = card({ id: 'by-task', cls: 's-12', title: 'By task', flush: true, body: tasks.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="Usage per task"><table class="data usage-table">
      <colgroup><col class="u-name"><col class="u-calls"><col class="u-in"><col class="u-out"><col class="u-bar"><col class="u-last"></colgroup>
      <thead><tr><th scope="col">Task</th><th scope="col" class="num">Calls</th><th scope="col" class="num">Input tokens</th><th scope="col" class="num">Output tokens</th><th scope="col">Share of tokens</th><th scope="col" class="num">Tokens per call</th></tr></thead>
      <tbody>${tasks.map((t) => html`<tr><th scope="row"><span class="mono">${t.task}</span></th><td class="num">${fmt.int(t.calls)}</td><td class="num">${fmt.int(t.input_tokens)}</td><td class="num">${fmt.int(t.output_tokens)}</td>
        <td><div class="cell-bar"><span class="bar1" role="img" aria-label="${fmt.share(ttot(t), u.total_tokens)} of tokens" data-tt="${tt(t.task, [[fmt.int(ttot(t)), 'tokens'], [fmt.share(ttot(t), u.total_tokens), 'of all tokens']])}"><i style="width:${((100 * ttot(t)) / tmax).toFixed(2)}%"></i></span><span class="val">${fmt.share(ttot(t), u.total_tokens)}</span></div></td>
        <td class="num">${t.calls ? fmt.int(ttot(t) / t.calls) : DASH}</td></tr>`)}</tbody></table></div>` : html`<div class="card__body">${emptyNote('No per-task breakdown.')}</div>` });
  }

  ctx.main.innerHTML = String(html`
    <div class="page-head"><div class="page-head__title"><h1>Evaluation</h1>
      <p class="page-head__sub">${c ? html`<b>${fmt.int(c.PASS)}</b> pass · <b>${fmt.int(c.WARN)}</b> warn · <b>${fmt.int(c.FAIL)}</b> fail over ${fmt.int(c.cases)} cases · ` : ''}<a href="#/cases?verdict=WARN">View warnings</a> · <a href="#/cases?verdict=FAIL">View failures</a></p></div></div>
    ${missingBanner(s.missing)}
    ${s.usage_note ? html`<div class="note banner">${raw(ICON.info)}<span>${s.usage_note}</span></div>` : ''}
    <div class="grid">${card({ id: 'rates', cls: 's-12', title: 'Check pass rates', sub: 'Every check the evaluator runs, grouped by evidence, reasoning and decision', flush: true, tools: rates && rates.length ? tableToggle('rates', 'check pass rates') : '', body: ratesBody })}</div>
    <div class="section">
      <h2 style="margin-bottom:${u && u.run_id ? '4px' : '16px'}">Usage and cost</h2>
      ${u && u.run_id ? html`<p class="card__sub" style="margin:0 0 16px">Usage ledger for run <span class="mono">${u.run_id}</span></p>` : ''}
      ${u ? usageTiles : missingNote('The usage report')}
    </div>
    ${u ? html`<div class="grid">${perModel}${byTask}</div>` : ''}`);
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

// Table toggles (chart <-> table twin); state survives re-renders within the session.
document.addEventListener('click', (e) => {
  const b = e.target.closest && e.target.closest('[data-table-toggle]');
  if (!b) return;
  const key = b.dataset.tableToggle;
  const on = !state.tables.has(key);
  if (on) state.tables.add(key); else state.tables.delete(key);
  $$('[data-table-toggle]').filter((x) => x.dataset.tableToggle === key).forEach((x) => x.setAttribute('aria-pressed', String(on)));
  $$('[data-cf]').filter((f) => f.dataset.cf === key).forEach((f) => {
    const [chart, table] = f.children;
    chart.hidden = on;
    table.hidden = !on;
  });
  hideTip();
});

window.addEventListener('hashchange', () => {
  // Views attach listeners to #main, so replace it to drop them.
  const old = $('#main');
  const fresh = old.cloneNode(false);
  old.replaceWith(fresh);
  router();
});

if (!location.hash) history.replaceState(null, '', `${location.pathname}${location.search}#/overview`);
initTooltips();
initTheme();
router();
loadChrome();
