// SPDX-License-Identifier: AGPL-3.0-only
/* Weather card of the openvoicedisplay display (view `weather`): today's summary (icon, temperature, rain sentence, chips),
   hourly timeline (temperature line, rain bars) and the next days.
   Data: device's weather source (window[DOMAIN].config.sources.weather, keys `now`, `hourly`, `daily`), day/night: sun.sun.
   Laid out in 1280 × 800 stage pixels, zoomed to the screen; option `scale` relative to 1.3 (default 1.3 = as designed).
   Options: `scale` (1.3), `gust_threshold` km/h (45, compared in the entity's wind unit), `background`, `language`.
   Hold: mute toggle. Double tap: display mode normal (→ home view). */
import { DOMAIN } from '../lib.js';
import {
  tokens, background, fadeIn, gestures, connect, fitStage, icon, iconCss, conditionText, weatherModel, isNight,
  rainSentence, timeHelpers, sources, rainThreshold, language, locale, t, errorHtml, notSetUpHtml, esc, FONT, loadFont, StageCard, registerCard,
} from './base.js';
import { fromKmh } from './lib/weather.js';


const DEFAULTS = { scale: 1.3, gust_threshold: 45 };
const r0 = x => Math.round(x);

/**
 * Hourly timeline (SVG markup): temperature curve (scale from the data, so a few degrees still show a course) with
 * values at start, minimum and end; rain as its own lane below the curve (bars with %), a hairline at midnight with the
 * new weekday, hour labels every second hour. '' with fewer than 2 hours.
 * @param {import('./lib/weather.js').Hour[]} hours
 * @param {import('./lib/time.js').TimeHelpers & {weekdayLong?: (d: Date) => string}} z
 * @param {*} _px unused (kept for the call signature)
 * @param {string} lang
 * @returns {string}
 */
export function timeline(hours, z, _px, lang) {
  const C = tokens, hrs = hours.slice(0, 14);
  if (hrs.length < 2) return '';
  const n = hrs.length, x = i => 30 + i * 1060 / (n - 1);
  const ts = hrs.map(h => h.temp), mn = Math.min.apply(null, ts), mx = Math.max.apply(null, ts);
  const tTop = 44, tBot = 150, rBase = 236, rMax = 64, hy = 270;
  const y = v => (mx === mn ? (tTop + tBot) / 2 : tBot - (v - mn) / (mx - mn) * (tBot - tTop));
  const pts = hrs.map((h, i) => [x(i), y(h.temp)]);
  let d = 'M' + pts[0][0].toFixed(1) + ',' + pts[0][1].toFixed(1);
  for (let i = 0; i < n - 1; i++) {
    const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    d += 'C' + [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6, p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6, p2[0], p2[1]].map(v => v.toFixed(1)).join(',');
  }
  const txt = (xx, yy, anchor, style, body) => '<text x="' + xx.toFixed(1) + '" y="' + yy.toFixed(1) + '" text-anchor="' + anchor + '" style="' + style + '">' + body + '</text>';
  const LBL = 'fill:' + C.fg2 + ';font-size:20px;font-weight:500', VAL = 'fill:' + C.fg + ';font-size:24px;font-weight:600';
  let s = '<svg class="vaw-graph" viewBox="0 0 1120 290" width="1120" height="290">';
  /* midnight: hairline and the new weekday */
  hrs.forEach((h, i) => {
    if (!i || z.hour(h.time) !== 0) return;
    s += '<line x1="' + x(i).toFixed(1) + '" x2="' + x(i).toFixed(1) + '" y1="12" y2="' + rBase + '" stroke="' + C.line + '"/>'
      + txt(x(i) + 10, 22, 'start', 'fill:' + C.fg2 + ';font-size:18px;font-weight:500', z.weekdayLong ? z.weekdayLong(h.time) : t('weather.tomorrow', null, lang));
  });
  s += '<path d="' + d + 'L' + x(n - 1).toFixed(1) + ',' + rBase + 'L' + x(0) + ',' + rBase + 'Z" fill="#ffffff" fill-opacity=".06"/>'
    + '<path d="' + d + '" fill="none" stroke="#ffffff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>';
  /* values at start, minimum and end */
  const iMin = ts.indexOf(mn);
  [0, iMin, n - 1].filter((v, k, a) => a.indexOf(v) === k).forEach(i => {
    const [cx, cy] = pts[i], anchor = i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle';
    s += '<circle cx="' + cx.toFixed(1) + '" cy="' + cy.toFixed(1) + '" r="' + (i ? 6 : 9) + '" fill="#ffffff" stroke="rgba(0,0,0,.35)" stroke-width="3"/>'
      + txt(cx + (i ? 0 : -6), cy - 20, anchor, VAL, r0(ts[i]) + '°');
  });
  /* rain lane */
  s += '<line x1="' + x(0) + '" x2="' + x(n - 1).toFixed(1) + '" y1="' + rBase + '" y2="' + rBase + '" stroke="' + C.line + '"/>';
  hrs.forEach((h, i) => {
    if (!h.wet || !h.p) return;
    const bh = Math.max(8, h.p / 100 * rMax);
    s += '<rect x="' + (x(i) - 16).toFixed(1) + '" y="' + (rBase - bh).toFixed(1) + '" width="32" height="' + bh.toFixed(1) + '" rx="6" fill="' + C.rain + '"/>'
      + txt(x(i), rBase - bh - 8, 'middle', 'fill:' + C.rain + ';font-size:18px;font-weight:600', h.p + '%');
  });
  hrs.forEach((h, i) => {
    if (i % 2) return;
    s += i ? txt(x(i), hy, 'middle', LBL, t('weather.hour', { h: z.hour(h.time) }, lang))
      : txt(x(i), hy, 'start', 'fill:' + C.fg + ';font-size:20px;font-weight:600', t('weather.now', null, lang));
  });
  return s + '</svg>';
}

/**
 * Data of the weather view: current state, night flag, next days (after today), rain sentence and chips.
 * @param {Object} hass
 * @param {Date} now
 * @param {{gust_threshold?: number}} cfg
 * @param {string} lang
 * @param {string|null} entityId weather source
 */
export function weatherData(hass, now, cfg, lang, entityId) {
  const z = timeHelpers(hass, lang), today = z.dayKey(now);
  const wm = weatherModel(hass, now, entityId);
  const daily = wm.daily.map(x => ({ d: new Date(x.t), max: Number(x.max), min: Number(x.min), cond: x.c, p: x.p })).filter(x => !isNaN(x.d) && z.dayKey(x.d) > today);
  const todayD = wm.daily.find(x => z.dayKey(new Date(x.t)) === today);
  const dayMM = todayD && todayD.mm != null ? Number(todayD.mm) : 0;
  const sentence = rainSentence(wm.hours, now, z, dayMM, daily[0], lang);
  const threshold = fromKmh(cfg && cfg.gust_threshold != null ? Number(cfg.gust_threshold) : DEFAULTS.gust_threshold, wm.units.wind);
  const chips = [];
  if (sentence.chip) chips.push({ wet: true, text: sentence.chip });
  if (sentence.gust >= threshold) chips.push({ wet: false, text: t('weather.gust', { v: r0(sentence.gust), u: esc(wm.units.wind) }, lang) });
  return { z, wm, night: isNight(wm, z, now), daily, sentence, chips };
}

/**
 * Inner HTML of the weather card (pure).
 * @param {Object} hass
 * @param {Date} now
 * @param {{scale?: number, gust_threshold?: number}} cfg
 * @param {string} lang
 * @param {string|null} entityId weather source
 * @returns {string}
 */
export function weatherHtml(hass, now, cfg, lang, entityId) {
  if (!entityId) return notSetUpHtml(lang);
  const C = tokens;
  const { z, wm, night, daily, sentence, chips } = weatherData(hass, now, cfg, lang, entityId);
  const fLong = new Intl.DateTimeFormat(locale(lang), { weekday: 'long', timeZone: z.tz });
  const zl = Object.assign({}, z, { weekdayLong: d => fLong.format(d) });
  const ic = (state, n, size) => icon(state, size, { night: n, cls: 'vaw-wi' });
  /* rain is in the graph; only the gust warning stays a chip */
  const chipHtml = chips.filter(c => !c.wet).map(c => '<span class="vaw-chip">' + c.text + '</span>');

  const css = '<style>'
    + '.vaw{color:' + C.fg + ';line-height:normal;text-align:left;white-space:normal;display:grid;gap:20px}'
    + iconCss('.vaw-wi', { snowOutline: true })
    + '.vaw-today{display:grid;grid-template-columns:auto 1fr;gap:56px;align-items:center;padding-bottom:36px;border-bottom:1px solid ' + C.line + '}'
    + '.vaw-now{display:flex;align-items:center;gap:20px}'
    + '.vaw-now > div{text-align:center}'
    + '.vaw-temp{font-size:112px;font-weight:300;letter-spacing:-.04em;line-height:1;font-variant-numeric:tabular-nums}'
    + '.vaw-cond{font-size:24px;color:' + C.fg2 + ';font-weight:400;margin-top:4px}'
    + '.vaw-say{display:grid;gap:8px;min-width:0}'
    + '.vaw-head{font-size:40px;font-weight:600;letter-spacing:-.015em;line-height:1.15;text-wrap:balance}'
    + '.vaw-sub{font-size:26px;color:' + C.fg2 + ';font-weight:400}'
    + '.vaw-chips{display:flex;gap:10px;margin-top:4px;flex-wrap:wrap}'
    + '.vaw-chips:empty{display:none}'
    + '.vaw-chip{font-size:20px;font-weight:600;padding:6px 14px;border-radius:999px;background:rgba(118,118,128,.18);white-space:nowrap}'
    + '.vaw-graph{display:block;width:100%;height:auto;overflow:visible;margin-top:12px}'
    + '.vaw-daily{display:grid;grid-template-columns:repeat(5,1fr);border-top:1px solid ' + C.line + ';padding-top:20px}'
    + '.vaw-it{display:grid;grid-template-columns:auto 1fr;align-items:center;gap:14px;padding:0 16px;min-width:0}'
    + '.vaw-it:first-child{padding-left:0}'
    + '.vaw-it+.vaw-it{border-left:1px solid ' + C.line + '}'
    + '.vaw-lbl{font-size:21px;font-weight:500;color:' + C.fg2 + ';display:flex;gap:8px;white-space:nowrap}'
    + '.vaw-t b{color:' + C.rain + ';font-size:20px;font-weight:600;margin-left:8px}'
    + '.vaw-t{font-size:28px;font-weight:600;margin-top:2px;font-variant-numeric:tabular-nums;white-space:nowrap}'
    + '.vaw-t span{color:' + C.fg2 + ';font-weight:500;margin-left:6px}'
    + '.vaw-attr{font-size:16px;font-weight:400;color:' + C.fg2 + ';text-align:right;margin-top:-4px}'
    + '</style>';

  const today = '<div class="vaw-today">'
    + '<div class="vaw-now">' + ic(wm.state, night, '92px') + '<div><div class="vaw-temp">' + (wm.temp != null ? r0(wm.temp) : '–') + '°</div><div class="vaw-cond">' + conditionText(wm.state, lang, hass) + '</div></div></div>'
    + '<div class="vaw-say"><div class="vaw-head">' + sentence.head + '</div><div class="vaw-sub">' + sentence.sub + '</div><div class="vaw-chips">' + chipHtml.join('') + '</div></div>'
    + '</div>';
  const days = daily.length ? '<div class="vaw-daily">' + daily.slice(0, 5).map(dd => {
    const p = Number(dd.p);
    return '<div class="vaw-it">' + ic(dd.cond, false, '48px') + '<div style="min-width:0"><div class="vaw-lbl">' + fLong.format(dd.d) + '</div>'
      + '<div class="vaw-t">' + r0(dd.max) + '°<span>' + r0(dd.min) + '°</span>' + (p >= rainThreshold(cfg) ? '<b>' + r0(p) + '%</b>' : '') + '</div></div></div>';
  }).join('') + '</div>' : '';

  return '<div class="vaw">' + css + today + timeline(wm.hours, zl, null, lang) + days
    + (wm.attribution ? '<div class="vaw-attr">' + esc(wm.attribution) + '</div>' : '') + '</div>';
}

class WeatherCard extends StageCard {
  setConfig(config) { this._cfg = Object.assign({}, DEFAULTS, config || {}); }
  set hass(h) {
    this._hass = h;
    /* redraw only when the data changes (else once a minute) */
    const id = sources().weather;
    const sig = h.states[id] && h.states[id].last_updated + (h.states['sun.sun'] || {}).state;
    if (sig !== this._sig) { this._sig = sig; this._render(); }
  }

  connectedCallback() {
    super.connectedCallback();
    loadFont();
    if (!this.shadowRoot) {
      const root = this.attachShadow({ mode: 'open' });
      root.innerHTML = '<style>' + this._css() + '</style><div class="stage"><div class="msg"></div></div>';
      this._msg = root.querySelector('.msg'); this._st = root.querySelector('.stage');
      this._gesturesOff = gestures(root, this);
    }
    connect(this, () => fitStage(this, this._st));
    this._render();
    this._iv = setInterval(() => this._render(), 60000);
    fadeIn(this._msg);
  }

  _css() {
    const C = tokens, k = (Number(this._cfg.scale) || DEFAULTS.scale) / DEFAULTS.scale;
    /* the panel is laid out on the 1280 × 800 stage (fitStage); option scale zooms it around the centre */
    return ':host{display:block;position:relative;height:100vh;overflow:hidden;color:white;font-family:"' + FONT + '", Roboto, sans-serif;background:' + background(this._cfg) + ';-webkit-tap-highlight-color:transparent;user-select:none;-webkit-user-select:none}'
      + '.stage{position:absolute;left:0;top:0;width:1280px;height:800px;transform-origin:0 0}'
      + '.msg{position:absolute;top:50%;left:50%;transform:translate(-50%, -50%) scale(' + k + ');box-sizing:border-box;margin:0;display:block;overflow:visible;'
      + 'width:1216px;padding:36px 48px 32px;border-radius:' + C.radius + ';background:' + C.glass + ';border:1px solid ' + C.line + ';box-shadow:' + C.shadow + '}';
  }

  _render() {
    const hass = this._hass;
    if (!hass || !this._msg) return;
    const lang = language(this._cfg, hass);
    let html;
    try { html = weatherHtml(hass, new Date(), this._cfg, lang, sources().weather); } catch (e) { html = errorHtml('weather.error', e, lang); }
    if (html !== this._last) { this._last = html; this._msg.innerHTML = html; }
    /* centre the big icon on its drawn shape (clouds sit in the upper part of their viewBox) */
    const wi = this._msg.querySelector('.vaw-now .vaw-wi');
    if (wi && !wi.style.transform) { const b = wi.getBBox(), vb = wi.viewBox.baseVal; if (b.height) wi.style.transform = 'translateY(' + ((0.5 - (b.y - vb.y + b.height / 2) / vb.height) * 100).toFixed(1) + '%)'; }
  }
}

registerCard(import.meta.url, 'weather', WeatherCard);
