/* Calendar card (cards/calendar.js): pure parts. Expected texts are frozen outputs (frozen
   time, TZ Europe/Berlin). */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { missingKeys } from './i18n.js';
import { timeHelpers } from './lib/time.js';
import { addDays, hourMinute, withoutCountry, distribute, compactDays, calendarHtml } from './calendar.js';

globalThis.window = { openvoicedisplay: { config: { locale: 'en-GB' } } };   /* the panel's locale: English with a 24 h clock */
const z = timeHelpers({ config: { time_zone: 'Europe/Berlin' } }, 'de-DE');
const NOW = new Date('2026-10-10T20:30:00+02:00');
const at = s => new Date(s).toISOString();
const KEYS = [0, 1, 2, 3, 4].map(i => addDays('2026-10-10', i));
const view = list => Object.fromEntries(Object.entries(list).map(([k, evs]) => [k, evs.map(e => (e.all ? 'all ' : e.when + ' ') + e.title + (e.past ? ' (past)' : ''))]));

test('i18n: every calendar.* key in de and en', () => assert.deepEqual(missingKeys('calendar.'), []));

test('addDays across month end and DST change', () => {
  assert.equal(addDays('2026-10-31', 1), '2026-11-01');
  assert.equal(addDays('2026-10-24', 2), '2026-10-26');
  assert.equal(addDays('2026-03-28', 1), '2026-03-29');
});

test('hourMinute in HA time zone', () => {
  assert.equal(hourMinute(z, 'de')(new Date('2026-10-10T22:05:00Z')), '00:05');
  assert.equal(hourMinute(z, 'en')(new Date('2026-10-25T09:00:00Z')), '10:00');   /* after the switch to CET */
});

test('distribute: all-day ranges (end exclusive), timed, multi-day timed, past, sort order', () => {
  const events = [
    { start: '2026-10-11', end: '2026-10-13', title: 'Trip' },
    { start: '2026-10-12', title: 'One day' },
    { start: at('2026-10-11T08:00:00+02:00'), end: at('2026-10-11T16:30:00+02:00'), title: 'Work' },
    { start: at('2026-10-11T07:00:00+02:00'), end: at('2026-10-11T07:30:00+02:00'), title: 'Early' },
    { start: at('2026-10-09T18:00:00+02:00'), end: at('2026-10-10T19:00:00+02:00'), title: 'Since yesterday' },
    { start: at('2026-10-12T18:00:00+02:00'), end: at('2026-10-14T10:00:00+02:00'), title: 'Long' },
    { start: at('2026-10-10T23:00:00+02:00'), end: at('2026-10-11T00:00:00+02:00'), title: 'To midnight' },
    { start: at('2026-10-30T10:00:00+01:00'), title: 'Outside' },
    { start: 'garbage', title: 'Bad' }, null, { title: 'No start' },
  ];
  assert.deepEqual(view(distribute(events, KEYS, NOW, z, 'de')), {
    '2026-10-10': ['bis 19:00 Since yesterday (past)', '23:00 – 00:00 To midnight'],
    '2026-10-11': ['all Trip', '07:00 – 07:30 Early', '08:00 – 16:30 Work'],
    '2026-10-12': ['all Trip', 'all One day', 'ab 18:00 Long'],
    '2026-10-13': ['Ganztägig Long'], // german-ok
    '2026-10-14': ['bis 10:00 Long'],
  });
  const en = view(distribute(events, KEYS, NOW, z, 'en'));
  assert.deepEqual(en['2026-10-12'].slice(-1), ['from 18:00 Long']);
  assert.deepEqual(en['2026-10-13'], ['All day Long']);
  assert.deepEqual(en['2026-10-14'], ['until 10:00 Long']);
});

test('distribute keeps title, location, colour for the markup', () => {
  const d = distribute([{ start: '2026-10-10', title: 'A', location: 'L', color: '#123456' }], KEYS, NOW, z, 'de');
  assert.deepEqual(d['2026-10-10'][0], { all: true, title: 'A', location: 'L', color: '#123456', sort: '0' });
});

test('compactDays: up to 3 days, stops at 6 events, a started day stays complete', () => {
  const by = counts => Object.fromEntries(counts.map((n, i) => [KEYS[i], Array(n).fill({})]));
  assert.equal(compactDays(KEYS, by([2, 3, 1, 0, 0])), 3);
  assert.equal(compactDays(KEYS, by([0, 0, 0, 0, 0])), 3);
  assert.equal(compactDays(KEYS, by([6, 1, 1, 0, 0])), 1);
  assert.equal(compactDays(KEYS, by([4, 3, 5, 0, 0])), 2);
  assert.equal(compactDays(KEYS, by([7, 0, 0, 0, 0])), 1);
});

function hass(lang = 'de') {
  return {
    config: { time_zone: 'Europe/Berlin' }, language: lang,
    states: {
      'sensor.cal': { attributes: { days: 3, colors: {}, events: [
        { start: at('2026-10-11T08:00:00+02:00'), end: at('2026-10-11T09:00:00+02:00'), title: 'A <b> & "c"', location: 'Room & 1', color: '#7ed99b' },
        { start: '2026-10-12', end: '2026-10-13', title: 'Holiday' },
      ] } },
      'sensor.wx': { attributes: { daily: [{ t: at('2026-10-10T12:00:00+02:00'), c: 'rainy', max: 14.6, min: 8 }] } },
    },
  };
}
const SRC = { calendar: 'sensor.cal', weather: 'sensor.wx' };

test('calendarHtml: days from the sensor, today badge, escaping, colour, weather, compact count', () => {
  const { html, compact } = calendarHtml(hass(), NOW, {}, 'de', SRC);
  assert.equal((html.match(/class="vac-day/g) || []).length, 3);
  assert.equal(compact, 3);
  assert.match(html, /<div class="vac-day today"><div class="vac-date"><div class="vac-wd">Sa<span class="vac-today">Heute<\/span><\/div><div class="vac-num">10<\/div><div class="vac-mo">Okt<\/div>/); // german-ok
  assert.match(html, /<div class="vac-none">Keine Termine<\/div>/); // german-ok
  assert.match(html, /A &lt;b&gt; &amp; &quot;c&quot;/);
  assert.match(html, /Room &amp; 1/);
  assert.match(html, /style="background:#7ed99b"/);
  assert.match(html, /style="background:#d4d4d4"/);   /* no colour → default */
  assert.match(html, />08:00 – 09:00</);
  assert.match(html, />Ganztägig</); // german-ok
  assert.match(html, /<div class="vac-wx"><svg class="vac-wi"[^]*?<\/svg>15°<\/div>/);
  assert.match(html, /Weitere Tage<\/div><\/div><\/div>$/); // german-ok
});

test('calendarHtml: English texts', () => {
  const { html } = calendarHtml(hass('en'), NOW, {}, 'en', SRC);
  assert.match(html, /<div class="vac-wd">Sat<span class="vac-today">Today<\/span>/);
  assert.match(html, /<div class="vac-mo">Oct<\/div>/);
  assert.match(html, />No events</);
  assert.match(html, />All day</);
  assert.match(html, /More days</);
});

test('calendarHtml: sensor without state, no weather → 10 empty days', () => {
  const { html, compact } = calendarHtml(hass(), NOW, {}, 'de', { calendar: 'sensor.missing', weather: null });
  assert.equal((html.match(/class="vac-none"/g) || []).length, 10);
  assert.equal((html.match(/class="vac-wx"/g) || []).length, 0);
  assert.equal(compact, 3);
});

test('hourMinute: 12 h config, 24 h config, auto = locale default (not the HA user profile)', () => {
  const d = new Date('2026-10-10T19:05:00Z');
  const run = (config, hass) => {
    const saved = globalThis.window; globalThis.window = { openvoicedisplay: { config: { locale: 'en-GB', ...config } } };
    try { return hourMinute(timeHelpers({ config: { time_zone: 'Europe/Berlin' }, ...hass }, 'en-US'), 'en')(d); } finally { globalThis.window = saved; }
  };
  assert.match(run({ time_format: '12' }), /9:05\s?pm/i);
  assert.equal(run({ time_format: '24' }), '21:05');
  assert.equal(run({ time_format: 'auto' }, { locale: { time_format: '12' } }), '21:05');
  assert.equal(run({ time_format: 'auto' }, { locale: { time_format: 'language' } }), '21:05');
});

test('calendarHtml: no calendar source says not set up (de/en)', () => {
  assert.match(calendarHtml(hass(), NOW, {}, 'en', { calendar: null }).html, /Not set up yet – Settings → OpenVoiceDisplay → Features/);
  assert.match(calendarHtml(hass(), NOW, {}, 'de', {}).html, /Noch nicht eingerichtet – Einstellungen → OpenVoiceDisplay → Funktionen/); // german-ok
});

test('withoutCountry: the home country in the card language and in English, nothing without a country', () => {
  const run = (country, place, lang) => {
    const saved = globalThis.window; globalThis.window = { openvoicedisplay: { config: { country } } };
    try { return withoutCountry(place, lang); } finally { globalThis.window = saved; }
  };
  assert.equal(run('DE', 'Weg 1, 12345 Musterstadt, Deutschland', 'de'), 'Weg 1, 12345 Musterstadt'); // german-ok
  assert.equal(run('DE', 'Uni, Germany', 'de'), 'Uni');
  assert.equal(run('US', 'Main St, Springfield, United States', 'en'), 'Main St, Springfield');
  assert.equal(run('US', 'Main St, Germany', 'en'), 'Main St, Germany');   /* only the home country is dropped */
  assert.equal(run(null, 'Uni, Germany', 'en'), 'Uni, Germany');
});
