// SPDX-License-Identifier: AGPL-3.0-only
/* User-visible strings of the shipped cards (loaded from texts/de.json and texts/en.json) and the language/locale rules.
   Pure module: no DOM, no window access except `language()` reading window[DOMAIN] when it exists. */

import { DOMAIN } from '../lib.js';
import de from '../texts/de.json' with { type: 'json' };
import en from '../texts/en.json' with { type: 'json' };

/** Supported languages; anything else falls back to `en`. */
export const LANGUAGES = ['de', 'en'];


/* Values are templates with `{name}` placeholders (see t()). The tables live in ../texts/<lang>.json (flat keys,
   namespaced per card: `cond.*` weather conditions, `rain.*` rain sentence, `num.*` number format; sorted, one key per
   line). They are served next to this file by the panel static path. */
const TABLES = { de: { ...de }, en: { ...en } };

/**
 * Add strings at runtime (kept for cards that still define their own). Use one namespace per card and give every key in de and en.
 * @param {{de: Object<string,string>, en: Object<string,string>}} tables
 */
export function extend(tables) {
  for (const lang of LANGUAGES) Object.assign(TABLES[lang], tables[lang] || {});
}

/**
 * Keys present in one language but missing in another (for tests: must be empty).
 * @param {string} [prefix] only keys starting with this prefix
 * @returns {string[]} entries like `'en:clock.today'`
 */
export function missingKeys(prefix = '') {
  const all = new Set(LANGUAGES.flatMap(l => Object.keys(TABLES[l])).filter(k => k.startsWith(prefix)));
  return LANGUAGES.flatMap(l => [...all].filter(k => !(k in TABLES[l])).map(k => l + ':' + k));
}

/* 'de-AT' → 'de'; unknown → '' */
const normalize = lang => {
  const code = String(lang || '').slice(0, 2).toLowerCase();
  return LANGUAGES.includes(code) ? code : '';
};

/**
 * Language of a card: card config `language` → the household's (`window[DOMAIN].config.language`: OpenVoiceDisplay's setting,
 * else HA's configured language) → HA's configured language → the browser user's `hass.language` (last resort) → `en`.
 * @param {{language?: string}} [cfg] card config
 * @param {{language?: string}} [hass]
 * @returns {'de'|'en'}
 */
export function language(cfg, hass) {
  const ovd = typeof window !== 'undefined' ? window[DOMAIN] : undefined;
  return normalize(cfg && cfg.language) || normalize(ovd && ovd.config && ovd.config.language)
    || normalize(hass && hass.config && hass.config.language) || normalize(hass && hass.language) || 'en';
}

/**
 * Intl locale of a language: panel config `locale` (e.g. `de-DE`, from HA's language and country) when its language
 * part matches, else the bare language code (Intl picks the region).
 * @param {string} [lang] defaults to language()
 * @returns {string}
 */
export function locale(lang = language()) {
  const code = normalize(lang) || 'en', ovd = typeof window !== 'undefined' ? window[DOMAIN] : undefined;
  const set = ovd && ovd.config && ovd.config.locale;
  return typeof set === 'string' && set.slice(0, 2).toLowerCase() === code ? set : code;
}

/**
 * `hour12` option for Intl: panel config `time_format` (`12` / `24`); `auto` or missing → `undefined` = Intl default
 * of the household locale (language + HA's country). Never the kiosk user's profile or browser.
 * @returns {boolean|undefined}
 */
export function hour12() {
  const ovd = typeof window !== 'undefined' ? window[DOMAIN] : undefined;
  const f = String((ovd && ovd.config && ovd.config.time_format) || 'auto');
  return f === '12' ? true : f === '24' ? false : undefined;
}

/**
 * Translate. Missing key in `lang` → English → the key itself. `{name}` placeholders are filled from `vars`.
 * @param {string} key
 * @param {Object<string, string|number>} [vars]
 * @param {string} [lang] defaults to language()
 * @returns {string}
 */
export function t(key, vars, lang = language()) {
  const table = TABLES[normalize(lang) || 'en'];
  const s = key in table ? table[key] : key in TABLES.en ? TABLES.en[key] : key;
  return vars ? s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m)) : s;
}
