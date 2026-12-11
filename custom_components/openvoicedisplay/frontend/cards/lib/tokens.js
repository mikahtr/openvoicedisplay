// SPDX-License-Identifier: AGPL-3.0-only
/* Design tokens of the shipped cards (pure, re-exported by ../base.js). */

/** Day colours. Keys: fg, fg2, glass, line, shadow, tshadow, radius (panels on the 1280 × 800 stage), timer, rain, sun, moon, cloudBack, cloudFront,
 *  calendarDefault (colour of a calendar without its own colour). */
export const tokens = Object.freeze({
  fg: '#ffffff', fg2: 'rgba(235,235,245,.62)',
  glass: 'rgba(18,18,20,.55)', line: 'rgba(255,255,255,.15)', shadow: '0 4px 18px rgba(0,0,0,.3)', tshadow: '0 1px 12px rgba(0,0,0,.25)',
  radius: '35px', timer: '#ff9f0a',
  rain: '#4fb3ff', sun: '#fdd93c', moon: '#fcf497', cloudBack: '#d4d4d4', cloudFront: '#f9f9f9',
  calendarDefault: '#d4d4d4',
});

/** Night palette (display mode `night`): warm grey. Keys: fg, fg2, line. */
export const nightTokens = Object.freeze({ fg: 'rgba(214,206,192,.225)', fg2: 'rgba(214,206,192,.15)', line: 'rgba(214,206,192,.075)' });

/**
 * Colour with opacity.
 * @param {string} hex `#rrggbb`
 * @param {number} a opacity 0…1
 * @returns {string} e.g. `alpha('#30b3ff', .2)` → `'rgba(48,179,255,.2)'`
 */
export const alpha = (hex, a) => 'rgba(' + [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16)).join(',') + ',' + String(a).replace(/^0\./, '.') + ')';
