import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { t, locale, hour12, language, extend, missingKeys, LANGUAGES } from './i18n.js';

test('every key is present in de and en', () => {
  assert.deepEqual(LANGUAGES, ['de', 'en']);
  assert.deepEqual(missingKeys(), []);
});

test('every literal t() key used by a card exists in de and en', () => {
  const dir = new URL('.', import.meta.url), files = [...readdirSync(dir), ...readdirSync(new URL('visual/', dir)).map(f => 'visual/' + f), ...readdirSync(new URL('lib/', dir)).map(f => 'lib/' + f)]
    .filter(f => f.endsWith('.js'));
  const known = JSON.parse(readFileSync(new URL('../texts/en.json', import.meta.url), 'utf8'));
  const missing = [];
  for (const f of files) {
    for (const [, key] of readFileSync(new URL(f, dir), 'utf8').matchAll(/\bt\(\s*'([a-zA-Z]+\.[\w.]*\w)'/g)) if (!(key in known)) missing.push(f + ': ' + key);
  }
  assert.deepEqual(missing, []);
});

test('t fills placeholders and falls back to en, then to the key', () => {
  assert.equal(t('rain.until', { t: '17 h' }, 'de'), 'Regnet noch bis etwa 17 h.'); // german-ok
  assert.equal(t('rain.until', { t: '17:00' }, 'en'), 'Rain until about 17:00.');
  assert.equal(t('rain.until', {}, 'de'), 'Regnet noch bis etwa {t}.'); // german-ok
  assert.equal(t('cond.sunny', null, 'fr'), 'Sunny');
  assert.equal(t('nope.key', null, 'de'), 'nope.key');
});

test('extend adds a card namespace; missingKeys reports gaps', () => {
  extend({ de: { 'test.a': 'A {n}', 'test.b': 'B' }, en: { 'test.a': 'a {n}' } });
  assert.equal(t('test.a', { n: 2 }, 'de'), 'A 2');
  assert.equal(t('test.b', null, 'en'), 'test.b');
  assert.deepEqual(missingKeys('test.'), ['en:test.b']);
  extend({ en: { 'test.b': 'b' } });
  assert.deepEqual(missingKeys(), []);
});

test('language: card config → household (device option) → hass.config.language → hass.language → en; locale', () => {
  const saved = globalThis.window;
  try {
    globalThis.window = { openvoicedisplay: { config: { language: 'de' } } };
    assert.equal(language({ language: 'en-US' }, { language: 'de' }), 'en');
    assert.equal(language({}, { language: 'en' }), 'de');
    globalThis.window = { openvoicedisplay: { config: {} } };
    assert.equal(language(undefined, { language: 'de-AT' }), 'de');
    assert.equal(language(undefined, { language: 'fr' }), 'en');
    assert.equal(language(undefined, { language: 'en', config: { language: 'de' } }), 'de'); // HA's language beats the browser user's
    assert.equal(language(), 'en');
    assert.equal(t('cond.sunny'), 'Sunny');
    globalThis.window = { openvoicedisplay: { config: { language: 'de' } } };
    assert.equal(t('cond.sunny'), 'Sonnig');
    assert.equal(locale(), 'de');
  } finally {
    globalThis.window = saved;
  }
  assert.equal(locale('de'), 'de');
  assert.equal(locale('en'), 'en');
  assert.equal(locale('xx'), 'en');
});

test('texts/*.json: sorted keys, same placeholders in de and en', async () => {
  const { readFile } = await import('node:fs/promises');
  const load = async l => JSON.parse(await readFile(new URL('../texts/' + l + '.json', import.meta.url), 'utf8'));
  const [de, en] = [await load('de'), await load('en')];
  assert.deepEqual(Object.keys(de), Object.keys(de).sort());
  assert.deepEqual(Object.keys(en), Object.keys(de));
  const ph = s => (s.match(/\{\w+\}/g) || []).sort();
  for (const k of Object.keys(de)) assert.deepEqual(ph(en[k]), ph(de[k]), k);
});

const withConfig = (config, fn) => {
  const saved = globalThis.window;
  try { globalThis.window = { openvoicedisplay: { config } }; fn(); } finally { globalThis.window = saved; }
};
const clock = (hass, loc, d = new Date('2026-10-10T19:05:00Z')) =>
  new Intl.DateTimeFormat(loc, { hour: 'numeric', minute: '2-digit', hour12: hour12(hass), timeZone: 'Europe/Berlin' }).format(d);

test('hour12: config 12/24 wins; auto/missing = Intl default of the household locale, never the HA user profile', () => {
  withConfig({ time_format: '12' }, () => {
    assert.equal(hour12(), true);
    assert.match(clock({}, 'en-US'), /9:05\s?PM/);
  });
  withConfig({ time_format: '24' }, () => { assert.equal(hour12(), false); assert.equal(clock({}, 'de-DE'), '21:05'); });
  withConfig({ time_format: 'auto' }, () => {
    assert.equal(hour12({ locale: { time_format: '12' } }), undefined);
    assert.equal(clock({ locale: { time_format: '12' } }, 'de-DE'), '21:05');
    assert.equal(hour12(), undefined);
  });
  withConfig({}, () => assert.equal(hour12({ locale: { time_format: '12' } }), undefined));
});

test('locale: config override when its language matches, else the table', () => {
  withConfig({ locale: 'de-AT' }, () => { assert.equal(locale('de'), 'de-AT'); assert.equal(locale('en'), 'en'); });
  withConfig({ locale: 'en-US' }, () => assert.equal(locale('en'), 'en-US'));
  withConfig({}, () => assert.equal(locale('de'), 'de'));
});

test('common.notSetUp in de and en', () => {
  assert.equal(t('common.notSetUp', null, 'en'), 'Not set up yet – Settings → OpenVoiceDisplay → Features');
  assert.equal(t('common.notSetUp', null, 'de'), 'Noch nicht eingerichtet – Einstellungen → OpenVoiceDisplay → Funktionen'); // german-ok
});
