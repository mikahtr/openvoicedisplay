// SPDX-License-Identifier: AGPL-3.0-only
/* Detail panels of the clock card (weather, up next): markup only, exported for the clock and its tests. */
import { icon, esc, conditionText, calendarColor, t } from './base.js';

export const CHEV = '<svg class="chev" viewBox="0 0 24 24"><path d="M9 5l7 7-7 7"/></svg>';

/**
 * Markup of the weather panel: arrow, icon, temperature, condition and high/low (with the rain probability), sentence.
 * @param {Object} o
 * @param {string} o.state condition
 * @param {number|null} o.temp rounded °C
 * @param {boolean} o.night
 * @param {{max?: number, min?: number}|undefined} o.today today's daily item
 * @param {{head: string, win: Object[]}} o.sentence rainSentence()
 * @param {number|null} o.pct rainPct()
 * @param {Object} [o.hass] for HA's condition text
 * @param {string} o.lang
 * @returns {string}
 */
export function weatherPanelHtml(o) {
  const say = o.sentence.win.length ? o.sentence.head : '';
  const hl = o.today && o.today.max != null ? Math.round(o.today.max) + '° / ' + Math.round(o.today.min) + '°' : '';
  const pct = hl && o.pct != null ? '<span class="pct">' + t('clock.pct', { p: o.pct }, o.lang) + '</span>' : '';
  return CHEV + '<div class="pw-top">' + icon(o.state, 76, { night: o.night, sunAtNight: true }) + '<div class="pw-temp num">' + (o.temp != null ? o.temp : '–') + '<sup>°</sup></div><div class="pw-hl num">' + esc(conditionText(o.state, o.lang, o.hass)) + (hl ? '<br>' + hl + pct : '') + '</div></div>'
    + (say ? '<div class="pw-say">' + say + '</div>' : '');
}

/**
 * Markup of the "up next" panel: the next three events.
 * @param {ClockEvent[]} events
 * @param {Date} now
 * @param {{dayKey: (d: Date) => string, weekday: (d: Date) => string}} z
 * @param {(d: Date) => string} hm
 * @param {string} lang
 * @returns {string}
 */
export function eventsPanelHtml(events, now, z, hm, lang) {
  const tr = (k, v) => t(k, v, lang), today = z.dayKey(now), tomorrow = z.dayKey(new Date(now.getTime() + 864e5));
  const label = e => (e.key === today ? tr('clock.today') : e.key === tomorrow ? tr('clock.tomorrow') : z.weekday(e.start))
    + (e.allDay ? tr('clock.allDay') : (e.start <= now ? tr('clock.until', { t: hm(e.end) }) : tr('clock.at', { t: hm(e.start) })));
  const ev = events.slice(0, 3);
  return ev.length ? ev.map(e => '<div class="ev"><span class="bar" style="background:' + calendarColor(e) + '"></span><div style="min-width:0"><div class="t1">' + esc(e.title) + '</div><div class="t2 num">' + label(e) + (e.location ? ' · ' + esc(e.location) : '') + '</div></div></div>').join('')
    : '<div class="ev-none">' + tr('clock.noEvents') + '</div>';
}
