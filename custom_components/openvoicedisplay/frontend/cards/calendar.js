// SPDX-License-Identifier: AGPL-3.0-only
/* Calendar card of the openvoicedisplay display (view `calendar`): events of the next days (sensor attribute `days`, default 10),
   compact (up to 3 days / 6 events) and scrollable, daily weather on the right.
   Data: device's calendar source (window[DOMAIN].config.sources.calendar: `days`, `events[].start/end/title/location/color`),
   daily weather from the weather source (`daily`). Either may be null (empty days / no weather).
   Laid out on the 1280 × 800 stage (fitStage); option `scale` relative to 1.6 / 1.3 (default = as designed).
   Options: `scale`, `background`, `language`.
   Hold: mute toggle. Double tap: display mode normal (→ home view). Swipe: scroll.
   Icons clock, map-marker, chevron-down: Material Design Icons (Pictogrammers, Apache-2.0, see NOTICE). */
import { DOMAIN } from '../lib.js';
import {
  tokens, background, fadeIn, gestures, connect, fitStage, icon, iconCss, calendarColor, timeHelpers, sources,
  language, locale, t, esc, errorHtml, notSetUpHtml, FONT, loadFont, StageCard, registerCard,
} from './base.js';
import { hmFormat } from './lib/time.js';


const DEFAULTS = { scale: 1.6 / 1.3 };
const LIST_MAX = 548;   /* stage pixels: panel 624 high minus padding and the hint row */
const MDI = {
  clock: 'M12,20A8,8 0 0,0 20,12A8,8 0 0,0 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20M12,2A10,10 0 0,1 22,12A10,10 0 0,1 12,22C6.47,22 2,17.5 2,12A10,10 0 0,1 12,2M12.5,7V12.25L17,14.92L16.25,16.15L11,13V7H12.5Z',
  pin: 'M12,6.5A2.5,2.5 0 0,1 14.5,9A2.5,2.5 0 0,1 12,11.5A2.5,2.5 0 0,1 9.5,9A2.5,2.5 0 0,1 12,6.5M12,2A7,7 0 0,1 19,9C19,14.25 12,22 12,22C12,22 5,14.25 5,9A7,7 0 0,1 12,2M12,4A5,5 0 0,0 7,9C7,10 7,12 12,18.71C17,12 17,10 17,9A5,5 0 0,0 12,4Z',
  down: 'M7.41,8.58L12,13.17L16.59,8.58L18,10L12,16L6,10L7.41,8.58Z',
};
const mdi = (n, s) => '<svg viewBox="0 0 24 24" style="width:' + s + ';height:' + s + ';fill:currentColor;flex:none"><path d="' + MDI[n] + '"/></svg>';
const isDate = s => /^\d{4}-\d{2}-\d{2}$/.test(String(s));
/** `YYYY-MM-DD` plus n days. */
export const addDays = (k, n) => { const d = new Date(k + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };

/**
 * Location without a trailing country name: the name of the home country (panel config `country`, ISO code) in the
 * card's language and in English.
 * @param {string} [place]
 * @param {string} lang
 * @returns {string}
 */
export function withoutCountry(place, lang) {
  const h = typeof window !== 'undefined' ? window[DOMAIN] : undefined, code = h && h.config && h.config.country;
  let out = String(place || '');
  if (!code) return out;
  for (const l of [lang, 'en']) {
    let name;
    try { name = new Intl.DisplayNames([l], { type: 'region' }).of(code); } catch (e) { continue; }
    if (name) out = out.replace(new RegExp(',?\\s*' + name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\s*$', 'i'), '').trim();
  }
  return out;
}

/**
 * `HH:MM` in HA's time zone, independent of the browser's text format.
 * @param {import('./lib/time.js').TimeHelpers} z
 * @param {string} lang
 * @returns {(d: Date) => string}
 */
export function hourMinute(z, lang) {
  const fT = hmFormat(locale(lang), z.hour12, z.tz);
  if (fT.resolvedOptions().hour12) return d => fT.format(d);
  return d => ('0' + (parseInt(z.part(fT, d, 'hour'), 10) % 24)).slice(-2) + ':' + ('0' + z.part(fT, d, 'minute')).slice(-2);
}

/**
 * Distribute events onto day keys. All-day events (`start` = date) cover their whole range (end exclusive, default one
 * day); timed events spanning several days appear on every day with „ab“ / „bis“ / all day. Each day is sorted:
 * all-day / continuing first, then by start.
 * @param {Object[]} events sensor `events` (`start, end, title, location, color`)
 * @param {string[]} keys day keys to fill
 * @param {Date} now
 * @param {import('./lib/time.js').TimeHelpers} z
 * @param {string} lang
 * @returns {Object<string, {all: boolean, when?: string, title: string, location?: string, color?: string, past?: boolean}[]>}
 */
export function distribute(events, keys, now, z, lang) {
  const today = z.dayKey(now), hm = hourMinute(z, lang);
  const byDay = {}; keys.forEach(k => { byDay[k] = []; });
  (Array.isArray(events) ? events : []).forEach(ev => {
    if (!ev || !ev.start) return;
    if (isDate(ev.start)) {
      const endK = isDate(ev.end) ? ev.end : addDays(ev.start, 1);
      for (let k = ev.start; k < endK; k = addDays(k, 1)) if (byDay[k]) byDay[k].push({ all: true, title: ev.title, location: ev.location, color: ev.color, sort: '0' });
    } else {
      const s = new Date(ev.start), e = new Date(ev.end || ev.start);
      if (isNaN(s) || isNaN(e)) return;
      const ks = z.dayKey(s), ke = z.dayKey(new Date(Math.max(s.getTime(), e.getTime() - 1)));
      for (let k = ks < today ? today : ks, i = 0; k <= ke && i < 400; k = addDays(k, 1), i++) {
        if (!byDay[k]) continue;
        const first = k === ks, last = k === ke;
        const when = first && last ? hm(s) + ' – ' + hm(e) : first ? t('calendar.from', { t: hm(s) }, lang) : last ? t('calendar.until', { t: hm(e) }, lang) : t('calendar.allDay', null, lang);
        byDay[k].push({ all: false, when, title: ev.title, location: ev.location, color: ev.color, past: last && e < now, sort: first ? '1' + s.toISOString() : '0' });
      }
    }
  });
  keys.forEach(k => byDay[k].sort((a, b) => (a.sort < b.sort ? -1 : a.sort > b.sort ? 1 : 0)));
  return byDay;
}

/**
 * Number of days shown before scrolling: up to 3 days, stop once 6 events are reached (a started day stays complete).
 * @param {string[]} keys
 * @param {Object<string, Object[]>} byDay
 * @returns {number}
 */
export function compactDays(keys, byDay) {
  let n = 0, cnt = 0;
  for (const k of keys.slice(0, 3)) { if (cnt >= 6) break; n++; cnt += byDay[k].length; }
  return n;
}

/**
 * Inner HTML of the calendar card (pure) and the number of compact days.
 * @param {Object} hass
 * @param {Date} now
 * @param {{scale?: number}} cfg
 * @param {string} lang
 * @param {{calendar: string|null, weather: string|null}} src entity ids
 * @returns {{html: string, compact: number}}
 */
export function calendarHtml(hass, now, cfg, lang, src) {
  if (!src.calendar) return { html: notSetUpHtml(lang), compact: 0 };
  const C = tokens;
  const CALS = src.calendar ? hass.states[src.calendar] : null;
  const WX = src.weather ? hass.states[src.weather] : null;
  const z = timeHelpers(hass, lang);
  const sp = n => n + 'px';
  const ic = (state, size) => icon(state, size, { cls: 'vac-wi', wind: false });
  const fMo = new Intl.DateTimeFormat(locale(lang), { month: 'short', timeZone: z.tz });
  const clean = s => s.replace(/\./g, '');

  const today = z.dayKey(now);
  const DAYS = Number(CALS && CALS.attributes && CALS.attributes.days) || 10;
  const keys = []; for (let i = 0; i < DAYS; i++) keys.push(addDays(today, i));
  const byDay = distribute(CALS && CALS.attributes && CALS.attributes.events, keys, now, z, lang);

  /* weather per day */
  const wx = {};
  const daily = WX && WX.attributes && Array.isArray(WX.attributes.daily) ? WX.attributes.daily : [];
  daily.forEach(x => { const d = new Date(x.t); if (!isNaN(d)) wx[z.dayKey(d)] = x; });

  const compact = compactDays(keys, byDay);

  const dayHtml = keys.map(k => {
    const d = new Date(k + 'T12:00:00Z');
    const evs = byDay[k];
    const w = wx[k];
    const list = evs.length ? evs.map(ev => {
      const past = !ev.all && ev.past;
      const when = ev.all ? t('calendar.allDay', null, lang) : ev.when;
      return '<div class="vac-ev' + (past ? ' past' : '') + '"><span class="vac-bar" style="background:' + calendarColor(ev) + '"></span><div style="min-width:0">'
        + '<div class="vac-ti">' + esc(ev.title) + '</div>'
        + '<div class="vac-meta"><span>' + mdi('clock', sp(22)) + when + '</span>' + (ev.location ? '<span>' + mdi('pin', sp(22)) + esc(withoutCountry(ev.location, lang)) + '</span>' : '') + '</div></div></div>';
    }).join('') : '<div class="vac-none">' + t('calendar.none', null, lang) + '</div>';
    return '<div class="vac-day' + (k === today ? ' today' : '') + '">'
      + '<div class="vac-date"><div class="vac-wd">' + clean(z.weekday(d)) + (k === today ? '<span class="vac-today">' + t('calendar.today', null, lang) + '</span>' : '') + '</div><div class="vac-num">' + parseInt(k.slice(8), 10) + '</div><div class="vac-mo">' + fMo.format(d) + '</div></div>'
      + '<div class="vac-evs">' + list + '</div>'
      + (w ? '<div class="vac-wx">' + ic(w.c, sp(30)) + Math.round(Number(w.max)) + '°</div>' : '<div></div>')
      + '</div>';
  }).join('');

  const css = '<style>'
    + '.vac{white-space:normal;text-align:left;color:' + C.fg + ';line-height:normal;pointer-events:auto}'
    + '.vac-panel{position:relative;box-sizing:border-box;width:1176px;padding:20px 56px 56px 44px;border-radius:' + C.radius + ';background:' + C.glass + ';border:1px solid ' + C.line + ';box-shadow:' + C.shadow + '}'
    + '.vac-list{pointer-events:auto;touch-action:pan-y;overflow-y:auto;scrollbar-width:none;scroll-snap-type:y mandatory;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;max-height:' + LIST_MAX + 'px}'
    + '.vac-list::-webkit-scrollbar{display:none}'
    + '.vac-day{display:grid;grid-template-columns:156px 1fr auto;align-items:center;padding:24px 0;scroll-snap-align:start}'
    + '.vac-day+.vac-day{border-top:1px solid ' + C.line + '}'
    + '.vac-date{display:grid;justify-items:start}'
    + '.vac-wd{font-size:24px;font-weight:500;display:flex;align-items:center;gap:8px}'
    + '.vac-today{font-size:15px;font-weight:600;padding:2px 8px;border-radius:6px;background:rgba(48,179,255,.22);color:#9fd8ff}'
    + '.vac-num{font-size:68px;font-weight:300;letter-spacing:-.02em;line-height:1.05;font-variant-numeric:proportional-nums;margin-left:-4px}'
    + '.vac-mo{font-size:22px;color:' + C.fg2 + '}'
    + '.vac-evs{display:flex;flex-direction:column;justify-content:center;gap:20px;min-width:0}'
    + '.vac-ev{display:grid;grid-template-columns:4px 1fr;column-gap:20px}'
    + '.vac-ev.past{opacity:.45}'
    + '.vac-bar{border-radius:2px}'
    + '.vac-ti{font-size:32px;font-weight:500;line-height:1.2;overflow-wrap:anywhere}'
    + '.vac-meta{display:flex;flex-wrap:wrap;gap:4px 28px;font-size:23px;color:' + C.fg2 + ';margin-top:4px}'
    + '.vac-meta span{display:inline-flex;align-items:center;gap:8px}'
    + '.vac-none{font-size:26px;color:' + C.fg2 + '}'
    + '.vac-wx{display:flex;align-items:center;gap:8px;align-self:start;margin-top:28px;font-size:22px;font-weight:500}'
    + iconCss('.vac-wi', { snowOutline: true })
    + '.vac-hint{position:absolute;left:0;right:0;bottom:0;height:56px;font-size:19px;color:' + C.fg2 + ';display:flex;align-items:center;justify-content:center;gap:8px;pointer-events:none;transition:opacity .2s}'
    + '</style>';

  const html = '<div class="vac">' + css + '<div class="vac-panel"><div class="vac-list" id="vac-list">' + dayHtml + '</div><div class="vac-hint" id="vac-hint">' + mdi('down', sp(22)) + t('calendar.more', null, lang) + '</div></div></div>';
  return { html, compact };
}

class CalendarCard extends StageCard {
  setConfig(config) { this._cfg = Object.assign({}, DEFAULTS, config || {}); }
  set hass(h) {
    this._hass = h;
    const s = sources();
    const sig = (h.states[s.calendar] || {}).last_updated + '|' + (h.states[s.weather] || {}).last_updated;
    if (sig !== this._sig) { this._sig = sig; this._render(); }
  }

  connectedCallback() {
    super.connectedCallback();
    loadFont();
    if (!this.shadowRoot) {
      const root = this.attachShadow({ mode: 'open' });
      const k = (Number(this._cfg.scale) || DEFAULTS.scale) / DEFAULTS.scale;
      root.innerHTML = '<style>:host{display:block;position:relative;height:100vh;overflow:hidden;font-family:"' + FONT + '", Roboto, Noto, sans-serif;background:' + background(this._cfg) + ';-webkit-tap-highlight-color:transparent;user-select:none;-webkit-user-select:none}'
        + '.stage{position:absolute;left:0;top:0;width:1280px;height:800px;transform-origin:0 0;display:grid;place-items:center}'
        + '.cal{overflow:visible;white-space:normal;pointer-events:auto;touch-action:pan-y;transform:scale(' + k + ')}</style><div class="stage"><div class="cal"></div></div>';
      this._box = root.querySelector('.cal'); this._st = root.querySelector('.stage');
      this._gesturesOff = gestures(root, this);
    }
    connect(this, () => fitStage(this, this._st));
    this._render();
    this._iv = setInterval(() => this._render(), 60000);
    fadeIn(this._box);
  }

  _render() {
    const hass = this._hass;
    if (!hass || !this._box) return;
    const lang = language(this._cfg, hass);
    let html, compact = 0;
    try { ({ html, compact } = calendarHtml(hass, new Date(), this._cfg, lang, sources())); } catch (e) { html = errorHtml('calendar.error', e, lang); }
    if (compact) { setTimeout(() => this._fit(compact), 50); setTimeout(() => this._fit(compact), 600); }
    if (html === this._last) return;
    const list = this._box.querySelector('#vac-list'), top = list ? list.scrollTop : 0;
    this._last = html; this._box.innerHTML = html;
    const nl = this._box.querySelector('#vac-list'); if (nl && top) nl.scrollTop = top;
  }

  /* after drawing: list height = height of the compact days; show the „more days“ hint until scrolled */
  _fit(compact) {
    const root = this.shadowRoot;
    const list = root && root.querySelector('#vac-list');
    if (!list) return;
    const days = list.querySelectorAll('.vac-day');
    if (days.length > compact && compact > 0) {
      /* end on a day border: the compact days, fewer when they do not fit into LIST_MAX (at least one) */
      const until = n => days[n].offsetTop - days[0].offsetTop;
      let n = compact;
      while (n > 1 && until(n) > LIST_MAX) n--;
      const h = until(n);
      if (h > 50) list.style.maxHeight = Math.min(h, LIST_MAX) + 'px';
    }
    const hint = root.querySelector('#vac-hint');
    const upd = () => { if (hint) hint.style.opacity = (list.scrollTop > 10 || list.scrollTop + list.clientHeight >= list.scrollHeight - 4) ? '0' : '1'; };
    if (!list._bound) { list.addEventListener('scroll', upd, { passive: true }); list._bound = true; }
    upd();
  }
}

registerCard(import.meta.url, 'calendar', CalendarCard);
