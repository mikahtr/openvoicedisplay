// SPDX-License-Identifier: AGPL-3.0-only
/* Chip logic of the clock card (pure, DOM-free): events, rain, usage, music player, the chip list, its ranking
   and fitting into one row. Exported for the clock and its tests. */
import { t, esc, calendarColor } from '../base.js';

/* Line icons: triangle-alert and check from Lucide (ISC, see NOTICE); alarm clock and drop own. */
const DISMISS = '<svg class="ln" viewBox="0 0 24 24"><path d="M18 6 6 18M6 6l12 12"/></svg>';
const ALARM_ICON = '<svg class="ln" viewBox="0 0 24 24" style="stroke:var(--alarm)"><circle cx="12" cy="13" r="7.5"/><path d="M12 9.5V13l2.5 1.5M5 4 2.5 6.5M19 4l2.5 2.5"/></svg>';
const WARN = '<svg class="ln" viewBox="0 0 24 24" style="stroke:var(--k)"><path d="M10.3 3.9 2.2 18a2 2 0 0 0 1.7 3h16.2a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/></svg>';
const NOTE = '<svg viewBox="0 0 24 24"><path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/></svg>';
const DROP = s => '<svg viewBox="0 0 12 12" width="' + s + '" height="' + s + '"><path fill="var(--rain)" d="M6 .8C4.4 3.2 2.4 5.4 2.4 7.6a3.6 3.6 0 0 0 7.2 0C9.6 5.4 7.6 3.2 6 .8z"/></svg>';

/**
 * @typedef {Object} ClockEvent
 * @property {boolean} allDay
 * @property {string} key day key `YYYY-MM-DD` (sort key)
 * @property {Date} start
 * @property {Date} [end] (timed events)
 * @property {string} title
 * @property {string} location first line/part of the location ('' for all-day events)
 * @property {string} [color]
 */
/**
 * Upcoming events of the calendar sensor (`events[].{start,end,title,location,color}`), sorted by day, all-day first,
 * then by start. Ongoing multi-day all-day events and ended timed events are dropped.
 * @param {Object[]} raw
 * @param {Date} now
 * @param {(d: Date) => string} dayKey
 * @returns {ClockEvent[]}
 */
export function normalizeEvents(raw, now, dayKey) {
  const today = dayKey(now), out = [];
  (Array.isArray(raw) ? raw : []).forEach(e => {
    if (/^\d{4}-\d{2}-\d{2}$/.test(String(e.start))) {
      if (String(e.start) < today) return;
      const [y, m, d] = String(e.start).split('-').map(Number);
      out.push({ allDay: true, key: String(e.start), start: new Date(y, m - 1, d), title: e.title, location: '', color: e.color });
    } else {
      const s = new Date(e.start), en = new Date(e.end);
      if (isNaN(s) || en <= now) return;
      out.push({ allDay: false, key: dayKey(s), start: s, end: en, title: e.title, location: String(e.location || '').split(/\n|,/)[0].trim(), color: e.color });
    }
  });
  out.sort((a, b) => a.key < b.key ? -1 : a.key > b.key ? 1 : (a.allDay ? -1 : b.allDay ? 1 : a.start - b.start));
  return out;
}

/**
 * Rain chip text: first wet hour within `aheadH` hours ("Rain from 17:00", "Rain until 18:00", "Raining") or null.
 * @param {import('./lib/weather.js').Hour[]} hours WeatherModel.hours
 * @param {Date} now
 * @param {(d: Date) => number} hourOf
 * @param {number} aheadH
 * @param {string} lang
 * @returns {string|null}
 */
export function rainChip(hours, now, hourOf, aheadH, lang) {
  const ahead = hours.filter(x => x.time.getTime() <= now.getTime() + aheadH * 3600e3);
  const firstWet = ahead.findIndex(x => x.wet);
  if (firstWet < 0) return null;
  if (firstWet === 0 || ahead[firstWet].time <= now) {
    let end = firstWet;
    while (end + 1 < ahead.length && ahead[end + 1].wet) end++;
    return end + 1 < ahead.length ? t('clock.rainUntil', { h: hourOf(ahead[end + 1].time) }, lang) : t('clock.raining', null, lang);
  }
  return t('clock.rainFrom', { h: hourOf(ahead[firstWet].time) }, lang);
}

/**
 * Usage chip data from the card option `usage` or null (no option, sensor missing, level `ok`/unmapped).
 * @param {Object} states hass.states
 * @param {{entity: string, attribute: string, levels?: Object<string,string>}|undefined} usage
 * @param {string} lang
 * @returns {{level: string, text: string, color: string, amount: string, money?: boolean}|null}
 */
export function usageInfo(states, usage, lang) {
  const st = usage && usage.entity && usage.attribute && states[usage.entity];
  const raw = st && st.attributes && st.attributes[usage.attribute];
  if (!raw) return null;
  const level = usage.levels ? usage.levels[raw] : raw;
  if (!level || level === 'ok') return null;
  const n = Number(st.state) || 0;
  const money = st.attributes.unit_of_measurement === 'USD';
  const amount = money ? '$' + n.toFixed(2)
    : n >= 1e6 ? t('clock.usage.millions', { n: (n / 1e6).toFixed(1).replace('.', t('num.decimal', null, lang)) }, lang)
      : t('clock.usage.thousands', { n: Math.round(n / 1000) }, lang);
  const key = 'clock.usage.' + level, text = t(key, null, lang);
  const info = { level, text: text === key ? t('clock.usage.other', null, lang) : text, color: level === 'warn' || level === 'notice' ? '#ff9f0a' : '#ff453a', amount };
  if (money) info.money = true;
  return info;
}

/**
 * Player for the music chip: first speaker (with an active queue) that plays, else paused, else idle with a title
 * (some players report pause as idle). Grouped players resolve to the group leader.
 * @param {{id: string}[]} speakers attribute `speakers` of the speakers sensor
 * @param {Object} states hass.states
 * @returns {string|null} media player entity id
 */
export function pickPlayer(speakers, states) {
  const st = id => states[id];
  for (const test of [x => x.state === 'playing', x => x.state === 'paused', x => x.state === 'idle' && x.attributes.media_title]) {
    const found = speakers.find(l => st(l.id) && st(l.id).attributes.active_queue && test(st(l.id)));
    if (found) return (st(found.id).attributes.group_members || [])[0] || found.id;
  }
  return null;
}

/**
 * Countdown text `m:ss` / `h:mm:ss`.
 * @param {number} left seconds
 * @returns {string}
 */
export const countdown = left => Math.floor(left / 3600)
  ? Math.floor(left / 3600) + ':' + ('0' + Math.floor(left % 3600 / 60)).slice(-2) + ':' + ('0' + left % 60).slice(-2)
  : Math.floor(left / 60) + ':' + ('0' + left % 60).slice(-2);

/**
 * Text for an event that starts in `min` minutes (`in 45 min`, `in 2 h`, `now`).
 * @param {number} min
 * @param {string} lang
 */
export const startsIn = (min, lang) => min > 0 ? (min < 60 ? t('clock.inMin', { n: min }, lang) : t('clock.inHours', { n: Math.round(min / 60) }, lang)) : t('clock.now', null, lang);

/**
 * The service call of the hint chip with this `confirm` id: `[domain, service, data]`.
 * @param {(string|Object)[]} hints
 * @param {string} id
 * @returns {[string, string, Object]|undefined}
 */
export function confirmCall(hints, id) {
  const act = (hints.find(c => c && c.confirm && c.confirm.id === id) || {}).confirm;
  const [domain, service] = ((act && act.service) || '').split('.');
  return domain && service ? [domain, service, act.data || {}] : undefined;
}

/**
 * @typedef {Object} Chip
 * @property {string} sig change signature
 * @property {string} kind usage | music | timer | hint | event | rain | alarm | reminder
 * @property {string} [cls] extra class
 * @property {string} k accent colour (CSS)
 * @property {string} [go] view opened by a tap
 * @property {string} [confirm] id of the hint chip's `confirm` action (asks for a second tap)
 * @property {string} [done] timer id of a pending reminder, confirmed by a tap
 * @property {string} html
 * @property {string} [dyn] text of the `[data-dyn]` part (updated every second without rebuilding)
 * @property {string} [ring] stroke-dasharray of the timer ring
 * @property {boolean} [early] hint chip shown ahead of time (only while there is room)
 */
/**
 * Chip list, most important first (RANK): pending reminders, timers, usage, events, all-day events, alarms, reminders,
 * hints, rain, music, early hints.
 * @param {Object} o
 * @param {Date} o.now
 * @param {string} o.lang
 * @param {(d: Date) => string} o.hm `HH:MM` in HA's zone
 * @param {(d: Date) => string} o.dayKey
 * @param {(d: Date) => string} o.weekday
 * @param {ClockEvent[]} o.events
 * @param {string|null} o.rain rain chip text
 * @param {{id: string, kind: string, status: string, name: string, exp: Date, start: Date, orig: Date}[]} o.timers
 * @param {ReturnType<usageInfo>} [o.usage]
 * @param {{id: string, attrs: Object, playing: boolean, where: string}|null} [o.music] chip player
 * @param {(string|Object)[]} [o.hints] hint chips (`text, calendar, early, event, confirm: {id, service, data, ask}`)
 * @param {Object<string,string>} [o.colors] calendar name → colour
 * @param {string} [o.confirm] key of the chip waiting for its second tap
 * @param {string} [o.reminderCalendar]
 * @param {number} o.eventAheadMin
 * @param {number} o.reminderAheadH
 * @returns {Chip[]}
 */
export function buildChips(o) {
  const { now, lang } = o, list = [], tr = (k, v) => t(k, v, lang);
  /* one chip: icon, then title over value (the value is updated every second when it is `dyn`) */
  const chip = (c, ic, title, value, extra) => Object.assign(c, { title, value, dyn: c.dyn ? value : undefined,
    html: ic + '<span class="tx"><span class="t">' + esc(title) + '</span>'
      + (value ? '<span class="v' + (c.vcls ? ' ' + c.vcls : '') + '"' + (c.dyn ? ' data-dyn' : '') + '>' + esc(value) + '</span>' : '') + '</span>' + (extra || '') });
  const box = inner => '<span class="ic">' + inner + '</span>';
  const dot = color => box('<span class="dot" style="background:' + color + '"></span>');
  /* o.short: original title → {title, side} from the model, only for titles that did not fit (see _renderChips) */
  const short = text => (o.short && o.short.get(text)) || null;
  const name = text => (short(text) || {}).title || text;
  if (o.usage) {
    const u = o.usage;
    list.push(chip({ sig: 'usage' + u.level, kind: 'usage', cls: 'usage', k: u.color, dyn: true, vcls: 'num' }, box(WARN), u.text, tr(u.money ? 'clock.usage.today' : 'clock.usage.tokens', { n: u.amount })));
  }
  if (o.music) {
    const m = o.music, ma = m.attrs, radio = /:\/\/radio\//.test(ma.media_content_id || '');
    const title = radio ? (ma.media_album_name || ma.media_title) : ma.media_title;
    const who = radio ? (ma.media_album_name ? ma.media_title : '') : ma.media_artist;
    const value = m.playing ? who || '' : tr('clock.paused');
    const cover = ma.entity_picture ? '<span class="mini" data-cover="' + esc(ma.entity_picture) + '"></span>' : '<span class="mini">' + NOTE + '</span>';
    list.push(chip({ sig: 'music' + m.id + title + value + m.playing + ma.entity_picture, kind: 'music', go: 'music', cls: 'music', k: 'var(--fg)', keep: m.playing }, cover, title, value));
  }
  o.timers.filter(x => x.kind === 'timer' && x.exp > now).sort((a, b) => a.exp - b.exp).forEach((x, i) => {
    const paused = x.status === 'paused';
    const left = paused ? Math.max(0, x.rest || 0) : Math.max(0, Math.round((x.exp - now) / 1000));
    const total = Math.max(1, (x.orig - x.start) / 1000);
    const C = 2 * Math.PI * 11.25, p = Math.min(1, left / total);
    list.push(chip({ sig: 'timer' + i + x.name + (paused ? 'paused' + left : ''), text: x.name, kind: 'timer', go: 'alarm', k: 'var(--timer)', dyn: !paused, vcls: paused ? 'num' : 'num tm', ring: (C * p).toFixed(1) + ' ' + C.toFixed(1) },
      box('<svg class="ring" viewBox="0 0 30 30"><circle cx="15" cy="15" r="11.25" stroke="var(--track)"/><circle data-ring cx="15" cy="15" r="11.25" stroke="var(--timer)" stroke-linecap="round"/></svg>'),
      name(x.name) || tr('clock.timer'), tr('clock.left', { t: countdown(left) }) + (paused ? ' · ' + tr('clock.paused') : '')));
  });
  const colors = o.colors || {};
  const calColor = name => colors[name] ? calendarColor({ color: colors[name] }) : 'var(--fg)';
  const rColor = calColor(o.reminderCalendar);
  const today = o.dayKey(now), tomorrow = o.dayKey(new Date(now.getTime() + 864e5));
  const dayNote = d => { const k = o.dayKey(d); return k === today ? '' : k === tomorrow ? tr('clock.tomorrowShort') : o.weekday(d); };
  const when = d => (dayNote(d) ? dayNote(d) + ' ' : '') + o.hm(d);
  /* fired reminders nobody confirmed yet (name, time, X): a tap confirms them (timer_cancel) */
  o.timers.filter(x => x.kind === 'reminder' && x.status === 'pending').sort((a, b) => a.exp - b.exp).forEach(r => {
    list.push(chip({ sig: 'pending' + r.id + r.name + rColor, text: r.name, kind: 'reminder', cls: 'pending', done: r.id, k: rColor, vcls: 'num' }, dot(rColor), name(r.name) || tr('clock.reminder'), when(r.exp), DISMISS));
  });
  /* events: timed ones of today (counting down from eventAheadMin, gone 5 min after the start), irregular ones (title
     only once in the loaded days) already the day before, all-day ones of today last; '' = no chip */
  const count = {};
  o.events.forEach(e => { count[e.title] = (count[e.title] || 0) + 1; });
  const eventWhen = e => {
    const k = e.key, min = Math.round((e.start - now) / 6e4);
    if (e.allDay) return k === today ? tr('clock.todayShort') : '';
    if (k === today) return min < -5 ? '' : min <= o.eventAheadMin ? startsIn(min, lang) : tr('clock.atTime', { t: o.hm(e.start) });
    return k === tomorrow && count[e.title] === 1 ? tr('clock.tomorrowShort') + ' ' + o.hm(e.start) : '';
  };
  /* a hint about an event (`event` = its title) is left out while that event has its own chip */
  const eventChips = new Set(o.events.filter(e => eventWhen(e)).map(e => e.title));
  (o.hints || []).forEach((c, i) => {
    if (c && c.event && eventChips.has(c.event)) return;
    const confirm = typeof c === 'string' ? '' : (c.confirm && c.confirm.id) || '';
    const asking = confirm && o.confirm === confirm;
    const text = asking ? c.confirm.ask || '' : name(typeof c === 'string' ? c : c.text);
    const color = typeof c === 'string' ? 'var(--fg)' : calColor(c.calendar);
    list.push(chip({ sig: 'hint' + i + text + color, text: asking ? '' : typeof c === 'string' ? c : c.text, kind: 'hint', go: confirm ? '' : 'calendar', confirm, cls: 'hint', k: color, early: !!c.early }, dot(color), text, asking ? tr('clock.tapAgain') : undefined));
  });
  o.events.forEach(e => {
    const k = e.key, when = eventWhen(e);
    if (!when) return;
    const c = short(e.title) || { title: e.title, side: '' };
    list.push(chip({ sig: 'event' + e.title + e.start.getTime(), text: e.title, kind: 'event', cls: e.allDay ? 'allday' : k === today ? '' : 'tomorrow', go: 'calendar', k: calendarColor(e), dyn: true, vcls: 'num' },
      dot(calendarColor(e)), c.title, (c.side ? c.side + ' ' : '') + when));
  });
  if (o.rain) list.push(chip({ sig: 'rain' + o.rain, kind: 'rain', go: 'weather', cls: 'rain', k: 'var(--rain)', vcls: 'num' }, box(DROP(36)), tr('clock.rain'), o.rain));
  o.timers.filter(x => x.kind === 'alarm' && x.exp > now).sort((a, b) => a.exp - b.exp).forEach(a => {
    list.push(chip({ sig: 'alarm' + a.exp.getTime() + a.name, text: a.name, kind: 'alarm', go: 'alarm', k: 'var(--alarm)', vcls: 'num' }, box(ALARM_ICON), name(a.name) || tr('clock.alarm'), when(a.exp)));
  });
  o.timers.filter(x => x.kind === 'reminder' && x.status !== 'pending' && x.exp > now &&x.exp - now <= o.reminderAheadH * 36e5).sort((a, b) => a.exp - b.exp).forEach(r => {
    list.push(chip({ sig: 'reminder' + r.exp.getTime() + r.name + rColor, text: r.name, kind: 'reminder', go: 'alarm', k: rColor, vcls: 'num' }, dot(rColor), name(r.name) || tr('clock.reminder'), when(r.exp)));
  });
  list.forEach(c => { delete c.vcls; });
  return list.sort((a, b) => chipRank(a) - chipRank(b));
}

/* most important first: what needs a tap or runs out, then today's things, then extras */
/* events: timed ones of today, then all-day ones of today, then those of tomorrow */
export const RANK = { pending: 0, timer: 1, usage: 2, event: 3, allday: 3.3, tomorrow: 3.6, alarm: 4, reminder: 5, hint: 6, rain: 7, music: 8, early: 9 };
const chipRank = c => RANK[c.cls === 'pending' || c.cls === 'allday' || c.cls === 'tomorrow' ? c.cls : c.early ? 'early' : c.kind];

/**
 * The chips that fit into one row, by priority: as many as there is room for. Early hint chips leave first when
 * space runs out, then the least important; a chip marked `keep` (playing music) stays.
 * @param {Chip[]} list sorted by buildChips()
 * @param {(list: Chip[]) => number} rows rows the chip row needs for `list` (more than 1 = does not fit)
 * @returns {Chip[]}
 */
export function fitChips(list, rows) {
  let shown = list.slice();
  while (shown.length > 1 && rows(shown) > 1) {
    let i = shown.findLastIndex(x => x.early && !x.keep);
    if (i < 0) i = shown.findLastIndex(x => !x.keep);
    if (i < 0) break;
    shown = shown.filter((c, j) => j !== i);
  }
  return shown;
}

/**
 * Markup of the chip row (buttons).
 * @param {Chip[]} list
 * @returns {string}
 */
export const chipsHtml = list => list.map(c => '<button type="button" class="chip' + (c.cls ? ' ' + c.cls : '') + '" data-kind="' + c.kind + '"' + ' style="--k:' + c.k + '"'
  + (c.go ? ' data-go="' + c.go + '"' : '') + (c.text ? ' data-text="' + esc(c.text) + '"' : '') + (c.confirm ? ' data-confirm="' + esc(c.confirm) + '"' : '') + (c.done ? ' data-done="' + esc(c.done) + '"' : '')
  + '>' + c.html + '</button>').join('');

/**
 * Sets the cover images of the chips (`data-cover`) through the style property: a URL written into a style attribute
 * as markup can break out of it.
 * @param {ParentNode} root
 */
export function applyCovers(root) {
  root.querySelectorAll('[data-cover]').forEach(el => { el.style.backgroundImage = 'url(' + JSON.stringify(el.dataset.cover) + ')'; });
}

/**
 * Widths of the chips in a row of `avail` px: chips narrower than an equal share keep their natural width, the
 * wider ones share what is left equally (whole px). null when a chip would get less than `min`.
 * @param {number[]} natural natural widths, in row order
 * @param {number} avail width of the row without the gaps
 * @param {number} min smallest chip width
 * @returns {number[]|null}
 */
export function shareWidth(natural, avail, min) {
  const out = natural.slice(), open = natural.map((w, i) => i).sort((a, b) => natural[a] - natural[b]);
  let left = avail;
  while (open.length) {
    const share = Math.floor(left / open.length);
    if (natural[open[0]] > share) {
      if (share < min) return null;
      open.forEach(i => { out[i] = share; });
      return out;
    }
    const i = open.shift();
    left -= natural[i];
  }
  return out;
}

/**
 * Rain probability for the detail weather panel: highest `p` of the sentence window when an hour of it is wet and
 * that value reaches `min`, else null.
 * @param {{p?: number, wet?: boolean}[]} win rainSentence().win
 * @param {number} min rain threshold (%)
 * @returns {number|null}
 */
export function rainPct(win, min) {
  if (!win.some(h => h.wet)) return null;
  const p = Math.round(Math.max.apply(null, win.map(h => Number(h.p) || 0)));
  return p >= min ? p : null;
}
