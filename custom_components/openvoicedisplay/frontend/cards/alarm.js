// SPDX-License-Identifier: AGPL-3.0-only
/* openvoicedisplay alarm card (view `alarm`): timers, alarms and reminders of this display.
   One entry: big ring + delete button. Several: list, swipe right deletes. Expired: ringing screen with
   snooze / stop (service timer_stop), delete (service timer_cancel).
   Data: attribute `timers` of the device's timer sensor (base.timers()).
   Pure helpers are exported and tested in alarm.test.mjs; the element is only defined in a browser. */
import { DOMAIN } from '../lib.js';
import * as B from './base.js';
import { hmFormat, timeWithSmallPeriod } from './lib/time.js';

const { esc, t, language, locale } = B;


/* ---------- pure logic ---------- */

/** Kinds shown by the card: label key and colour variable. */
export const KINDS = {
  timer: { color: '--c-timer', label: 'alarm.timer' },
  alarm: { color: '--c-alarm', label: 'alarm.alarm' },
  reminder: { color: '--c-reminder', label: 'alarm.reminder' },
};

/**
 * Normalise the sensor's timers: known kinds only, no pending reminders (the clock chip shows them), not hidden, valid expiry; `ringing` becomes `expired`; sorted by expiry.
 * @param {Object[]} list `timers` attribute
 * @param {Set<string>} [hidden] ids deleted locally but still in the data
 * @returns {{id: string, kind: string, name: string, status: string, exp: Date, start: Date}[]}
 */
export function entries(list, hidden = new Set()) {
  return (list || []).filter(x => KINDS[x.kind] && x.status !== 'pending' && !hidden.has(x.id))
    .map(x => ({ id: x.id, kind: x.kind, name: x.name || '', status: x.status === 'ringing' ? 'expired' : x.status, exp: new Date(x.expires), start: new Date(x.created) }))
    .filter(x => !isNaN(x.exp))
    .sort((a, b) => a.exp - b.exp);
}

/**
 * Screen mode: an expired entry rings; else one active entry = `solo`, several = `list`, none = `empty`.
 * @param {ReturnType<typeof entries>} all
 * @returns {{mode: 'ringing'|'solo'|'list'|'empty', ringing: Object|undefined, active: Object[]}}
 */
export function chooseMode(all) {
  const ringing = all.find(x => x.status === 'expired');
  const active = all.filter(x => x.status !== 'expired');
  const mode = ringing ? 'ringing' : active.length === 1 ? 'solo' : active.length ? 'list' : 'empty';
  return { mode, ringing, active };
}

/** Signature of what the markup depends on (mode, ids, status); the numbers are updated in place. */
export const signature = ({ mode, ringing, active }) => mode + '|' + (ringing ? ringing.id : active.map(x => x.id + x.status).join(','));

/** Remaining seconds as `h:mm:ss` (from 1 h) or `m:ss`. */
export function remainingText(sec) {
  const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60, z = n => ('0' + n).slice(-2);
  return h ? h + ':' + z(m) + ':' + z(s) : m + ':' + z(s);
}

/**
 * Day label of an alarm: today / tomorrow, weekday / weekday, day.month.
 * @param {Date} d
 * @param {Date} now
 * @param {{z: import('./lib/time.js').TimeHelpers, wd: Intl.DateTimeFormat, dm: Intl.DateTimeFormat}} f
 * @param {string} [lang]
 */
export function dayLabel(d, now, f, lang) {
  const k = f.z.dayKey(d);
  if (k === f.z.dayKey(now)) return t('alarm.today', null, lang);
  if (k === f.z.dayKey(new Date(now.getTime() + 864e5))) return t('alarm.tomorrow', { wd: f.wd.format(d) }, lang);
  return f.wd.format(d) + ', ' + f.dm.format(d);
}

/** "in 5 min" / "in 2 h". */
export function inText(sec, lang) {
  const m = Math.round(sec / 60);
  return m < 60 ? t('alarm.inMin', { n: Math.max(1, m) }, lang) : t('alarm.inHour', { n: Math.round(m / 60) }, lang);
}

/** Set duration of a timer: "30 sec" / "10 min" / "1 h 30 min". */
export function durationText(entry, lang) {
  const sec = Math.round((entry.exp - entry.start) / 1000), m = Math.round(sec / 60);
  if (sec < 60) return t('alarm.durSec', { n: sec }, lang);
  if (m < 60) return t('alarm.durMin', { n: m }, lang);
  return m % 60 ? t('alarm.durHourMin', { h: Math.floor(m / 60), m: m % 60 }, lang) : t('alarm.durHour', { h: Math.floor(m / 60) }, lang);
}

/**
 * Texts of one entry: `big` (HTML, may contain `<small>`), `small` (plain), `p` ring progress 0…1 (remaining share),
 * `long` (solo timer of an hour or more, smaller digits).
 * @param {ReturnType<typeof entries>[number]} e
 * @param {Date} now
 * @param {'solo'|'list'} mode
 * @param {{hm: Intl.DateTimeFormat, z: Object, wd: Intl.DateTimeFormat, dm: Intl.DateTimeFormat}} f
 * @param {string} [lang]
 */
export function describe(e, now, mode, f, lang) {
  const sec = Math.max(0, Math.round((e.exp - now) / 1000));
  const p = Math.min(1, sec * 1000 / Math.max(1000, e.exp - e.start));
  const hm = f.hm.format(e.exp);
  let big, small;
  if (e.kind === 'timer') {
    big = mode === 'solo' || sec < 600 ? remainingText(sec)
      : sec < 3600 ? Math.ceil(sec / 60) + '<small>' + t('alarm.unitMin', null, lang) + '</small>'
        : Math.floor(sec / 3600) + ':' + ('0' + Math.floor(sec % 3600 / 60)).slice(-2) + '<small>' + t('alarm.unitHour', null, lang) + '</small>';
    small = (mode === 'list' ? t('alarm.timer', null, lang) + ' · ' : '') + (e.status === 'snoozed' ? t('alarm.snoozedUntil', { t: hm }, lang) : t('alarm.doneAt', { t: hm }, lang));
  } else {
    big = timeWithSmallPeriod(f.hm, e.exp);
    small = (mode === 'list' ? t(KINDS[e.kind].label, null, lang) + ' · ' : '') + (e.status === 'snoozed' ? t('alarm.snoozed', null, lang) + ' · ' : '')
      + dayLabel(e.exp, now, f, lang) + (mode === 'solo' ? ' · ' + inText(sec, lang) : '');
  }
  return { big, small, p, long: sec >= 3600 && e.kind === 'timer' };
}

/** Status line of the ringing screen: "Timer 10 min · for 0:42" / "Alarm 07:00 · for 0:42". */
export function ringingText(e, now, f, lang) {
  const what = e.kind === 'timer' ? durationText(e, lang) : f.hm.format(e.exp);
  return t('alarm.ringing', { kind: t(KINDS[e.kind].label, null, lang), what, since: remainingText(Math.max(0, Math.round((now - e.exp) / 1000))) }, lang);
}

/** Service call for a button: snooze/stop → timer_stop (stop returns to the home view after 10 s), delete → timer_cancel. */
export function serviceFor(action, id, deviceId) {
  if (action === 'delete') return ['timer_cancel', { timer_id: id }];
  if (action === 'snooze' || action === 'stop')
    return ['timer_stop', { device_id: deviceId, timer_ids: [id], snooze: action !== 'stop', return_after: action === 'stop' ? 10 : 0 }];
  return null;
}

/**
 * Label of the left button on the ringing screen: a timer gets "+5 min" (timer_stop with snooze extends it by
 * TIMER_EXTEND_MINUTES in const.py), alarms and reminders snooze.
 * @param {string} kind
 * @param {string} lang
 * @returns {string}
 */
export const snoozeLabel = (kind, lang) => t(kind === 'timer' ? 'alarm.plus5' : 'alarm.snooze', null, lang);

/* ---------- card ---------- */

const ln = (d, s, w) => '<svg viewBox="0 0 24 24" width="' + s + '" height="' + s + '" fill="none" stroke="var(--k)" stroke-width="' + (w || 2) + '" stroke-linecap="round" stroke-linejoin="round">' + d + '</svg>';
const ICON = {
  timer: s => ln('<path d="M6 2h12M6 22h12M7 2c0 5 10 5 10 10S7 17 7 22M17 2c0 5-10 5-10 10s10 5 10 10"/>', s, 1.8),
  alarm: s => ln('<circle cx="12" cy="13" r="7.5"/><path d="M12 9.5V13l2.5 1.5M5 4 2.5 6.5M19 4l2.5 2.5"/>', s, 1.8),
  reminder: s => ln('<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>', s, 1.8),
};
/* hourglass with sand of the ringing timer */
const HOURGLASS = s => ln('<path d="M6 2.5h12M6 21.5h12"/><path d="M7.5 2.5V6c0 2.6 2.1 4.2 3.5 5.2.6.4.6 1.2 0 1.6-1.4 1-3.5 2.6-3.5 5.2v3.5M16.5 2.5V6c0 2.6-2.1 4.2-3.5 5.2-.6.4-.6 1.2 0 1.6 1.4 1 3.5 2.6 3.5 5.2v3.5"/>'
  + '<path fill="var(--k)" stroke="none" d="M9.2 7.2h5.6c-.5 1.3-1.8 2.5-2.8 3.3-1-.8-2.3-2-2.8-3.3zM9 20.3c.3-1.9 1.7-3.2 3-3.8 1.3.6 2.7 1.9 3 3.8z"/><path stroke-width="1" d="M12 12.6v3.4"/>', s, 1.5);
const TRASH = '<svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M10 11v6M14 11v6M5 7l1 13h12l1-13M9 7V4h6v3"/></svg>';
const CROSS = '<svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>';

const CSS = B.STAGE_CSS + B.NIGHT_CSS + `
:host { -webkit-tap-highlight-color: transparent; }
.stage {
  --track: rgba(118,118,128,.3); --c-timer: ${B.tokens.timer}; --c-alarm: ${B.tokens.timer}; --c-reminder: ${B.tokens.timer}; --remove: #ff453a;
  font-family: "${B.FONT}", Roboto, sans-serif; color: var(--fg); line-height: normal;
}
.stage.night { --track: ${B.nightTokens.line}; --c-timer: ${B.nightTokens.fg}; --c-alarm: ${B.nightTokens.fg}; --c-reminder: ${B.nightTokens.fg}; }
.stage.night .pulse { animation: none; box-shadow: none; }
.stage.night .btn.stop { background: transparent; color: var(--fg); border: 1px solid var(--glass-line); }
.rb { font-variant-numeric: tabular-nums; }
.pnl { background: var(--glass); border: 1px solid var(--glass-line); box-shadow: var(--shadow); border-radius: ${B.tokens.radius}; }
.full { position: absolute; inset: 0; display: grid; place-items: center; text-align: center; }

/* one entry */
.ring { position: relative; width: 520px; height: 520px; display: grid; place-items: center; margin-top: -60px; }
.ring svg.r { position: absolute; inset: 0; transform: rotate(-90deg); }
.ring .nm { font-size: 40px; margin-bottom: 6px; max-width: 400px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ring .big { font-size: 150px; line-height: 1; letter-spacing: -.01em; text-shadow: 0 2px 30px rgba(0,0,0,.25); }
.ring .sub { font-size: 26px; color: var(--fg2); margin-top: 14px; }
.ring.long .big { font-size: 118px; }
.remove { position: absolute; left: 50%; bottom: 40px; transform: translateX(-50%); display: inline-flex; align-items: center; gap: 12px; height: 66px; padding: 0 30px 0 24px; border-radius: 999px; font-size: 26px; color: var(--fg); }

/* list */
.list { position: absolute; left: 52px; right: 52px; top: 50%; transform: translateY(-50%); max-height: 720px; padding: 6px 0; overflow: hidden; }
.scroll { max-height: 708px; overflow-y: auto; scrollbar-width: none; padding: 0 56px; }
.scroll::-webkit-scrollbar { display: none; }
.sw { position: relative; overflow: hidden; border-bottom: 1px solid var(--glass-line); touch-action: pan-y; transition: max-height .3s, opacity .3s; max-height: 200px; }
.sw:last-child { border-bottom: 0; }
.sw.gone { max-height: 0; opacity: 0; }
.away { position: absolute; inset: 0; display: flex; align-items: center; gap: 12px; padding-left: 8px; color: var(--remove); font-size: 24px; opacity: 0; }
.row { position: relative; display: grid; grid-template-columns: 76px 1fr auto; align-items: center; gap: 28px; padding: 26px 0; }
.row.back { transition: transform .25s ease-out; }
.mini { width: 76px; height: 76px; position: relative; display: grid; place-items: center; }
.mini svg.r { position: absolute; inset: 0; transform: rotate(-90deg); }
.row .t1 { font-size: 34px; font-weight: 500; line-height: 1.15; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.row .t2 { font-size: 21px; font-weight: 500; color: var(--fg2); margin-top: 2px; white-space: nowrap; }
.row .big { font-size: 72px; font-weight: 600; letter-spacing: -.02em; line-height: 1; text-align: right; }
.row .big small { font-size: 28px; font-weight: 500; margin-left: 2px; }
.ring .big small { font-size: .3em; font-weight: 500; margin-left: .08em; }

/* ringing */
.pulse { width: 300px; height: 300px; margin: 0 auto; border-radius: 50%; display: grid; place-items: center; border: 10px solid var(--k);
  box-shadow: 0 0 0 18px color-mix(in srgb, var(--k) 18%, transparent), 0 0 0 40px color-mix(in srgb, var(--k) 8%, transparent); animation: pulse 1.4s ease-in-out infinite; }
@keyframes pulse { 50% { box-shadow: 0 0 0 26px color-mix(in srgb, var(--k) 25%, transparent), 0 0 0 60px color-mix(in srgb, var(--k) 6%, transparent); } }
.ringing h3 { font-size: 64px; font-weight: 400; margin: 46px 0 4px; max-width: 1100px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ringing .since { font-size: 26px; color: var(--fg2); }
.btns { display: flex; gap: 28px; justify-content: center; margin-top: 40px; }
.btn { height: 96px; min-width: 300px; padding: 0 40px; border-radius: 999px; display: inline-flex; align-items: center; justify-content: center; font-size: 32px; color: var(--fg); }
.btn.stop { background: var(--k); color: #1b1203; font-weight: 500; }

/* empty */
.empty .pnl { padding: 54px 80px; }
.empty h3 { font-size: 44px; font-weight: 400; margin: 18px 0 8px; }
.empty p { font-size: 24px; color: var(--fg2); margin: 0; }
.empty .examples { display: flex; gap: 14px; justify-content: center; margin-top: 30px; }
.empty .examples span { font-size: 20px; padding: 8px 18px; border-radius: 999px; border: 1px solid var(--glass-line); color: var(--fg2); }
`;

export class AlarmCard extends B.StageCard {
  connectedCallback() {
    super.connectedCallback();
    if (!this.shadowRoot) this._build();
    this._sig = null;
    this._tick();
    this._iv = setInterval(() => this._tick(), 1000);
    B.connect(this, () => B.fitStage(this, this.$.stage));
    B.fadeIn(this.$.stage, true);
  }
  _build() {
    B.loadFont();
    const root = this.attachShadow({ mode: 'open' });
    root.innerHTML = '<style>' + CSS + '</style><div class="bg"><img alt=""></div><div class="vig"></div><div class="stage"></div>';
    this.$ = { stage: root.querySelector('.stage') };
    B.setBackground(root.querySelector('.bg img'), this._cfg);
    this._hidden = new Set();   /* deleted, but still in the data */
    this._gesturesOff = B.gestures(root, this, {
      tap: e => {
        const k = e.composedPath().find(el => el && el.dataset && el.dataset.do);
        if (k) this._do(k.dataset.do, k.dataset.id);
      },
    });
    this._swipe(root);
  }

  _do(action, id) {
    if (action === 'delete') { this._hidden.add(id); this._sig = null; }
    const c = serviceFor(action, id, window[DOMAIN].deviceId);
    if (c) B.call(c[0], c[1]);
    if (action === 'delete') this._tick();
  }

  /* swipe right deletes a row (from 35 % of its width) */
  _swipe(root) {
    let z = null, x0 = 0, y0 = 0, dx = 0, horizontal = null;
    root.addEventListener('pointerdown', e => {
      const sw = e.composedPath().find(el => el.classList && el.classList.contains('sw'));
      if (!sw) return;
      z = sw; x0 = e.clientX; y0 = e.clientY; dx = 0; horizontal = null;
      z.querySelector('.row').classList.remove('back');
    });
    root.addEventListener('pointermove', e => {
      if (!z) return;
      const mx = e.clientX - x0, my = e.clientY - y0;
      if (horizontal === null && Math.abs(mx) + Math.abs(my) > 10) horizontal = Math.abs(mx) > Math.abs(my);
      if (!horizontal) return;
      const s = this._scale || 1;
      dx = Math.max(0, mx / s);
      z.querySelector('.row').style.transform = 'translateX(' + dx + 'px)';
      z.querySelector('.away').style.opacity = Math.min(1, dx / 160);
    });
    const end = () => {
      if (!z) return;
      const row = z.querySelector('.row');
      if (horizontal && dx > z.clientWidth * 0.35) {
        row.classList.add('back'); row.style.transform = 'translateX(110%)';
        z.classList.add('gone');
        const id = z.dataset.id;
        setTimeout(() => this._do('delete', id), 250);
      } else {
        row.classList.add('back'); row.style.transform = ''; z.querySelector('.away').style.opacity = 0;
      }
      z = null;
    };
    ['pointerup', 'pointercancel'].forEach(type => root.addEventListener(type, end));
    this._swiping = () => !!z && !!horizontal;
  }

  _formats(lang) {
    const tz = (this._hass.config && this._hass.config.time_zone) || undefined, loc = locale(lang), h12 = B.hour12(this._hass), key = lang + '|' + tz + '|' + h12 + '|' + loc;
    if (!this._f || this._f.key !== key) {
      this._f = {
        key,
        hm: hmFormat(loc, h12, tz),
        wd: new Intl.DateTimeFormat(loc, { weekday: 'long', timeZone: tz }),
        dm: new Intl.DateTimeFormat(loc, { day: 'numeric', month: 'numeric', timeZone: tz }),
        z: B.timeHelpers(this._hass, lang),
      };
    }
    return this._f;
  }

  _tick() {
    try {
      const h = this._hass;
      if (!this.$ || !h) return;
      this._scale = this.$.stage.getBoundingClientRect().width / 1280;
      B.applyNight(this, this.$.stage);
      const lang = this._lang = language(this._cfg, h), f = this._formats(lang);
      const now = new Date(), state = chooseMode(entries(B.timers(h), this._hidden)), { mode, ringing, active } = state;
      const sig = signature(state);
      if (sig !== this._sig && !(this._swiping && this._swiping())) {
        this._sig = sig;
        this.$.stage.innerHTML = mode === 'ringing' ? this._htmlRinging(ringing) : mode === 'solo' ? this._htmlSolo(active[0])
          : mode === 'list' ? this._htmlList(active) : this._htmlEmpty();
      }
      (ringing ? [ringing] : active).forEach(e => this._values(e, now, mode, f));
    } catch (err) {
      if (!this._errShown) { this._errShown = true; console.error(`${DOMAIN} alarm card`, err); }
    }
  }

  _values(e, now, mode, f) {
    const el = this.$.stage.querySelector('[data-id="' + esc(e.id) + '"]');
    if (!el) return;
    const set = (k, html) => { const x = el.querySelector('[data-k="' + k + '"]'); if (x && x.innerHTML !== html) x.innerHTML = html; };
    if (mode === 'ringing') { set('since', esc(ringingText(e, now, f, this._lang))); return; }
    const d = describe(e, now, mode, f, this._lang);
    set('big', d.big); set('sub', esc(d.small));
    if (mode === 'solo') el.classList.toggle('long', d.long);
    const r = el.querySelector('[data-k="ring"]');
    if (r) { const U = Number(r.dataset.u); r.setAttribute('stroke-dasharray', (U * d.p).toFixed(1) + ' ' + U.toFixed(1)); }
  }

  _ringSvg(size, r, w) {
    const U = 2 * Math.PI * r;
    return '<svg class="r" viewBox="0 0 ' + size + ' ' + size + '"><circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" stroke="var(--track)" stroke-width="' + w + '"/><circle data-k="ring" data-u="' + U.toFixed(1) + '" cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" stroke="var(--k)" stroke-width="' + w + '" stroke-linecap="round" stroke-dasharray="0 ' + U.toFixed(1) + '"/></svg>';
  }
  _htmlSolo(e) {
    const kind = t(KINDS[e.kind].label, null, this._lang);
    return '<div class="full"><div class="ring" data-id="' + esc(e.id) + '" style="--k:var(' + KINDS[e.kind].color + ')">' + this._ringSvg(520, 244, 14)
      + '<div><div class="nm rb">' + esc(e.name || kind) + '</div><div class="big rb" data-k="big"></div><div class="sub rb" data-k="sub"></div></div></div></div>'
      + '<span class="remove pnl rb" data-do="delete" data-id="' + esc(e.id) + '">' + CROSS + esc(t('alarm.delete', { kind }, this._lang)) + '</span>';
  }
  _htmlList(list) {
    return '<div class="list pnl"><div class="scroll">' + list.map(e => {
      const k = KINDS[e.kind];
      return '<div class="sw" data-id="' + esc(e.id) + '" style="--k:var(' + k.color + ')"><div class="away">' + TRASH + esc(t('alarm.swipeDelete', null, this._lang)) + '</div><div class="row">'
        + '<div class="mini">' + (e.kind === 'timer' ? this._ringSvg(76, 30, 6) : ICON[e.kind](50)) + '</div>'
        + '<div style="min-width:0"><div class="t1">' + esc(e.name || t(k.label, null, this._lang)) + '</div><div class="t2 rb" data-k="sub"></div></div>'
        + '<div class="big rb" data-k="big"></div></div></div>';
    }).join('') + '</div></div>';
  }
  _htmlRinging(e) {
    const k = KINDS[e.kind], lang = this._lang;
    const title = e.kind === 'timer' ? (e.name ? t('alarm.timerDoneNamed', { name: e.name }, lang) : t('alarm.timerDone', null, lang)) : (e.name || t(k.label, null, lang));
    return '<div class="full ringing" data-id="' + esc(e.id) + '" style="--k:var(' + k.color + ')"><div>'
      + '<div class="pulse">' + (e.kind === 'timer' ? HOURGLASS(136) : ICON[e.kind](120)) + '</div>'
      + '<h3>' + esc(title) + '</h3><div class="since rb" data-k="since"></div>'
      + '<div class="btns"><span class="btn pnl" data-do="snooze" data-id="' + esc(e.id) + '">' + esc(snoozeLabel(e.kind, lang)) + '</span>'
      + '<span class="btn stop" data-do="stop" data-id="' + esc(e.id) + '">' + esc(t('alarm.stop', null, lang)) + '</span></div></div></div>';
  }
  _htmlEmpty() {
    const ex = Array.isArray(this._cfg.examples) ? this._cfg.examples : [t('alarm.example1', null, this._lang), t('alarm.example2', null, this._lang)];
    return '<div class="full empty" style="--k:var(--fg2)"><div class="pnl">' + ln('<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 1.5M9.5 2.5h5"/>', 64, 1.6)
      + '<h3>' + esc(t('alarm.emptyTitle', null, this._lang)) + '</h3><p>' + esc(t('alarm.emptyHint', null, this._lang)) + '</p><div class="examples">'
      + ex.map(x => '<span>' + esc(x) + '</span>').join('') + '</div></div></div>';
  }
}

B.registerCard(import.meta.url, 'alarm', AlarmCard, { name: 'Alarm', description: 'Timers and alarms for the display' });
