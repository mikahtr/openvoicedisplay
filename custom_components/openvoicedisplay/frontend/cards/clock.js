// SPDX-License-Identifier: AGPL-3.0-only
/* Clock card (view `clock`, home screen of the display).

   Rest: clock + chips as needed (one row; a title that does not fit pushes out less important chips, else it ends
   at a word with "…"; with the integration setting chip_titles = ai the model's short form comes first, see _fitRow). Tap: detail panels (closed again after the device's return time without touch).
   Chip/panel tap: matching view. Hold: microphone on/off. Double tap: display mode normal (also leaves night).
   Content is a 1280 × 800 stage scaled to the screen.

   Data: window[DOMAIN] (mode, config.mute, config.sources), weather/calendar/speakers/hint sensors and the device's
   timer sensor from sources(), sun.sun, optional usage sensor (card option `usage`).

   Card options (all optional): background, language, ui_scale (1), event_ahead_min (180: event chips count down from
   then on, before that they show the start time), rain_ahead_h (6),
   reminder_ahead_h (12), reminder_calendar (calendar whose colour marks reminders; none → foreground colour),
   usage ({entity, attribute, levels}: attribute holds the level, state the cost of today (unit EUR, as the
   OpenVoiceDisplay costs sensor with attribute `level`) or a token count; levels maps the attribute values to
   warn | throttle | stop, without levels the value is the level (notice | save | stop | warn | throttle);
   `ok`/unmapped → no chip).

   Pure parts: chip logic in lib/chips.js, panel markup in clock-panels.js. */
import { DOMAIN } from '../lib.js';
import {
  STAGE_CSS, NIGHT_CSS, tokens, nightTokens, alpha, FONT, loadFont, icon, iconCss, esc, setBackground, applyNight, connect,
  fitStage, fadeIn, gestures, call, callDomain, returnMs, sources, displayOption, rainThreshold, uiScale, timers as deviceTimers, timeHelpers, weatherModel, isNight,
  rainSentence, language, locale, hour12, t, StageCard, registerCard,
} from './base.js';
import {
  normalizeEvents, rainChip, usageInfo, pickPlayer, countdown, confirmCall, buildChips, fitChips, chipsHtml, applyCovers, shareWidth, rainPct,
} from './lib/chips.js';
import { CHEV, weatherPanelHtml, eventsPanelHtml } from './clock-panels.js';
import { clockTimeHtml } from './lib/time.js';

/* Line icons: mic-off from Lucide (ISC, see NOTICE). */
const MIC_OFF = '<svg class="ln" viewBox="0 0 24 24"><line x1="2" x2="22" y1="2" y2="22"/><path d="M18.89 13.23A7.12 7.12 0 0 0 19 12v-2"/><path d="M5 10v2a7 7 0 0 0 12 5"/><path d="M15 9.34V5a3 3 0 0 0-5.68-1.33"/><path d="M9 9v3a3 3 0 0 0 5.12 2.12"/><line x1="12" x2="12" y1="19" y2="22"/></svg>';

/** Defaults of the card options. */
/* fallbacks when the panel config brings no `display` options */
export const DEFAULTS = Object.freeze({ event_ahead_min: 180, rain_ahead_h: 6, reminder_ahead_h: 12 });
const TIME_MAX = 340;   /* largest font size of the time; "00:00" gets the stage width minus 160 */
const AP_SIZE = .25, AP_GAP = .065, AP_EM = 1.45 * AP_SIZE;   /* day period: size and gap in em of the time, its width ("PM") in em */
const TIME_TRACK = 0.045;              /* tighter digits (em), as in the design */
const CHIP_GAP = 16, CHIP_MIN = 300;   /* chip row: width, gap, smallest chip */
const MIN_CHIPS = 2;                   /* a title that does not fit pushes out less important chips down to this many */
const CLOCK_Y = 147.5;                 /* y offset of the clock block, the same with and without chips */
const DETAIL_LEFT = 40, DETAIL_DATE_TOP = 295;   /* details: left edge of time and date, top of the date line */
const DETAIL_TIME_PX = 196;            /* details: visible font size of the time */
const DETAIL_TIME_GAP = 37.5;          /* details: top of the time box below the top of the date line */
const MUSIC_LINGER_MS = 20e3;          /* music chip stays this long after pause */
const CONFIRM_MS = 5000;               /* undo/apply chip waits this long for the second tap */

/* ---------- card ---------- */

const CSS = STAGE_CSS + NIGHT_CSS + `
:host { cursor: default; -webkit-tap-highlight-color: transparent; }
.stage {
  --time: #ffffff; --tshadow: ${tokens.tshadow}; --timeshadow: ${tokens.tshadow}; --track: rgba(118,118,128,.3);
  --rain: ${tokens.rain}; --rain-bg: ${alpha(tokens.rain, .2)}; --rain-line: ${alpha(tokens.rain, .55)}; --timer: ${tokens.timer}; --alarm: ${tokens.timer};
  --sun: ${tokens.sun}; --moon: ${tokens.moon}; --cloud-b: ${tokens.cloudBack}; --cloud-f: ${tokens.cloudFront};
  font-family: "${FONT}", Roboto, sans-serif; font-weight: 500; color: var(--fg); line-height: normal;
}
/* night: warm grey, 30 % */
.stage.night {
  --time: rgba(214,206,192,.3); --glass-line: transparent; --tshadow: none; --timeshadow: none;
  --rain: ${nightTokens.fg}; --rain-bg: transparent; --rain-line: transparent; --timer: ${nightTokens.fg}; --alarm: ${nightTokens.fg}; --track: ${nightTokens.line};
  --sun: ${nightTokens.fg2}; --moon: ${nightTokens.fg2}; --cloud-b: ${nightTokens.fg2}; --cloud-f: ${nightTokens.fg};
}
.stage.night .pnl { border-color: ${nightTokens.line}; }
.stage.night .dot, .stage.night .ev .bar { background: var(--fg2) !important; }
.ts, .clock { text-shadow: var(--tshadow); }
.num { font-variant-numeric: tabular-nums; }
.top { position: absolute; left: 48px; right: 48px; top: 38px; display: flex; justify-content: space-between; align-items: center; z-index: 5; transition: opacity .4s; zoom: var(--u, 1); }
.status { display: flex; gap: 18px; min-height: 30px; }
.status svg { width: 40px; height: 40px; }
svg.ln { fill: none; stroke: var(--fg); stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
${iconCss('.wi', { sun: 'var(--sun)', moon: 'var(--moon)', cloudBack: 'var(--cloud-b)', cloudFront: 'var(--cloud-f)', rain: 'var(--rain)' })}
.wi { flex: none; }
/* the clock keeps its place however many chips there are; details: time and date left, panels right */
.clock, .ctx-layer { position: absolute; left: 0; right: 0; top: 0; display: flex; flex-direction: column; align-items: center; transform-origin: 0 0; transform: translate(0, var(--cy, ${CLOCK_Y}px)) scale(1); transition: transform .6s cubic-bezier(.2,.8,.2,1), opacity .3s; pointer-events: none; }
.clock { z-index: 2; }
.ctx-layer { z-index: 4; }
.date { display: flex; align-items: center; gap: 16px; font-size: 36px; font-weight: 500; zoom: var(--u, 1); white-space: nowrap; transition: opacity .3s; }
.date .wi { width: 44px; height: 44px; }
.date .tmp { color: var(--fg2); }
.ctx-layer .date { visibility: visible; opacity: 0; pointer-events: auto; }
.spacer { visibility: hidden; }
.time { font-size: var(--ts, 300px); font-weight: 600; color: var(--time); line-height: .92; margin-top: 8px; white-space: nowrap; text-shadow: var(--timeshadow); }
.time .d { display: inline-block; width: var(--dw, .6em); text-align: center; }
.time .c { display: inline-block; width: var(--cw, .3em); text-align: center; position: relative; top: -.06em; }
/* 12-hour day period: small, top-aligned, hangs right of the centred digits (room reserved in _fitTime) */
.time { position: relative; }
.time .ap { position: absolute; left: 100%; top: .17em; margin-left: ${AP_GAP}em; font-size: ${AP_SIZE}em; line-height: 1; letter-spacing: .01em; color: var(--fg2); }
/* chips: one row, as many as fit, each as wide as its content; title over value, icon and text centred */
.ctx { display: flex; justify-content: center; gap: 16px; margin-top: 44px; width: fit-content; max-width: calc(var(--sw, 1280px) - 96px); min-height: 96px; pointer-events: auto; zoom: var(--u, 1); }
.chip { flex: none; display: flex; align-items: center; justify-content: center; gap: 14px; min-width: 300px; height: 96px; padding: 0 26px; border: 0; border-radius: 48px; font: inherit; text-align: left; color: var(--fg); text-shadow: none; cursor: pointer; -webkit-tap-highlight-color: transparent;
  background: rgba(35,37,37,.52); -webkit-backdrop-filter: blur(7px); backdrop-filter: blur(7px); box-shadow: inset 0 0 0 1.25px rgba(255,255,255,.22), 0 6px 22px rgba(0,0,0,.27); }
.stage.night .chip { background: transparent; -webkit-backdrop-filter: none; backdrop-filter: none; box-shadow: none; }
.chip.music { padding: 0 26px 0 14px; }
.chip .mini { width: 72px; height: 72px; border-radius: 50%; flex: none; display: grid; place-items: center; background: rgba(255,255,255,.14) center / cover no-repeat; }
.chip .mini svg { width: 34px; height: 34px; fill: none; stroke: var(--fg); stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
.stage.night .chip .mini { opacity: .25; }
.chip .ic { width: 44px; height: 44px; flex: none; display: grid; place-items: center; }
.chip .tx { min-width: 0; flex: 0 1 auto; display: grid; gap: 2px; }
.chip .t, .chip .v { display: block; font-size: 28px; line-height: 1.2; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.chip .t { font-weight: 600; }
.chip .v { font-weight: 400; color: rgba(255,255,255,.78); }
.chip .v.tm { font-weight: 600; color: var(--timer); }
.stage.night .chip .v { color: var(--fg); }
.chip svg.ln { width: 40px; height: 40px; flex: none; }
.chip.hint .dot { background: var(--fg); }
.stage.night .chip.hint { display: none; }
.chip .dot { width: 16px; height: 16px; border-radius: 50%; }
.chip .ring { width: 44px; height: 44px; transform: rotate(-90deg); flex: none; }
.chip .ring circle { fill: none; stroke-width: 3.75; }
/* details: chips and the small weather leave, the clock moves left, the date stands centred above it */
.stage.detail .ctx-layer { opacity: 0; pointer-events: none; }
.stage.detail .ctx-layer .ctx, .stage.detail .ctx-layer .date { pointer-events: none; }
.stage.detail .clock { transform: translate(var(--dx, 0px), var(--dy, 0px)) scale(var(--ds, .6)); }
.stage.detail .clock .date { opacity: 0; }
.ddate { position: absolute; left: ${DETAIL_LEFT}px; top: ${DETAIL_DATE_TOP}px; width: var(--dw-px, 540px); z-index: 3; text-align: center; font-size: 32px; line-height: 44px; font-weight: 500; white-space: nowrap; text-shadow: var(--tshadow); opacity: 0; pointer-events: none; transition: opacity .3s; zoom: var(--u, 1); }
.stage.detail .ddate { opacity: 1; transition-delay: .2s; }
.panels { position: absolute; right: 40px; top: 50%; width: 580px; display: grid; grid-template-columns: minmax(0, 1fr); gap: 18px; transform: translate(60px, -50%); opacity: 0; pointer-events: none; transition: opacity .45s, transform .6s cubic-bezier(.2,.8,.2,1); z-index: 5; zoom: var(--u, 1); }
.stage.narrow .panels { left: 40px; right: 40px; top: auto; bottom: 48px; width: auto; transform: translate(0, 60px); }
.stage.narrow.detail .panels { transform: none; }
.stage.detail .panels { opacity: 1; transform: translate(0, -50%); pointer-events: auto; }
.pnl { position: relative; border-radius: ${tokens.radius}; padding: 24px 32px; background: var(--glass); border: 1px solid var(--glass-line); box-shadow: var(--shadow); }
.chev { width: 24px; height: 24px; flex: none; fill: none; stroke: var(--fg2); stroke-width: 2.4; stroke-linecap: round; stroke-linejoin: round; }
.pnl > .chev { position: absolute; top: 26px; right: 28px; }
.head { display: flex; align-items: center; justify-content: space-between; height: 27px; margin: 0 -4px 8px 0; font-size: 20px; font-weight: 500; letter-spacing: .06em; text-transform: uppercase; color: var(--fg2); }
.pw-top { display: flex; align-items: center; gap: 14px; height: 76px; }
.pw-temp { font-size: 76px; line-height: .9; letter-spacing: -.02em; }
.pw-temp sup { font-size: 34px; vertical-align: top; position: relative; top: 4px; letter-spacing: 0; }
.pw-hl { margin-left: auto; margin-right: 32px; text-align: right; font-size: 22px; color: var(--fg2); line-height: 1.3; }
.pw-hl .pct { margin-left: 10px; color: var(--rain); font-weight: 600; }
.pw-say { font-size: 26px; line-height: 34px; margin-top: 12px; }
.ev { display: flex; gap: 16px; padding: 11px 0; min-width: 0; }
.ev + .ev { border-top: 1px solid var(--glass-line); }
.ev .bar { width: 6px; border-radius: 3px; flex: none; }
.ev .t1 { font-size: 30px; line-height: 36px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ev .t2 { font-size: 25px; line-height: 31px; margin-top: 1px; color: rgba(235,235,245,.76); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.stage.night .ev .t2 { color: var(--fg2); }
.ev-none { font-size: 25px; color: var(--fg2); }
.measure { position: absolute; visibility: hidden; white-space: nowrap; font-size: 200px; font-weight: 600; left: -9999px; top: 0; }
`;

const HTML = `
<div class="bg"><img alt=""></div><div class="vig"></div>
<div class="stage">
  <div class="top ts"><div></div><div class="status"></div></div>
  <div class="clock"><div class="date"></div><div class="time"></div></div>
  <div class="ctx-layer"><div class="date dtap" data-go="weather">&nbsp;</div><div class="time spacer"></div><div class="ctx"></div></div>
  <div class="ddate"></div>
  <div class="panels ts"><div class="pnl p-wx" data-go="weather"></div><div class="pnl" data-go="calendar"><div class="head"><span></span>${CHEV}</div><div class="p-ev"></div></div></div>
  <span class="measure"></span>
</div>`;


export class ClockCard extends StageCard {
  set hass(h) {
    this._hass = h;
    if (this.$) this.$.stage.style.setProperty('--u', this._uiScale);
  }

  connectedCallback() {
    super.connectedCallback();
    if (!this.shadowRoot) this._build();
    this._setDetail(false);           /* after a view change always come back with closed details */
    this._tick();
    this._iv = setInterval(() => this._tick(), 1000);
    connect(this, () => this._fitStage());
    this._loadFont();
    fadeIn(this.$.stage, true);
  }
  disconnectedCallback() {
    super.disconnectedCallback();
    this._setDetail(false);
  }

  get _uiScale() { return uiScale(this._hass, this._cfg); }

  _build() {
    loadFont();
    const root = this.attachShadow({ mode: 'open' });
    root.innerHTML = '<style>' + CSS + '</style>' + HTML;
    const q = s => root.querySelector(s);
    this.$ = {
      stage: q('.stage'), bgImg: q('.bg img'), dtap: q('.dtap'), status: q('.status'),
      date: q('.clock .date'), time: q('.clock .time'), spacer: q('.ctx-layer .time'), ctx: q('.ctx'),
      pwx: q('.p-wx'), peh: q('.head span'), pev: q('.p-ev'), measure: q('.measure'), ddate: q('.ddate'),
    };
    setBackground(this.$.bgImg, this._cfg);
    this.$.stage.style.setProperty('--u', this._uiScale);
    this._last = {}; this._cache = null;
    this._bindGestures(root);
  }

  _fitStage() {
    if (!this.$ || !fitStage(this, this.$.stage, true)) return;
    const sw = this.$.stage.offsetWidth;
    this.$.stage.classList.toggle('narrow', sw < 1280); this.$.stage.style.setProperty('--sw', sw + 'px'); this.$.stage.style.setProperty('--cy', sw < 1280 ? (this.$.stage.offsetHeight / 2 - 252.5).toFixed(1) + 'px' : CLOCK_Y + 'px');
    if (sw !== this._sw) { this._sw = sw; this._fitTime(); if (this._last) this._last.chips = null; if (this._cache) this._cache.sig = null; }
    this._layout();
  }

  _loadFont() {
    const fit = () => { try { this._fitTime(); } catch (e) { /* not measurable yet */ } };
    fit();
    /* with Inter loaded: time again, and the chips are measured again (they were fitted with the fallback font) */
    const loaded = () => { fit(); if (this._last) this._last.chips = null; if (this._cache) this._cache.sig = null; this._tick(); };
    if (document.fonts && document.fonts.load) document.fonts.load('600 200px "' + FONT + '"').then(loaded, loaded);
  }
  /* fixed width time: measure the widest digit, "00:00" fits into the stage width minus 160 */
  _fitTime() {
    const m = this.$.measure;
    let dw = 0;
    '0123456789'.split('').forEach(d => { m.textContent = d; dw = Math.max(dw, m.offsetWidth); });
    m.textContent = ':';
    const cw = m.offsetWidth;
    if (!dw) return;
    const dEm = dw / 200 - TIME_TRACK, cEm = cw / 200 - TIME_TRACK, total = 4 * dEm + cEm;
    const st = this.$.stage.style;
    st.setProperty('--dw', dEm.toFixed(3) + 'em');
    st.setProperty('--cw', cEm.toFixed(3) + 'em');
    /* a 12-hour day period hangs right of the centred digits: half the digits plus the period must fit in half the stage width minus 40 */
    const ap = this._ap ? AP_GAP + AP_EM : 0, sw = this._sw || 1280;
    st.setProperty('--ts', Math.min(TIME_MAX, (sw - 160) / total, (sw / 2 - 40) / (total / 2 + ap)).toFixed(1) + 'px');
    this._layout();
  }

  /* details: the time shrinks to DETAIL_TIME_PX and moves to the left edge (the clock scales around its top left
     corner); the date line above it gets the width of the shrunk time */
  _layout() {
    const tm = this.$.time, st = this.$.stage.style;
    if (!tm.offsetHeight) return;
    const ds = DETAIL_TIME_PX / parseFloat(getComputedStyle(tm).fontSize);
    st.setProperty('--ds', ds.toFixed(4));
    st.setProperty('--dx', (DETAIL_LEFT - ds * tm.offsetLeft).toFixed(1) + 'px');
    st.setProperty('--dy', (DETAIL_DATE_TOP + DETAIL_TIME_GAP - ds * tm.offsetTop).toFixed(1) + 'px');
    st.setProperty('--dw-px', (ds * tm.offsetWidth).toFixed(1) + 'px');
  }

  /* date and current weather in one line above the time; the copy in the chip layer takes the tap (→ weather view) */
  _dateLine() {
    const html = '<span>' + (this._dateText || '') + '</span>' + (this._wxHtml || '');
    this._set('date', this.$.date, html);
    this._set('dtap', this.$.dtap, html);
    this._set('ddate', this.$.ddate, this._dateText || '');
  }

  /* ---------- interaction ---------- */
  _go(view) { if (window[DOMAIN] && window[DOMAIN].navigate) window[DOMAIN].navigate(view); }
  _setDetail(on) {
    /* closing is checked by _tick every second against _detailUntil (more robust than a single timer) */
    this._detail = on;
    this._detailUntil = on ? Date.now() + returnMs(this._hass) : 0;
    if (this.$) this.$.stage.classList.toggle('detail', on);
  }
  _bindGestures(root) {
    this._gesturesOff = gestures(root, this, {
      down: () => { if (this._detail) this._setDetail(true); },
      double: () => this._setDetail(false),
      tap: e => {
        const el = e.composedPath().find(x => x && x.dataset && x.dataset.go);
        if (el) { this._go(el.dataset.go); return; }
        this._setDetail(!this._detail);
      },
    });
    /* hint chip with a confirm action (e.g. undo a calendar change): the first tap asks for 5 s, the second one
       acts. Taps on it do not reach the gestures (two taps would be a double tap → clock); hold stays microphone */
    let downAt = 0;
    this.$.ctx.addEventListener('pointerdown', () => { downAt = Date.now(); });
    this.$.ctx.addEventListener('click', e => {
      /* pending reminder chip: one tap confirms it (it disappears with the next timer sensor update) */
      const done = e.composedPath().find(x => x && x.dataset && x.dataset.done);
      if (done && Date.now() - downAt < 600) {
        e.stopPropagation();
        call('timer_cancel', { timer_id: done.dataset.done });
        return;
      }
      const el = e.composedPath().find(x => x && x.dataset && x.dataset.confirm);
      if (!el || Date.now() - downAt >= 600) return;
      e.stopPropagation();
      const key = el.dataset.confirm;
      if (this._confirm && this._confirm.key === key && Date.now() <= this._confirm.until) {
        /* the chip names its own action (`domain.service` and data) */
        const act = confirmCall(this._hints || [], key);
        if (act) callDomain(this._hass, ...act);
        this._confirm = null;
      } else this._confirm = { key, until: Date.now() + CONFIRM_MS };
      if (this._cache) this._cache.hsig = null;
      this._tick();
    });
  }

  /* ---------- data ---------- */
  _tick() {
    try {
      const h = this._hass;
      if (!this.$) return;
      if (this._detail && Date.now() > this._detailUntil) this._setDetail(false);
      if (!h) return;
      const lang = language(this._cfg, h);
      const h12 = hour12(h), loc = locale(lang);
      if (!this._z || this._z.lang !== lang || this._z.hour12 !== h12 || this._z.loc !== loc) {
        const z = timeHelpers(h, lang);
        this._z = Object.assign(z, { lang, loc });
        this._fmt = {
          hm: new Intl.DateTimeFormat(loc, { hour: 'numeric', minute: '2-digit', hour12: h12, timeZone: z.tz }),
          date: new Intl.DateTimeFormat(locale(lang), { weekday: 'long', day: 'numeric', month: 'long', timeZone: z.tz }),
        };
        this._last = {}; if (this._cache) this._cache.sig = null;
        const ap = !!this._fmt.hm.resolvedOptions().hour12;
        if (ap !== this._ap) { this._ap = ap; this._fitTime(); }
      }
      const z = this._z, f = this._fmt, src = sources(), cfg = this._cfg;
      const now = new Date();
      applyNight(this, this.$.stage);

      /* time + date */
      const hm = f.hm.format(now);
      if (hm !== this._last.hm) {
        this._last.hm = hm;
        const html = clockTimeHtml(f.hm.formatToParts(now));
        this.$.time.innerHTML = html; this.$.spacer.innerHTML = html;
        this._dateText = esc(f.date.format(now));
        this._dateLine();
      }

      /* weather, events and panels only when the minute or the data change (else ~300 date formats per second);
         every second only the timer countdown */
      const muteId = window[DOMAIN] && window[DOMAIN].config && window[DOMAIN].config.mute;
      const mute = muteId && h.states[muteId];
      const lu = id => (id && h.states[id] || {}).last_updated;
      const sig = [hm, lu(src.weather), lu(src.calendar), lu('sun.sun'), mute && mute.state].join('|');
      const fresh = !this._cache || this._cache.sig !== sig;
      if (fresh) {
        const wm = weatherModel(h, now, src.weather);
        const night = isNight(wm, z, now);
        const temp = wm.temp != null ? Math.round(wm.temp) : null;
        this._wxHtml = icon(wm.state, 44, { night, sunAtNight: true }) + '<span class="tmp num">' + (temp != null ? temp + '°' : '–') + '</span>';
        this._dateLine();
        this._set('status', this.$.status, mute && mute.state === 'on' ? MIC_OFF : '');
        const today = wm.daily.find(x => z.dayKey(new Date(x.t)) === z.dayKey(now));
        const rain = rainChip(wm.hours, now, z.hour, displayOption(cfg, 'rain_ahead_h', DEFAULTS.rain_ahead_h), lang);
        const cal = (src.calendar && h.states[src.calendar] || {}).attributes || {};
        const events = normalizeEvents(cal.events, now, z.dayKey);
        this._cache = Object.assign(this._cache || {}, { sig, events, rain, colors: cal.colors || {} });
        const sentence = rainSentence(wm.hours, now, z, today && today.mm != null ? Number(today.mm) : 0, null, lang);
        this._set('pwx', this.$.pwx, weatherPanelHtml({ state: wm.state, temp, night, today, sentence, pct: rainPct(sentence.win, rainThreshold(cfg)), lang, hass: h }));
        const head = t('clock.upNext', null, lang);
        if (this.$.peh.textContent !== head) this.$.peh.textContent = head;
        this._set('pev', this.$.pev, eventsPanelHtml(events, now, z, f.hm.format, lang));
      }

      /* timers and alarms of the device */
      const raw = deviceTimers(h);
      /* music chip: recompute when a speaker changes, and every second while it is shown (gone 20 s after pause) */
      const speakers = ((src.speakers && h.states[src.speakers] || {}).attributes || {}).speakers || [];
      const msig = speakers.map(l => { const x = h.states[l.id]; return x ? x.state + (x.attributes.media_title || '') + (x.attributes.group_members || []).join() : ''; }).join('|');
      const musicNew = msig !== this._cache.msig || this._musicShown;
      if (this._confirm && Date.now() > this._confirm.until) { this._confirm = null; this._cache.hsig = null; }
      const hints = src.hints.flatMap(id => ((h.states[id] || {}).attributes || {}).chips || []);
      this._hints = hints;
      const hsig = JSON.stringify(hints);
      const hintsNew = hsig !== this._cache.hsig; this._cache.hsig = hsig;
      this._cache.msig = msig;
      if (fresh || raw.length || this._cache.timersRaw !== raw || musicNew || hintsNew) {
        this._cache.timersRaw = raw;
        const timers = raw.map(x => ({
          id: x.id, kind: x.kind, status: x.status, name: x.name || '', exp: new Date(x.expires), start: new Date(x.created), orig: new Date(x.original_expires || x.expires), rest: x.remaining,
        })).filter(x => !isNaN(x.exp));
        this._renderChips(now, lang, hints, speakers, timers);
      }
    } catch (e) {
      if (!this._errShown) { this._errShown = true; console.error('clock card', e); }
    }
  }

  /* set only when changed (else taps get lost) */
  _set(key, el, html) {
    if (this._last[key] === html) return;
    this._last[key] = html;
    el.innerHTML = html;
    if (key === 'date' || key === 'dtap' || key === 'pwx') { this._centerIcon(el); if (document.fonts) document.fonts.ready.then(() => this._centerIcon(el)); }
  }

  /* move the weather icon vertically onto the middle of the digits (icons fill their 17 box differently) */
  _centerIcon(el) {
    try {
      const svg = el.querySelector('svg.wi'), tx = el.querySelector('span, .pw-temp');
      const digits = tx ? tx.textContent.replace(/[^0-9]/g, '') : '';
      if (!svg || !digits) return;
      svg.style.transform = '';
      const k = svg.getBoundingClientRect().height / svg.height.baseVal.value;   /* screen px per CSS px (stage scaled) */
      if (!k) return;
      let top = 1e9, bottom = -1e9;
      svg.querySelectorAll('path').forEach(p => { const r = p.getBoundingClientRect(); top = Math.min(top, r.top); bottom = Math.max(bottom, r.bottom); });
      const probe = document.createElement('span');
      probe.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline';
      tx.insertBefore(probe, tx.firstChild);
      const baseline = probe.getBoundingClientRect().top;
      probe.remove();
      const cs = getComputedStyle(tx), ctx = document.createElement('canvas').getContext('2d');
      ctx.font = cs.fontWeight + ' ' + cs.fontSize + ' ' + cs.fontFamily;
      const height = ctx.measureText(digits).actualBoundingBoxAscent * k;
      svg.style.transform = 'translateY(' + ((baseline - height / 2 - (top + bottom) / 2) / k).toFixed(2) + 'px)';
    } catch (e) { /* not measurable */ }
  }

  _renderChips(now, lang, hints, speakers, timers) {
    const h = this._hass, cfg = this._cfg, z = this._z;
    /* music: playing, or until 20 s after pause, but only if this card saw it playing (after an HA restart/reconnect
       the player switches to idle/paused with the old title, that is no pause) */
    const mid = pickPlayer(speakers, h.states), ms = mid && h.states[mid];
    if (ms && ms.state === 'playing') this._played = { id: mid, t: +now };
    this._musicShown = !!(ms && ms.attributes.media_title && (ms.state === 'playing' || (this._played && this._played.id === mid && now - this._played.t < MUSIC_LINGER_MS)));
    let music = null;
    if (this._musicShown) {
      const ma = ms.attributes;
      const where = ((ma.group_members || []).length ? ma.group_members : [mid]).map(x => (speakers.find(l => l.id === x) || {}).name || x).join(' + ');
      music = { id: mid, attrs: ma, playing: ms.state === 'playing', where };
    }
    const build = short => buildChips({
      now, lang, hm: this._fmt.hm.format, dayKey: z.dayKey, weekday: z.weekday,
      events: this._cache.events, rain: this._cache.rain, timers, usage: usageInfo(h.states, cfg.usage, lang), music,
      hints, colors: this._cache.colors, confirm: this._confirm && this._confirm.key, reminderCalendar: cfg.reminder_calendar,
      eventAheadMin: displayOption(cfg, 'event_ahead_min', DEFAULTS.event_ahead_min), reminderAheadH: displayOption(cfg, 'reminder_ahead_h', DEFAULTS.reminder_ahead_h),
      short,
    });
    const list = build(this._applied);
    const sig = list.map(c => c.sig).join('|');
    if (sig !== this._last.chips) {
      this._last.chips = sig;
      this._fitRow(build(null), build, lang);
    }
    const shown = this._shown.map(c => list.find(x => x.sig === c.sig) || c);
    const els = this.$.ctx.children;
    shown.forEach((c, i) => {
      const el = els[i]; if (!el) return;
      const d = el.querySelector('[data-dyn]'); if (d && d.textContent !== c.dyn) d.textContent = c.dyn;
      const r = el.querySelector('[data-ring]'); if (r && c.ring) r.setAttribute('stroke-dasharray', c.ring);
    });
  }

  /* Chips in one row with their full titles. A title that is cut off: setting `chip_titles` = ai → the model's short
     form (asked once per title, cached here and in the integration); then less important chips leave (down to
     MIN_CHIPS); what is still too long ends at a word with "…". Chips that fit keep their full title. */
  _fitRow(full, build, lang) {
    const ctx = this.$.ctx;
    /* one row: natural widths, else short chips keep theirs and the long ones share the rest (shareWidth); a chip
       that would get narrower than CHIP_MIN does not fit (the least important leaves) */
    const place = () => {
      /* +1: offsetWidth is rounded, a chip half a pixel too narrow would cut its title with "…" */
      const els = [...ctx.children].filter(el => el.offsetWidth), natural = els.map(el => el.offsetWidth + 1);
      const widths = shareWidth(natural, (this._sw || 1280) - 96 - CHIP_GAP * Math.max(0, els.length - 1), CHIP_MIN);
      if (widths) els.forEach((el, i) => { el.style.width = widths[i] + 'px'; });
      return widths;
    };
    /* dropCut: a title that does not fit pushes out less important chips, down to MIN_CHIPS */
    const fit = (list, dropCut) => {
      const shown = fitChips(list, l => {
        ctx.innerHTML = chipsHtml(l);
        if (!place()) return 2;
        return dropCut && l.length > MIN_CHIPS && this._cut().length ? 2 : 1;
      });
      ctx.innerHTML = chipsHtml(shown);
      applyCovers(ctx);
      place();
      return shown;
    };
    this._applied = null;
    const ovd = window[DOMAIN], ai = ovd && ovd.config && ovd.config.chip_titles === 'ai' && ovd.shortTitles;
    let shown;
    if (ai) {   /* the model's short forms first, only then fewer chips */
      fit(full, false);
      this._short = this._short || new Map();
      this._asked = this._asked || new Set();
      const shownNow = [...ctx.children].map(el => el.dataset.text);
      const cut = this._cut().map(i => shownNow[i]).filter(Boolean);
      const known = new Map(cut.filter(t => this._short.has(t)).map(t => [t, this._short.get(t)]));
      if (known.size) this._applied = known;
      shown = fit(known.size ? build(known) : full, true);
      const ask = cut.filter(t => !this._short.has(t) && !this._asked.has(t));
      if (ask.length) {
        ask.forEach(t => this._asked.add(t));
        ovd.shortTitles(ask, lang).then(found => {
          const got = Object.entries(found || {});
          got.forEach(([t, v]) => this._short.set(t, v));
          if (got.length && this._last) this._last.chips = null;   /* fit again with the short forms */
        }, err => console.warn(`${DOMAIN}: short titles`, err && err.message));
      }
    } else shown = fit(full, true);
    this._shown = shown;
    this._wordEnd();
  }

  /* a title that still does not fit ends at its last whole word with "…"; the chip then shrinks to the shorter title */
  _wordEnd() {
    this._cut().forEach(i => {
      const el = this.$.ctx.children[i], t = el.querySelector('.t'), words = t.textContent.split(' ');
      while (words.length > 1 && t.scrollWidth > t.clientWidth + 1) {
        words.pop();
        t.textContent = words.join(' ').replace(/[\s,:;(–-]+$/, '') + ' \u2026';
      }
      if (words.length > 1) el.style.width = '';
    });
  }

  /* indexes of the shown chips whose title is cut off */
  _cut() {
    return [...this.$.ctx.children].map((el, i) => { const t = el.querySelector('.t'); return t && t.scrollWidth > t.clientWidth + 1 ? i : -1; }).filter(i => i >= 0);
  }

}

export const TAG = registerCard(import.meta.url, 'clock', ClockCard);
