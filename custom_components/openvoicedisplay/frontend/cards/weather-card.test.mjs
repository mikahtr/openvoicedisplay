/* Weather card (cards/weather.js): pure parts. `weather.test.mjs` covers lib/weather.js.
   Expected texts/markup are frozen outputs (frozen time, TZ Europe/Berlin). */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { missingKeys } from './i18n.js';
import { timeHelpers } from './lib/time.js';
import { weatherModel } from './base.js';
import { timeline, weatherData, weatherHtml } from './weather.js';

const ID = 'sensor.ovd_weather';
const iso = s => new Date(s).toISOString();
const NOW = new Date('2026-10-10T14:20:00+02:00');
const z = timeHelpers({ config: { time_zone: 'Europe/Berlin' } }, 'de-DE');

/* hourly from 15:00 for 12 h; wet hours 16 and 17 (60/70 %), gust 50 at 18 h */
function hass({ attribution, gust = 50, sun = 'above_horizon', now = { c: 'partlycloudy', temp: 17.4, p: 10, wet: false }, units, dayP } = {}) {
  const hourly = Array.from({ length: 12 }, (_, i) => ({
    t: iso(new Date(NOW.getTime() + (i + 1) * 3600e3 - 20 * 60e3)), c: i === 1 || i === 2 ? 'rainy' : 'cloudy',
    temp: 17 - i * 0.5, p: i === 1 ? 60 : i === 2 ? 70 : 10, wet: i === 1 || i === 2, gust: i === 3 ? gust : 5,
  }));
  const daily = [0, 1, 2, 3, 4, 5, 6].map(i => ({ t: iso(new Date(NOW.getTime() + i * 864e5)), c: 'sunny', max: 18 - i, min: 8 + i % 2, mm: i ? 0 : 2.44, p: dayP }));
  return {
    config: { time_zone: 'Europe/Berlin' }, language: 'de',
    states: { [ID]: { attributes: { now, hourly, daily, units, attribution }, last_updated: 'x' }, 'sun.sun': { state: sun } },
  };
}

test('i18n: every weather.* key in de and en', () => assert.deepEqual(missingKeys('weather.'), []));

test('weatherData: next days, rain sentence with today\'s mm, gust chip at the default threshold 45', () => {
  const d = weatherData(hass(), NOW, {}, 'de', ID);
  assert.equal(d.daily.length, 6);
  assert.equal(z.dayKey(d.daily[0].d), '2026-10-11');
  assert.equal(d.night, false);
  assert.equal(d.sentence.head, 'Trocken bis 16 Uhr, dann Regen.'); // german-ok
  assert.deepEqual(d.chips, [{ wet: true, text: '16–18 Uhr · 70 %' }, { wet: false, text: 'Böen bis 50 km/h' }]); // german-ok
});

test('weatherData: gust below threshold → no gust chip; option gust_threshold', () => {
  assert.equal(weatherData(hass({ gust: 44 }), NOW, {}, 'de', ID).chips.length, 1);
  assert.equal(weatherData(hass({ gust: 45 }), NOW, {}, 'de', ID).chips.length, 2);
  assert.equal(weatherData(hass({ gust: 50 }), NOW, { gust_threshold: 60 }, 'de', ID).chips.length, 1);
  assert.equal(weatherData(hass({ gust: 30 }), NOW, { gust_threshold: 30 }, 'en', ID).chips[1].text, 'Gusts up to 30 km/h');
});

test('weatherData: the gust threshold (45 km/h) and text follow the unit of the weather entity', () => {
  const us = { temp: '°F', wind: 'mph' }, ms = { temp: '°C', wind: 'm/s' };
  const n = (gust, units) => weatherData(hass({ gust, units }), NOW, {}, 'en', ID).chips.length;
  assert.equal(n(27, us), 1);   /* 43 km/h */
  assert.equal(n(28, us), 2);   /* 45 km/h */
  assert.equal(n(12, ms), 1);
  assert.equal(n(13, ms), 2);
  assert.equal(weatherData(hass({ gust: 30, units: us }), NOW, {}, 'en', ID).chips[1].text, 'Gusts up to 30 mph');
  const evil = { temp: '°C', wind: '<img src=x onerror=alert(1)>' };
  assert.equal(weatherData(hass({ gust: 99, units: evil }), NOW, {}, 'en', ID).chips[1].text, 'Gusts up to 99 &lt;img src=x onerror=alert(1)&gt;');
  assert.deepEqual(weatherModel(hass({ units: us }), NOW, ID).units, us);
  assert.deepEqual(weatherModel(hass(), NOW, ID).units, { temp: '°C', wind: 'km/h' });
});

test('weatherHtml: the daily rain figure appears from the rain threshold option', () => {
  const h = hass({ dayP: 40 });
  assert.match(weatherHtml(h, NOW, {}, 'en', ID), /<b>40%<\/b>/);
  globalThis.window = { openvoicedisplay: { config: { display: { rain_threshold: 50 } } } };
  try { assert.doesNotMatch(weatherHtml(h, NOW, {}, 'en', ID), /<b>40%<\/b>/); } finally { delete globalThis.window; }
});

test('weatherData: night from sun.sun', () => {
  assert.equal(weatherData(hass({ sun: 'below_horizon' }), NOW, {}, 'de', ID).night, true);
});

test('timeline: labels, rain lane, midnight line (de/en), empty below 2 hours', () => {
  const { wm } = weatherData(hass(), NOW, {}, 'de', ID);
  const de = timeline(wm.hours, z, null, 'de');
  assert.equal((de.match(/<rect /g) || []).length, 2);
  assert.match(de, />Jetzt</); // german-ok
  assert.match(de, />16</);
  assert.match(de, />60%</);
  assert.match(de, />Morgen</);   /* 00:00 lies inside the first 14 hours, no long weekday given; german-ok */
  assert.ok(de.startsWith('<svg class="vaw-graph" viewBox="0 0 1120 290"'));
  /* rain bars stand on their own lane below the curve (base line y = 236), the curve stays above y = 150 */
  (de.match(/<rect [^>]*>/g) || []).forEach(r => { const m = r.match(/y="([\d.]+)" width="32" height="([\d.]+)"/); assert.equal(Number(m[1]) + Number(m[2]), 236); });
  const en = timeline(wm.hours, z, null, 'en');
  assert.match(en, />Now</);
  assert.match(en, />16:00</);
  assert.match(en, />Tomorrow</);
  assert.match(timeline(wm.hours, Object.assign({}, z, { weekdayLong: () => 'Sonntag' }), null, 'de'), />Sonntag</); // german-ok
  assert.equal(timeline(wm.hours.slice(0, 1), z, null, 'de'), '');
});

test('timeline: temperature labels at start, minimum and end', () => {
  const hours = [12, 15, 9, 11].map((temp, i) => ({ time: new Date(NOW.getTime() + i * 3600e3), temp, cond: 'cloudy', p: 0, wet: false }));
  const s = timeline(hours, z, null, 'de');
  assert.deepEqual((s.match(/>-?\d+°</g) || []), ['>12°<', '>9°<', '>11°<']);
  assert.match(s, /text-anchor="start"[^>]*>12°/);
  assert.match(s, /text-anchor="end"[^>]*>11°/);
});

test('weatherHtml: today block, condition text, 5 days, chips (de/en)', () => {
  const de = weatherHtml(hass(), NOW, { scale: 1.3 }, 'de', ID);
  assert.match(de, /<div class="vaw-temp">17°<\/div><div class="vaw-cond">Teilweise bewölkt<\/div>/); // german-ok
  assert.equal((de.match(/class="vaw-it"/g) || []).length, 5);
  assert.match(de, /<div class="vaw-lbl">Sonntag<\/div><div class="vaw-t">17°<span>9°<\/span><\/div>/); // german-ok
  /* rain is in the graph, only the gust warning stays a chip */
  assert.match(de, /<div class="vaw-chips"><span class="vaw-chip">Böen bis 50 km\/h<\/span><\/div>/); // german-ok
  assert.doesNotMatch(de, /vaw-chip wet/);
  const en = weatherHtml(hass(), NOW, {}, 'en', ID);
  assert.match(en, /Partly cloudy/);
  assert.match(en, /<div class="vaw-lbl">Sunday<\/div>/);
  assert.match(en, /Dry until 16:00, then rain\./);
});

test('weatherHtml: condition text comes from hass.localize when HA speaks the card language', () => {
  const h = Object.assign(hass(), { language: 'de', localize: k => (k.endsWith('.partlycloudy') ? 'Teils wolkig (HA)' : '') });
  assert.match(weatherHtml(h, NOW, {}, 'de', ID), /<div class="vaw-cond">Teils wolkig \(HA\)<\/div>/); // german-ok
});

test('weatherHtml: unknown entity → loading sentence, dash temperature, no days', () => {
  const h = hass();
  const s = weatherHtml(h, NOW, {}, 'de', 'weather.missing');
  assert.match(s, /<div class="vaw-temp">–°<\/div><div class="vaw-cond">Bewölkt<\/div>/); // german-ok
  assert.match(s, /Vorhersage wird geladen …/); // german-ok
  assert.equal((s.match(/class="vaw-it"/g) || []).length, 0);
});

test('weatherHtml: big icon is a night icon when the sun is down', () => {
  const s = weatherHtml(hass({ sun: 'below_horizon' }), NOW, {}, 'de', ID);
  const big = s.slice(s.indexOf('<div class="vaw-now">'), s.indexOf('<div class="vaw-temp">'));
  assert.match(big, /class="moon"/);
  assert.doesNotMatch(big, /class="sun"/);
});

test('weatherHtml: no weather source says not set up (de/en)', () => {
  assert.match(weatherHtml(hass(), NOW, {}, 'en', null), /Not set up yet – Settings → OpenVoiceDisplay → Features/);
  assert.match(weatherHtml(hass(), NOW, {}, 'de', undefined), /Noch nicht eingerichtet – Einstellungen → OpenVoiceDisplay → Funktionen/); // german-ok
});

test('weatherHtml: shows the attribution of the weather entity, escaped; none without one', () => {
  assert.match(weatherHtml(hass({ attribution: 'Data: <DWD>' }), NOW, {}, 'en', ID), /<div class="vaw-attr">Data: &lt;DWD&gt;<\/div>/);
  assert.doesNotMatch(weatherHtml(hass(), NOW, {}, 'en', ID), /<div class="vaw-attr"/);
});
