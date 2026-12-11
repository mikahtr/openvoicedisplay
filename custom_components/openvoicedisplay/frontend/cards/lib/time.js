// SPDX-License-Identifier: AGPL-3.0-only
import { hour12 } from '../i18n.js';

/* Time helpers in HA's time zone (pure, re-exported by ../base.js). formatToParts keeps them independent of the
   browser's text format. */

/**
 * @typedef {Object} TimeHelpers
 * @property {boolean|undefined} hour12 12/24 h choice (see i18n.hour12), undefined = Intl default of the locale
 * @property {string|undefined} tz HA time zone (`hass.config.time_zone`), undefined = browser zone
 * @property {(f: Intl.DateTimeFormat, d: Date, type: string) => string} part one formatToParts value ('' if absent)
 * @property {(d: Date) => string} weekday short weekday in the locale (`Sa.` / `Sat`)
 * @property {(d: Date) => number} hour hour 0…23 in tz
 * @property {(d: Date) => string} dayKey `YYYY-MM-DD` in tz (sortable, compare with < >)
 */

/**
 * Time helpers for HA's time zone.
 * @param {{config?: {time_zone?: string}}} hass
 * @param {string} [loc] Intl locale for weekday names (base passes `locale()`), default the runtime's locale
 * @returns {TimeHelpers}
 */
export function timeHelpers(hass, loc) {
  const tz = (hass && hass.config && hass.config.time_zone) || undefined;
  const fH = new Intl.DateTimeFormat('en-US', { hour: 'numeric', hour12: false, timeZone: tz });
  const fDay = new Intl.DateTimeFormat('en-US', { year: 'numeric', month: '2-digit', day: '2-digit', timeZone: tz });
  const fWd = new Intl.DateTimeFormat(loc, { weekday: 'short', timeZone: tz });
  const part = (f, d, type) => { const p = f.formatToParts(d).filter(x => x.type === type); return p.length ? p[0].value : ''; };
  return {
    tz, part, hour12: hour12(hass),
    weekday: d => fWd.format(d),
    hour: d => parseInt(part(fH, d, 'hour'), 10) % 24,
    dayKey: d => part(fDay, d, 'year') + '-' + ('0' + part(fDay, d, 'month')).slice(-2) + '-' + ('0' + part(fDay, d, 'day')).slice(-2),
  };
}

/**
 * HTML of the big clock time: digits in fixed-width cells (`.d`), the separator (`.c`) and, in 12-hour locales, the
 * day period (AM/PM, any language) as a small `.ap` that hangs outside the centred digits. Spaces around the day period
 * are dropped; other literal characters become separators.
 * @param {Intl.DateTimeFormatPart[]} parts `formatToParts` of an hour/minute format
 * @returns {string}
 */
export function clockTimeHtml(parts) {
  let digits = '', period = '';
  for (const p of parts) {
    if (p.type === 'dayPeriod') period = p.value;
    else if (p.type === 'literal') { if (p.value.trim()) digits += '<span class="c">' + p.value.trim() + '</span>'; }
    else digits += p.value.split('').map(c => '<span class="d">' + c + '</span>').join('');
  }
  return digits + (period ? '<span class="ap">' + period + '</span>' : '');
}

/**
 * Hour-and-minute format: in a 12-hour locale the hour without a leading zero (8:30 PM), else two digits (08:30).
 * @param {string|undefined} loc Intl locale
 * @param {boolean|undefined} h12 12/24 h choice, undefined = the locale's default
 * @param {string|undefined} tz time zone
 * @returns {Intl.DateTimeFormat}
 */
export function hmFormat(loc, h12, tz) {
  const numeric = new Intl.DateTimeFormat(loc, { hour: 'numeric', minute: '2-digit', hour12: h12, timeZone: tz });
  return numeric.resolvedOptions().hour12 ? numeric : new Intl.DateTimeFormat(loc, { hour: '2-digit', minute: '2-digit', hour12: h12, timeZone: tz });
}

/**
 * A time as HTML with the 12-hour day period in `<small>` (as the units of the timers), for large numbers.
 * @param {Intl.DateTimeFormat} f
 * @param {Date} d
 * @returns {string}
 */
export function timeWithSmallPeriod(f, d) {
  return f.formatToParts(d).map(p => p.type === 'dayPeriod' ? '<small>' + p.value + '</small>' : p.type === 'literal' && !p.value.trim() ? '' : p.value).join('');
}
