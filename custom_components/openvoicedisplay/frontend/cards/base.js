// SPDX-License-Identifier: AGPL-3.0-only
/* Shared base of the shipped openvoicedisplay cards (clock, alarm, info, weather, calendar, music, visual).
   Colours, icons, stage, night mode, gestures, time helpers and rain sentence.
   DOM-free at import time; the DOM helpers run inside a card's lifecycle.

   Device, mode, view data and config come from the panel (window[DOMAIN], ../<domain>-panel.js). Cards import this
   module as `./base.js` (relative), so all cards of one integration version share one instance.

   Teardown contract of a stage card (disconnect() clears these card properties):
     _iv           setInterval id of the card's tick
     _gesturesOff  return value of gestures()
     _ro           ResizeObserver set by connect()
     _modeOff      mode subscription set by applyNight()
     _dataOff      the card's own window[DOMAIN].on('data', …) subscription */

import { tokens, nightTokens, alpha } from './lib/tokens.js';
import { timeHelpers as timeHelpersIn } from './lib/time.js';
import { icon, iconCss, conditionText as conditionTextIn, weatherModel as weatherModelIn, isNight,
  rainSentence as rainSentenceIn, calendarColor } from './lib/weather.js';
import { t, locale, hour12, language, extend, missingKeys, LANGUAGES } from './i18n.js';
import { domainFromUrl, DOMAIN } from '../lib.js';

export { tokens, nightTokens, alpha, icon, iconCss, isNight, calendarColor, t, locale, hour12, language, extend, missingKeys, LANGUAGES };

const HERE = new URL('./', import.meta.url).href;
const ovd = () => (typeof window !== 'undefined' ? window[DOMAIN] : undefined);

/**
 * Custom element name `<domain>-<name>-card`; the domain comes from the card module's static URL
 * `/<domain>_static/<version>/cards/…` (the shared `DOMAIN` when served elsewhere, e.g. tests).
 * @param {string} url the card's import.meta.url
 * @param {string} name
 * @returns {string}
 */
export const elementName = (url, name) => (domainFromUrl(url) || DOMAIN) + '-' + name + '-card';

/* ---------- look ---------- */

/** Vignette layered over every background. */
export const VIGNETTE = 'radial-gradient(ellipse at 50% 42%, rgba(0, 0, 0, 0) 45%, rgba(0, 0, 0, 0.4) 100%)';

/** Fallback under the background image (shows only when the image fails): dark green radial gradient. */
export const DEFAULT_BACKGROUND = 'radial-gradient(ellipse at 50% 40%, #1d3a26 0%, #0f2416 55%, #07120c 100%)';

/**
 * Background image URL: card config `background` → device option (`window[DOMAIN].config.background`) → the shipped
 * `cards/assets/background.jpg` (below `window[DOMAIN].assets`, else next to this module).
 * @param {{background?: string}} [cfg] card config
 * @returns {string}
 */
export function backgroundUrl(cfg) {
  const h = ovd();
  return safeUrl(cfg && cfg.background) || safeUrl(h && h.config && h.config.background)
    || ((h && h.assets) || HERE) + 'assets/background.jpg';
}

/* An http(s) URL or a path, nothing that could leave the CSS `url("…")` or the attribute it ends up in. */
const SAFE_URL = /^(?:https?:\/\/[^\s"'()<>\\]+|[^\s"'()<>\\:]+)$/;
function safeUrl(value) {
  return typeof value === 'string' && SAFE_URL.test(value) ? value : '';
}

/**
 * Stage cards with `<div class="bg"><img alt=""></div>`: show backgroundUrl(cfg); a failing image is removed again so
 * NIGHT_CSS shows DEFAULT_BACKGROUND.
 * @param {{src: string, onerror: *, removeAttribute: (name: string) => void}} img
 * @param {{background?: string}} [cfg] card config
 */
export function setBackground(img, cfg) {
  img.onerror = () => img.removeAttribute('src');
  img.src = backgroundUrl(cfg);
}

/**
 * CSS `background` value incl. vignette for cards without night mode (weather, calendar, music, visual):
 * `VIGNETTE, center / cover no-repeat url("<image>"), DEFAULT_BACKGROUND` (the gradient shows when the image fails).
 * @param {{background?: string}} [cfg] card config
 * @returns {string}
 */
export function background(cfg) {
  return VIGNETTE + ', center / cover no-repeat url("' + backgroundUrl(cfg) + '"), ' + DEFAULT_BACKGROUND;
}

/** Stage 1280 × 800 (clock, alarm, info, music, visual), scaled with fitStage(). */
export const STAGE_CSS = `
:host { display: block; position: relative; height: 100vh; overflow: hidden; background: #000; user-select: none; -webkit-user-select: none; }
* { box-sizing: border-box; }
.stage { position: absolute; left: 0; top: 0; width: 1280px; height: 800px; transform-origin: 0 0; }`;

/** Night mode (clock, alarm, info): markup `<div class="bg"><img alt=""></div><div class="vig"></div>`; background off
 *  at night, base colours as custom properties on `.stage` for day and night; toggled by applyNight(). Insert after
 *  STAGE_CSS, before the card's own rules. */
export const NIGHT_CSS = `
.bg, .vig { position: absolute; inset: 0; pointer-events: none; transition: opacity .6s; }
.bg { background: ${DEFAULT_BACKGROUND}; }
.bg img { width: 100%; height: 100%; object-fit: cover; display: block; }
.bg img:not([src]) { display: none; }
.vig { background: ${VIGNETTE}; }
:host(.night) .bg, :host(.night) .vig { opacity: 0; }
.stage { --fg: ${tokens.fg}; --fg2: ${tokens.fg2}; --glass: ${tokens.glass}; --glass-line: ${tokens.line}; --shadow: ${tokens.shadow}; }
.stage.night { --fg: ${nightTokens.fg}; --fg2: ${nightTokens.fg2}; --glass: transparent; --glass-line: ${nightTokens.line}; --shadow: none; }`;

/**
 * Toggle class `night` on card and stage from `window[DOMAIN].mode` and follow mode changes (sets card._modeOff).
 * @param {HTMLElement} card
 * @param {HTMLElement} stage
 */
export function applyNight(card, stage) {
  const h = ovd(), n = !!h && h.mode === 'night';
  card.classList.toggle('night', n); stage.classList.toggle('night', n);
  if (!card._modeOff && h) card._modeOff = h.on('mode', () => applyNight(card, stage));
}

/** Font family of the shipped Inter (latin subset, weights 300–700, SIL OFL 1.1). Use after loadFont(). */
export const FONT = `${DOMAIN} Inter`;

/** Register the Inter @font-face once per document (URL relative to this module). Falls back to Roboto on error. */
export function loadFont() {
  try {
    if (document.getElementById(`${DOMAIN}-cards-font`)) return;
    const st = document.createElement('style');
    st.id = `${DOMAIN}-cards-font`;
    st.textContent = '@font-face{font-family:"' + FONT + '";src:url("' + HERE + 'assets/inter-latin.woff2") format("woff2");font-weight:300 700;font-display:block}';
    document.head.appendChild(st);
  } catch (e) { /* Roboto fallback */ }
}

/**
 * Escape text for HTML (`& < > "`); null/undefined → ''.
 * @param {*} s
 * @returns {string}
 */
export const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/**
 * Error box of a card: the translated text `key` with the escaped exception text as `{msg}`.
 * @param {string} key
 * @param {*} e
 * @param {string} lang
 * @returns {string}
 */
export const errorHtml = (key, e, lang) =>
  '<div style="padding:2vw;font-size:2vw;color:#fff">' + t(key, { msg: esc(String(e && e.message || e)) }, lang) + '</div>';

/**
 * Box of a card whose data source is not set up (null in the panel config `sources`): says where to set it up.
 * @param {string} lang
 * @returns {string}
 */
export const notSetUpHtml = lang =>
  '<div style="padding:2vw;font-size:2vw;color:#fff">' + esc(t('common.notSetUp', null, lang)) + '</div>';

/* ---------- language-bound wrappers of lib/* ---------- */

/**
 * Time helpers in HA's time zone, weekday names in the card's locale.
 * Returns `{tz, part, weekday, hour, dayKey}`, see lib/time.js.
 * @param {Object} hass
 * @param {string} [lang] default language()
 */
export const timeHelpers = (hass, lang) => timeHelpersIn(hass, locale(lang));

/**
 * Condition text for a HA weather state (HA's translation when it matches the language, else ours); unknown → ''.
 * @param {string} state
 * @param {string} [lang] default language()
 * @param {Object} [hass] enables HA's translation
 */
export const conditionText = (state, lang = language(), hass) => conditionTextIn(state, lang, hass);

/**
 * Weather model of the device's weather source, see lib/weather.js.
 * @param {Object} hass
 * @param {Date} now
 * @param {string|null} [entityId] default sources().weather
 */
export const weatherModel = (hass, now, entityId = sources().weather) => weatherModelIn(hass, now, entityId);

/**
 * Rain sentence `{head, sub, chip, gust, win}`, see lib/weather.js.
 * @param {import('./lib/weather.js').Hour[]} hours
 * @param {Date} now
 * @param {import('./lib/time.js').TimeHelpers} z
 * @param {number} dayMM
 * @param {{max: number}|null} tomorrow
 * @param {string} [lang] default language()
 */
export const rainSentence = (hours, now, z, dayMM, tomorrow, lang = language()) => rainSentenceIn(hours, now, z, dayMM, tomorrow, lang);

/* ---------- device ---------- */

/** True when the panel registered this display (window[DOMAIN].deviceId set). */
export const registered = () => Boolean(ovd() && ovd().deviceId);

/**
 * Entity ids of the device's data sources (panel config `sources`); each is null when unknown or its module is off.
 * `hints` lists the entities whose `chips` attribute the clock shows (added by other integrations).
 * @returns {{weather: string|null, calendar: string|null, speakers: string|null,
 *   timers: string|null, return_seconds: string|null, display_size: string|null, hints: string[]}}
 */
export function sources() {
  const h = ovd(), s = (h && h.config && h.config.sources) || {};
  const out = {};
  for (const k of ['weather', 'calendar', 'speakers', 'timers', 'return_seconds', 'display_size']) out[k] = s[k] || null;
  out.hints = Array.isArray(s.hints) ? s.hints : [];
  return out;
}

/**
 * Display option: card config → device config `display` (main-entry options the panel delivers) → `fallback`.
 * @param {Object} [cfg] card config
 * @param {string} key `rain_threshold`, `event_ahead_min`, `rain_ahead_h` or `reminder_ahead_h`
 * @param {number} fallback
 * @returns {number}
 */
export function displayOption(cfg, key, fallback) {
  const h = ovd(), set = [cfg && cfg[key], h && h.config && h.config.display && h.config.display[key]];
  for (const v of set) if (v != null && v !== '' && !isNaN(Number(v))) return Number(v);
  return fallback;
}

/**
 * Rain probability (%) from which rain is shown (option `rain_threshold`, 30 without panel config).
 * @param {Object} [cfg] card config
 * @returns {number}
 */
export const rainThreshold = cfg => displayOption(cfg, 'rain_threshold', 30);

/**
 * Display size factor: card option `ui_scale` (a stored view row wins), else the state of the device's
 * display size number (percent / 100), else 1.
 * @param {Object} hass
 * @param {Object} [cfg] card config
 * @returns {number}
 */
export function uiScale(hass, cfg) {
  const own = Number(cfg && cfg.ui_scale);
  if (own > 0) return own;
  const id = sources().display_size, st = id && hass && hass.states[id], v = st ? Number(st.state) / 100 : NaN;
  return v > 0 ? v : 1;
}

/**
 * Timers of this device (attribute `timers` of sources().timers); [] when unavailable.
 * @param {Object} hass
 * @returns {Object[]}
 */
export function timers(hass) {
  const id = sources().timers, st = id && hass && hass.states[id];
  const list = st && st.attributes && st.attributes.timers;
  return Array.isArray(list) ? list : [];
}

/**
 * Return-to-home delay in ms (state of sources().return_seconds × 1000); 15000 when unavailable.
 * @param {Object} hass
 * @returns {number}
 */
export function returnMs(hass) {
  const id = sources().return_seconds, st = id && hass && hass.states[id];
  const v = st ? Number(st.state) : NaN;
  return (isNaN(v) ? 15 : v) * 1000;
}

/**
 * Call an integration service (`<domain>.<service>`, device_id filled in by the panel) via window[DOMAIN].call.
 * Fire and forget: errors go to the console.
 * @param {string} service e.g. `timer_cancel`
 * @param {Object} [data]
 */
export function call(service, data) {
  const fail = err => console.error(DOMAIN + ': ' + service + ' failed', err);
  try { const h = ovd(), p = h && h.call && h.call(service, data || {}); if (p && p.catch) p.catch(fail); } catch (e) { fail(e); }
}

/**
 * Call any HA service (`media_player.volume_set`, `switch.toggle` …). Errors go to the console.
 * @param {Object} hass
 * @param {string} domain
 * @param {string} service
 * @param {Object} [data]
 */
export function callDomain(hass, domain, service, data) {
  const fail = err => console.error(DOMAIN + ': ' + domain + '.' + service + ' failed', err);
  try { const p = hass && hass.callService(domain, service, data); if (p && p.catch) p.catch(fail); } catch (e) { fail(e); }
}

/* ---------- stage, lifecycle ---------- */

/**
 * Logical stage size and scale for a host of w × h px. Normally the 1280 × 800 stage letterboxed into the host. A phone
 * in portrait (w ≤ 600, clearly taller than wide) gets a narrow stage of PORTRAIT_W logical px that is as tall as the
 * screen, so text is scaled by the narrow width and the content stacks into the height.
 * @param {number} w
 * @param {number} h
 * @returns {{lw: number, lh: number, s: number}}
 */
export function stageSize(w, h) {
  if (w <= 600 && h >= w * 1.2) return { lw: PORTRAIT_W, lh: h * PORTRAIT_W / w, s: w / PORTRAIT_W };
  return { lw: 1280, lh: 800, s: Math.min(w / 1280, h / 800) };
}
const PORTRAIT_W = 720;

/**
 * Fit the stage centred into the host (transform) and size it with stageSize(). Returns the scale (0 when not measurable).
 * @param {HTMLElement} host
 * @param {HTMLElement} stage
 * @param {boolean} [narrow] the card lays out for the narrow portrait stage (phones); others keep 1280 × 800
 * @returns {number}
 */
export function fitStage(host, stage, narrow) {
  const w = host.clientWidth || window.innerWidth, h = host.clientHeight || window.innerHeight;
  if (!w || !h || !stage) return 0;
  const { lw, lh, s } = narrow ? stageSize(w, h) : { lw: 1280, lh: 800, s: Math.min(w / 1280, h / 800) };
  stage.style.width = lw + 'px'; stage.style.height = lh.toFixed(1) + 'px';
  stage.style.transform = 'translate(' + ((w - lw * s) / 2).toFixed(1) + 'px,' + ((h - lh * s) / 2).toFixed(1) + 'px) scale(' + s.toFixed(4) + ')';
  return s;
}

/**
 * In connectedCallback: run fit() now and on every resize (sets card._ro).
 * @param {HTMLElement} card
 * @param {() => void} fit
 */
export function connect(card, fit) {
  fit();
  if (window.ResizeObserver && !card._ro) { card._ro = new ResizeObserver(fit); card._ro.observe(card); }
}

/**
 * In disconnectedCallback: clear card._iv, card._gesturesOff, card._ro, card._modeOff, card._dataOff.
 * @param {HTMLElement} card
 */
export function disconnect(card) {
  clearInterval(card._iv); if (card._gesturesOff) card._gesturesOff();
  if (card._ro) { card._ro.disconnect(); card._ro = null; }
  if (card._modeOff) { card._modeOff(); card._modeOff = null; }
  if (card._dataOff) { card._dataOff(); card._dataOff = null; }
}

const Element = typeof HTMLElement === 'undefined' ? class {} : HTMLElement;

/**
 * Lifecycle shared by the shipped cards: a copy of the config, the card size, a missing config filled in on
 * connect, the teardown contract on disconnect (disconnect()). Subclasses call super first where they override.
 */
export class StageCard extends Element {
  setConfig(config) { this._cfg = Object.assign({}, config || {}); }
  set hass(h) { this._hass = h; }
  getCardSize() { return 12; }
  connectedCallback() { if (!this._cfg) this.setConfig({}); }
  disconnectedCallback() { disconnect(this); }
}

/**
 * Define the card element `<domain>-<name>-card` once; with `picker` ({name, description}) the card is also listed in
 * HA's card picker (window.customCards). Returns the tag.
 * @param {string} url the card's import.meta.url
 * @param {string} name
 * @param {CustomElementConstructor} cls
 * @param {{name: string, description: string}} [picker]
 * @returns {string}
 */
export function registerCard(url, name, cls, picker) {
  const tag = elementName(url, name);
  if (typeof customElements === 'undefined') return tag;
  if (!customElements.get(tag)) customElements.define(tag, cls);
  if (picker) {
    window.customCards = window.customCards || [];
    window.customCards.push(Object.assign({ type: tag }, picker));
  }
  return tag;
}

/**
 * View opening transition (in connectedCallback): content fades in and grows from 97 to 100 %, background stays.
 * @param {HTMLElement} el
 * @param {boolean} [onStage] el is the 1280 × 800 stage (scaled around its centre)
 */
export function fadeIn(el, onStage) {
  const tm = { duration: 300, easing: 'cubic-bezier(.2,.8,.2,1)' };
  el.animate([{ opacity: 0 }, { opacity: 1 }], tm);
  el.animate([{ transform: (onStage ? 'translate(19.2px,12px) ' : '') + 'scale(.97)' }, { transform: 'none' }], Object.assign({ composite: 'add' }, tm));
}

/**
 * Gestures: hold 600 ms = toggle the device's mute switch (`window[DOMAIN].config.mute`), double tap (< 350 ms) =
 * display mode `normal` (→ home view), else opts.tap(e). Moving more than 12 px cancels the hold (scrolling).
 * card._hass must be set. Store the return value as card._gesturesOff.
 * @param {EventTarget} root
 * @param {HTMLElement & {_hass: Object}} card
 * @param {{down?: (e: PointerEvent) => void, tap?: (e: MouseEvent) => void, double?: (e: MouseEvent) => void}} [opts]
 * @returns {() => void}
 */
export function gestures(root, card, opts = {}) {
  let holdFired = false, lastTap = 0, x0 = 0, y0 = 0, holdT = null;
  const clearHold = () => clearTimeout(holdT);
  root.addEventListener('pointerdown', e => {
    holdFired = false; x0 = e.clientX; y0 = e.clientY;
    clearHold();
    holdT = setTimeout(() => {
      holdFired = true;
      const mute = registered() && ovd().config.mute;
      if (mute) callDomain(card._hass, 'switch', 'toggle', { entity_id: mute });
    }, 600);
    if (opts.down) opts.down(e);
  });
  root.addEventListener('pointermove', e => { if (Math.abs(e.clientX - x0) + Math.abs(e.clientY - y0) > 12) clearHold(); });
  ['pointerup', 'pointercancel', 'pointerleave'].forEach(type => root.addEventListener(type, clearHold));
  root.addEventListener('click', e => {
    if (holdFired) { holdFired = false; return; }
    const now = Date.now(), dbl = now - lastTap < 350;
    lastTap = dbl ? 0 : now;
    if (dbl) {
      if (registered()) ovd().setMode('normal');
      if (opts.double) opts.double(e);
      return;
    }
    if (opts.tap) opts.tap(e);
  });
  return () => clearHold();
}
