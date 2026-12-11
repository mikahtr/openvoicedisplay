// SPDX-License-Identifier: AGPL-3.0-only
/* Visual card: pure render helpers per pattern (patterns of display_catalog.json).
   Every renderer returns an HTML string for the panel `.pnl`; no DOM access, so all of it runs under node --test.
   Data keys: a = {title, subtitle, pattern: {type, …}}. */

import { esc, t, locale, tokens, FONT, timeHelpers } from '../base.js';


/** Series colours of the share donut (first = rain blue). */
export const COLORS = [tokens.rain, '#7ed99b', '#fdd93c', '#ff9f5a', '#b18cff', '#f28fd0', '#d4d4d4', '#5ad1c4'];

/**
 * Number in the card's locale (max. `digits` decimals, default 1); non-numbers are escaped text.
 * @param {*} v
 * @param {number} [digits]
 * @param {string} [lang]
 * @returns {string}
 */
export const formatNumber = (v, digits, lang) => (typeof v === 'number'
  ? v.toLocaleString(locale(lang), { maximumFractionDigits: digits == null ? 1 : digits }) : esc(v));

/* unit words of the display language (texts `visual.unit.*`, alternatives for a RegExp) → short forms */
const UNIT_WORDS = [['dollar', '$'], ['euro', '€'], ['percent', '%'], ['bn', 'bn'], ['mn', 'mn'], ['k', 'k'], ['degree', '°']];

/**
 * Number with a short unit for chart labels: 126000 + "US-Dollar" → "126 Tsd. $" (de),
 * "126 k $" (en). Numbers ≥ 10,000 get Tsd./Mio./Mrd. unless the unit already is such a magnitude.
 * @param {*} v
 * @param {string} [unit]
 * @param {string} [lang]
 * @returns {string} HTML-escaped
 */
export function withUnit(v, unit, lang) {
  const short = { bn: t('visual.bn', null, lang), mn: t('visual.mn', null, lang), k: t('visual.k', null, lang) };
  let u = String(unit || '');
  for (const [key, s] of UNIT_WORDS) u = u.replace(new RegExp(t('visual.unit.' + key, null, lang), 'gi'), short[s] || s);
  u = u.trim();
  const scaled = Object.values(short).some(m => (' ' + u + ' ').includes(' ' + m + ' '));
  let f = '';
  if (typeof v === 'number' && !scaled) {
    [[1e9, 1e9, short.bn], [1e6, 1e6, short.mn], [1e4, 1e3, short.k]].some(([from, div, name]) => Math.abs(v) >= from && (v /= div, f = name));
  }
  return [formatNumber(v, f && Math.abs(v) < 10 ? 2 : 1, lang), f, esc(u)].filter(Boolean).join(' ').replace(' °', '°');
}

/** Title + subtitle block. */
export const header = a => '<div class="kopf"><div class="t">' + esc(a.title || '') + '</div>'
  + (a.subtitle ? '<div class="u">' + esc(a.subtitle) + '</div>' : '') + '</div>';

/** Chip row (empty list → ''). */
export const chips = l => (l && l.length ? '<div class="chips">' + l.map(x => '<span>' + esc(x) + '</span>').join('') + '</div>' : '');

/**
 * Fact tiles: at most 6, sorted by length so similar ones pair up; with an odd count in 2 columns the longest spans
 * the full width at the bottom.
 * @param {{label?: string, value?: string}[]} facts
 * @param {number} columns
 * @returns {string}
 */
export function factTiles(facts, columns) {
  const f = (facts || []).filter(x => x && (x.value || x.label)).slice(0, 6)
    .map(x => ({ k: x.label, v: x.value, n: String(x.value || '').length + String(x.label || '').length * 0.4 }));
  let wide = null;
  if (columns === 2 && f.length % 2) { f.sort((a, b) => b.n - a.n); wide = f.shift(); }
  if (columns === 2) f.sort((a, b) => b.n - a.n);
  const html = x => '<div class="f' + (x === wide ? ' breit' : '') + '"><div class="k">' + esc(x.k) + '</div><div class="v">' + esc(x.v) + '</div></div>';
  return '<div class="fk">' + f.map(html).join('') + (wide ? html(wide) : '') + '</div>';
}

/**
 * Which table columns are numeric (right-aligned): at least one value and all non-empty values look like numbers.
 * @param {Array<Array<*>>} rows
 * @param {number} n column count
 * @returns {boolean[]}
 */
export function numericColumns(rows, n) {
  const isN = v => /^[\d\s.,%:+–-]+$/.test(String(v).trim()), blank = v => v == null || String(v).trim() === '';
  return Array.from({ length: n }, (_, i) => rows.length > 0 && rows.some(r => !blank(r[i])) && rows.every(r => blank(r[i]) || isN(r[i])));
}

/**
 * Photo credit text: own image source, else "<author>, <licence>" from Commons extmetadata, else "Wikimedia Commons".
 * @param {{source?: string, artist?: string, license?: string}} p
 * @param {string} [lang]
 * @returns {string} plain text (escape before use)
 */
export function photoCredit(p, lang) {
  const credit = p.source || [p.artist, p.license].filter(Boolean).join(', ') || t('visual.photoDefault', null, lang);
  return t('visual.photo', { credit }, lang);
}

const SLOT = '\u0001';
const link = (url, text) => (/^https:\/\//.test(url || '')
  ? '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(text) + '</a>' : esc(text));

/**
 * Photo credit as HTML: like photoCredit, with the licence and the source page of a Commons photo as links.
 * @param {{source?: string, artist?: string, license?: string, licenseUrl?: string, sourceUrl?: string}} p
 */
export function photoCreditHtml(p, lang) {
  if (p.source || !(p.artist || p.license)) return esc(photoCredit(p, lang));
  const inner = [esc(p.artist || ''), p.license ? link(p.licenseUrl, p.license) : '',
    p.sourceUrl ? link(p.sourceUrl, t('visual.photoSource', null, lang)) : ''].filter(Boolean).join(', ');
  return t('visual.photo', { credit: SLOT }, lang).split(SLOT).map(esc).join(inner);
}

/**
 * Photo in its real aspect ratio (clamped 0.7–1.5) inside maxW × maxH, with the credit pill.
 * @param {{src: string, w: number, h: number}} p photo with credit fields (see photoCredit)
 */
export function photoHtml(p, maxW, maxH, lang) {
  const r = Math.min(1.5, Math.max(0.7, p.w / p.h)), s = Math.min(maxW / r, maxH);
  return '<div class="foto" style="width:' + Math.round(s * r) + 'px;height:' + Math.round(s) + 'px"><img src="' + esc(p.src)
    + '" style="width:100%;height:100%" alt=""><div class="cr">' + photoCreditHtml(p, lang) + '</div></div>';
}

/**
 * Photo candidates: drop SVG graphics and coat-of-arms/flag/logo/locator-map files (only real photos).
 * @param {string[]} files Commons file names
 */
export const photoFiles = files => files.filter(d => !/\.svg$/i.test(d) && !/wappen|coat.of.arms|flag|flagge|logo|locator|lagekarte|karte|map/i.test(d));

/**
 * Best photo: aspect ratio closest to the frame next to the facts (≈ 0.9); candidates are in priority order
 * (Wikidata main image first), each later one pays 0.08 so the main image wins at nearly equal ratio.
 * @param {{w: number, h: number}[]} cands
 */
export function pickPhoto(cands) {
  const scored = cands.map((k, i) => ({ k, s: Math.abs(Math.log(k.w / k.h / 0.9)) + i * 0.08 }));
  scored.sort((a, b) => a.s - b.s);
  return scored.length ? scored[0].k : null;
}

/**
 * Plain text of a Commons extmetadata value (Artist is HTML: links, spans).
 * @param {string} [html]
 */
export const plainText = html => String(html || '').replace(/<[^>]*>/g, ' ')
  .replace(/&(amp|lt|gt|quot|#39|nbsp);/g, (m, e) => ({ amp: '&', lt: '<', gt: '>', quot: '"', '#39': "'", nbsp: ' ' }[e]))
  .replace(/\s+/g, ' ').trim();

/** Patterns that show the photo (top-level `photo` = Wikipedia title, `image` = own photo); the others have no room. */
/**
 * Value labels of a line chart that never touch the line or each other. Per point the candidates (above, below; centred,
 * ending or starting at the point) are tried in order and the first that stays inside [0, W] x [yMin, yMax] and clear of the
 * polyline is taken, else the one overlapping least. First, last, minimum and maximum are always kept; other labels are
 * dropped when no candidate is free of the labels already placed.
 * @param {{x: number, y: number}[]} pts pixel positions of the points
 * @param {number[]} widths label widths in px
 * @param {{W: number, yMin: number, yMax: number}} area
 * @returns {({x: number, y: number, anchor: string}|null)[]} text position per point (null = no label)
 */
export function placeLabels(pts, widths, area) {
  const A = 22, D = 7, GAP = 4, n = pts.length;   /* font ascent / descent, clearance to the line */
  const line = [];
  for (let i = 0; i < n - 1; i++) {
    const len = Math.hypot(pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y), k = Math.max(1, Math.ceil(len / 3));
    for (let j = 0; j <= k; j++) line.push({ x: pts[i].x + (pts[i + 1].x - pts[i].x) * j / k, y: pts[i].y + (pts[i + 1].y - pts[i].y) * j / k });
  }
  const hit = (b, q, m) => q.x > b.l - m && q.x < b.r + m && q.y > b.t - m && q.y < b.b + m;
  const overlap = (a, b) => Math.max(0, Math.min(a.r, b.r) - Math.max(a.l, b.l)) * Math.max(0, Math.min(a.b, b.b) - Math.max(a.t, b.t));
  const ys = pts.map(p => p.y), top = Math.min.apply(null, ys), bot = Math.max.apply(null, ys);
  const must = pts.map((p, i) => i === 0 || i === n - 1 || p.y === top || p.y === bot);
  const placed = [], out = pts.map(() => null);
  const candidates = i => {
    const p = pts[i], w = widths[i], res = [];
    for (const below of [false, true]) for (const anchor of ['middle', 'end', 'start']) {
      const l = anchor === 'middle' ? p.x - w / 2 : anchor === 'end' ? p.x + 6 - w : p.x - 6, y = below ? p.y + 14 + A : p.y - 14 - D;
      const shift = Math.min(area.W - w, Math.max(0, l)) - l;   /* keep inside the chart area */
      const b = { l: l + shift, r: l + shift + w, t: y - A, b: y + D };
      res.push({ b, y, anchor, x: anchor === 'middle' ? p.x + shift : anchor === 'end' ? p.x + 6 + shift : p.x - 6 + shift, inside: b.t >= area.yMin && b.b <= area.yMax });
    }
    return res;
  };
  const order = [...pts.keys()].sort((a, b) => must[b] - must[a] || a - b);
  for (const i of order) {
    let best = null, bestCost = Infinity;
    for (const c of candidates(i)) {
      const onLine = line.reduce((k, q) => k + (hit(c.b, q, GAP) ? 1 : 0), 0), cross = placed.reduce((k, q) => k + overlap(c.b, q), 0);
      const cost = (c.inside ? 0 : 1e6) + onLine * 100 + cross;
      if (cost < bestCost) { best = c; bestCost = cost; }
      if (cost === 0) break;
    }
    if (!best || (!must[i] && bestCost > 0)) continue;
    placed.push(best.b); out[i] = { x: best.x, y: best.y, anchor: best.anchor };
  }
  return out;
}

export const PHOTO_PATTERNS = ['profile', 'term', 'suggestion', 'figure', 'timeline', 'steps', 'quote'];
/* patterns that place the photo in their own layout; the others get it left of header + content (.sb like profile) */
const OWN_PHOTO = ['profile', 'term', 'suggestion'];

/* Render functions per pattern: (m = pattern data, a = display data, c = {hass, photo, lang}) → HTML. */
export const PATTERNS = {
  calculation: (m, a) => header(a) + '<div class="calc"><div><div class="expr">' + esc(m.expression) + '</div><div class="result num">= ' + esc(m.result)
    + (m.unit ? '<small>' + esc(m.unit) + '</small>' : '') + '</div>'
    + (m.steps && m.steps.length ? '<div class="steps">' + m.steps.map(w => '<span>' + esc(w) + '</span>').join('') + '</div>' : '') + '</div></div>',
  figure: (m, a) => header(a) + '<div class="kz"><div class="z num">' + esc(m.value) + (m.unit ? '<small>' + esc(m.unit) + '</small>' : '') + '</div>'
    + (m.context && m.context.length ? '<div class="eo">' + m.context.map(e => '<span>' + esc(e) + '</span>').join('') + '</div>' : '') + '</div>',
  ranking: (m, a, c) => {
    const e = (m.entries || []).slice(0, 7), max = Math.max.apply(null, e.map(x => Number(x.value) || 0)) || 1;
    return header(a) + '<div class="rl">' + e.map((x, i) => '<div class="z"><span class="n num">' + (i + 1) + '</span><span class="t">' + esc(x.text)
      + '</span><span class="bar"><i style="width:' + ((Number(x.value) || 0) / max * 100).toFixed(1) + '%"></i></span><span class="w num">'
      + (x.label ? esc(x.label) : withUnit(x.value, m.unit, c.lang)) + '</span></div>').join('') + '</div>';
  },
  trend: (m, a, c) => {
    const p = m.points || []; if (p.length < 2) return header(a);
    const W = 1068, H = 390, top = 56, base = 320, padX = 56, ys = p.map(q => q.y);
    let lo = Math.min.apply(null, ys), hi = Math.max.apply(null, ys); const pad = (hi - lo) * 0.25 || Math.abs(hi) * 0.1 || 1; lo -= pad; hi += pad * 0.4;
    const x = i => padX + i * (W - 2 * padX) / (p.length - 1), y = v => base - (v - lo) / (hi - lo) * (base - top);
    const path = p.map((q, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(q.y).toFixed(1)).join(' ');
    const labels = p.map(q => withUnit(q.y, m.unit, c.lang));
    const pos = placeLabels(p.map((q, i) => ({ x: x(i), y: y(q.y) })), labels.map(l => l.length * 15), { W, yMin: 26, yMax: base - 4 });
    let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="display:block;width:100%;height:auto;overflow:visible"><defs><linearGradient id="vl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".22"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient></defs>'
      + '<line x1="0" x2="' + W + '" y1="' + base + '" y2="' + base + '" stroke="rgba(255,255,255,.25)"/><path d="' + path + ' L ' + x(p.length - 1) + ' ' + base + ' L ' + x(0) + ' ' + base + ' Z" fill="url(#vl)"/>'
      + '<path d="' + path + '" fill="none" stroke="#fff" stroke-width="3.5" stroke-linejoin="round" stroke-linecap="round"/>';
    p.forEach((q, i) => {
      const L = pos[i];
      s += '<circle cx="' + x(i) + '" cy="' + y(q.y) + '" r="7" fill="#fff"/>' + (L ? '<text x="' + L.x.toFixed(1) + '" y="' + L.y.toFixed(1) + '" text-anchor="' + L.anchor + '" fill="#fff" font-size="27" font-weight="400" font-family="' + FONT + '">' + labels[i] + '</text>' : '')
        + '<text x="' + x(i) + '" y="' + (base + 44) + '" text-anchor="middle" fill="' + tokens.fg2 + '" font-size="25" font-family="' + FONT + '">' + esc(q.x) + '</text>';
    });
    return header(a) + s + '</svg>';
  },
  share: (m, a, c) => {
    const e = (m.entries || []).slice(0, 8), sum = e.reduce((s, x) => s + (Number(x.value) || 0), 0) || 1, R = 150, r0 = 94, cx = 170;
    let ang = -Math.PI / 2, svg = '<svg width="340" height="340" viewBox="0 0 340 340" style="flex:none">';
    e.forEach((x, i) => {
      const v = (Number(x.value) || 0) / sum * 2 * Math.PI, a1 = ang, a2 = ang + Math.max(0.001, v - 0.02); ang += v;
      const big = a2 - a1 > Math.PI ? 1 : 0, P2 = (r, w) => (cx + r * Math.cos(w)).toFixed(1) + ' ' + (cx + r * Math.sin(w)).toFixed(1);
      svg += '<path d="M' + P2(R, a1) + ' A' + R + ' ' + R + ' 0 ' + big + ' 1 ' + P2(R, a2) + ' L' + P2(r0, a2) + ' A' + r0 + ' ' + r0 + ' 0 ' + big + ' 0 ' + P2(r0, a1) + ' Z" fill="' + COLORS[i % COLORS.length] + '"/>';
    });
    return header(a) + '<div class="an">' + svg + '</svg><div class="lg">' + e.map((x, i) => '<div><i style="background:' + COLORS[i % COLORS.length] + '"></i><span>'
      + esc(x.text) + '</span><b class="num">' + formatNumber(x.value, null, c.lang) + ' %</b></div>').join('') + '</div></div>';
  },
  comparison: (m, a) => {
    const rows = (m.rows || []).slice(0, 6); let cols = m.columns || []; const n = rows.length ? (rows[0].values || []).length : cols.length;
    if (cols.length === n + 1) cols = cols.slice(1);
    let h = '<div class="vg" style="grid-template-columns: 250px repeat(' + n + ', 1fr)"><div class="h"></div>' + cols.map(s => '<div class="h">' + esc(s) + '</div>').join('');
    rows.forEach(r => { h += '<div class="m">' + esc(r.label) + '</div>' + (r.values || []).map(v => '<div class="v">' + esc(v) + '</div>').join(''); });
    return header(a) + h + '</div>';
  },
  steps: (m, a) => {
    const e = (m.steps || []).slice(0, 8);
    return header(a) + '<div class="sr" style="grid-template-columns:' + (e.length > 4 ? '1fr 1fr' : '1fr') + '">' + e.map((x, i) => '<div class="s"><b>' + (i + 1) + '</b><span>' + esc(x) + '</span></div>').join('') + '</div>';
  },
  table: (m, a) => {
    const rows = (m.rows || []).slice(0, 7), head = m.header || [], n = Math.max(head.length, ...rows.map(r => r.length)), num = numericColumns(rows, n);
    return header(a) + '<table class="tb"><tr>' + head.map((k, i) => '<th class="' + (num[i] ? 'r' : '') + '">' + esc(k) + '</th>').join('') + '</tr>'
      + rows.map(r => '<tr>' + Array.from({ length: n }, (_, i) => r[i]).map((v, i) => '<td class="' + (num[i] ? 'r num' : '') + '">'
        + (String(v == null ? '' : v).trim() ? esc(v) : '<span style="color:' + tokens.fg2 + '">–</span>') + '</td>').join('') + '</tr>').join('') + '</table>';
  },
  timeline: (m, a) => header(a) + '<div class="zl">' + (m.events || []).slice(0, 7).map(e => '<div class="e"><span class="w num">' + esc(e.when)
    + '</span><span class="d"><i></i></span><span class="t">' + esc(e.text) + '</span></div>').join('') + '</div>',
  countdown: (m, a, c) => {
    const z = timeHelpers(c.hass, c.lang), today = new Date(z.dayKey(c.now || new Date()) + 'T12:00:00Z'), target = new Date(String(m.date).slice(0, 10) + 'T12:00:00Z');
    const days = Math.round((target - today) / 864e5), weeks = Math.ceil(Math.max(0, days) / 7);
    const fd = new Intl.DateTimeFormat(locale(c.lang), { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
    return header({ title: a.title }) + '<div class="cd"><div class="z num">' + (isNaN(days) ? '–' : formatNumber(days, 0, c.lang)) + '<small>'
      + esc(t(days === 1 ? 'visual.day' : 'visual.days', null, c.lang)) + '</small></div><div><div class="a">' + esc(m.occasion) + '</div><div class="dt">' + (isNaN(target) ? '' : fd.format(target)) + '</div>'
      + (weeks > 0 && weeks <= 60 ? '<div class="wk">' + Array.from({ length: weeks }, (_, i) => '<i class="' + (i === weeks - 1 ? 'v' : '') + '"></i>').join('')
        + '</div><div class="dt" style="font-size:22px">' + esc(t(weeks === 1 ? 'visual.weekLeft' : 'visual.weeksLeft', { n: weeks }, c.lang)) + '</div>' : '') + '</div></div>';
  },
  /* term: the word is the heading (no second title) */
  term: (m, a, c) => '<div class="vs">' + (c.photo ? photoHtml(c.photo, 380, 440, c.lang) : '') + '<div class="x bg2"><div class="w">' + esc(m.term) + '</div><div class="e">' + esc(m.explanation) + '</div>'
    + (m.synonyms && m.synonyms.length ? '<div class="syn"><span class="k">' + esc(t('visual.similar', null, c.lang)) + '</span>' + chips(m.synonyms) + '</div>' : '') + '</div></div>',
  quote: (m, a) => header(a) + '<div class="zt"><div class="t">' + esc(m.text) + '</div>' + (m.author ? '<div class="v">— ' + esc(m.author) + '</div>' : '') + '</div>',
  /* suggestion: the answer itself large, reason below, optional photo (no second title) */
  suggestion: (m, a, c) => '<div class="vs">' + (c.photo ? photoHtml(c.photo, 380, 440, c.lang) : '') + '<div class="x"><div class="a">' + esc(m.suggestion) + '</div>'
    + (m.reason ? '<div class="b">' + esc(m.reason) + '</div>' : '') + chips(m.extras) + '</div></div>',
  profile: (m, a, c) => '<div class="sb">' + (c.photo ? photoHtml(c.photo, 420, 470, c.lang) : '') + '<div class="rest">' + header(a) + factTiles(m.facts, 2) + '</div></div>',
  map: (m, a) => header(a) + '<div class="karte"></div>',
};

/**
 * Dates written ISO (`1879-03-14`) in free text → the locale's long date (`March 14, 1879` in English).
 * @param {string} text
 * @param {string} [lang]
 * @returns {string}
 */
export function localizeDates(text, lang) {
  const f = new Intl.DateTimeFormat(locale(lang), { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
  return text.replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, (m, y, mo, d) => {
    const date = new Date(Date.UTC(+y, +mo - 1, +d));
    return date.getUTCMonth() === +mo - 1 && date.getUTCDate() === +d ? f.format(date) : m;
  });
}

/* every string of a display payload through localizeDates; `date` keys stay (machine dates, e.g. countdown) */
const localized = (v, lang) => typeof v === 'string' ? localizeDates(v, lang)
  : Array.isArray(v) ? v.map(x => localized(x, lang))
    : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, k === 'date' ? x : localized(x, lang)])) : v;

/**
 * Panel HTML for display data; unknown pattern → header only.
 * @param {{title?: string, subtitle?: string, pattern?: {type?: string}}} a
 * @param {{hass?: Object, photo?: Object|null, lang?: string, now?: Date}} c
 */
export function renderPattern(a, c) {
  a = localized(a, c.lang);
  const m = a.pattern || {}, fn = PATTERNS[m.type];
  if (!fn) return header(a);
  const photo = PHOTO_PATTERNS.includes(m.type) ? c.photo : null, html = fn(m, a, { ...c, photo });
  return photo && !OWN_PHOTO.includes(m.type) ? '<div class="sb">' + photoHtml(photo, 380, 440, c.lang) + '<div class="rest">' + html + '</div></div>' : html;
}
