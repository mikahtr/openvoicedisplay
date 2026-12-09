/* lib/weather.js + lib/time.js. Expected German texts are frozen cases (TZ Europe/Berlin). */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { icon, iconCss, conditionText, weatherModel, isNight, rainSentence, calendarColor } from './lib/weather.js';
import { timeHelpers } from './lib/time.js';
import { tokens, nightTokens, alpha } from './lib/tokens.js';

const z = timeHelpers({ config: { time_zone: 'Europe/Berlin' } }, 'de-DE');
const at = (hhmm, day = 10) => new Date(`2026-10-${String(day).padStart(2, '0')}T${hhmm}:00+02:00`);
/* [hour from 10.10. 00:00 (may exceed 23), temp, cond, p, wet] → Hour */
const mk = list => list.map(([h, temp, cond, p, wet]) => ({
  time: new Date(`2026-10-${String(10 + Math.floor(h / 24)).padStart(2, '0')}T${String(h % 24).padStart(2, '0')}:00:00+02:00`),
  temp, cond, p, wet, gust: null,
}));

const CASES = {
  rainNow: [at('14:20'), mk([[14, 12, 'rainy', 80, true], [15, 12, 'rainy', 90, true], [16, 13, 'rainy', 60, true], [17, 13, 'cloudy', 10, false], [18, 11, 'cloudy', 10, false], [19, 10, 'cloudy', 5, false]]), 3.25, null,
    ['Regnet noch bis etwa 17 Uhr.', 'Höchstens 13° gegen 16 Uhr, abends 10°.', '3,3 mm heute']], // german-ok
  rainNowMmSmall: [at('14:20'), mk([[14, 12, 'rainy', 80, true], [15, 12, 'cloudy', 10, false], [16, 12, 'cloudy', 10, false]]), 0.4, null,
    ['Regnet noch bis etwa 15 Uhr.', 'Höchstens 12° gegen 14 Uhr, abends 12°.', '0,4 mm heute']], // german-ok
  rainNowNoMm: [at('14:20'), mk([[14, 12, 'rainy', 80, true], [15, 12, 'cloudy', 10, false], [16, 12, 'cloudy', 10, false]]), 0, null,
    ['Regnet noch bis etwa 15 Uhr.', 'Höchstens 12° gegen 14 Uhr, abends 12°.', '80 % heute']], // german-ok
  rainAllDay: [at('14:20'), mk([[14, 12, 'rainy', 80, true], [15, 12, 'rainy', 90, true], [16, 11, 'rainy', 60, true]]), 12.7, null,
    ['Regnet bis in den Abend.', 'Höchstens 12° gegen 14 Uhr, abends 11°.', '13 mm heute']], // german-ok
  rainThenShowers: [at('14:20'), mk([[14, 12, 'rainy', 80, true], [15, 12, 'cloudy', 10, false], [16, 12, 'cloudy', 10, false], [17, 11, 'rainy', 60, true], [18, 10, 'cloudy', 0, false]]), 0, null,
    ['Regnet noch bis etwa 15 Uhr, später wieder Schauer.', 'Höchstens 12° gegen 14 Uhr, abends 10°.', '80 % heute']], // german-ok
  dryThenRain: [at('11:05'), mk([[11, 14, 'cloudy', 10, false], [12, 15, 'cloudy', 20, false], [13, 16, 'rainy', 70, true], [14, 16, 'rainy', 60, true], [15, 15, 'cloudy', 20, false], [16, 14, 'cloudy', 10, false]]), 0, null,
    ['Trocken bis 13 Uhr, dann Regen.', 'Höchstens 16° gegen 13 Uhr, abends 14°.', '13–15 Uhr · 70 %']], // german-ok
  singleDryHourBridges: [at('11:05'), mk([[11, 14, 'cloudy', 10, false], [12, 15, 'rainy', 40, true], [13, 16, 'cloudy', 30, false], [14, 16, 'rainy', 30, true], [15, 15, 'cloudy', 20, false]]), 0, null,
    ['Trocken bis 12 Uhr, dann vielleicht etwas Regen.', 'Höchstens 16° gegen 13 Uhr, abends 15°.', '12–15 Uhr · 40 %']], // german-ok
  twoSpells: [at('11:05'), mk([[11, 14, 'cloudy', 10, false], [12, 15, 'rainy', 40, true], [13, 16, 'cloudy', 30, false], [14, 16, 'cloudy', 30, false], [15, 15, 'rainy', 55, true], [16, 13, 'cloudy', 5, false]]), 0, null,
    ['Trocken bis 12 Uhr, danach immer wieder Schauer.', 'Höchstens 16° gegen 13 Uhr, abends 13°.', '12–16 Uhr · 55 %']], // german-ok
  pouring: [at('11:05'), mk([[11, 14, 'cloudy', 10, false], [12, 15, 'pouring', 90, true], [13, 16, 'cloudy', 30, false]]), 0, null,
    ['Trocken bis 12 Uhr, dann kräftiger Regen.', 'Höchstens 16° gegen 13 Uhr, abends 16°.', '12–13 Uhr · 90 %']], // german-ok
  dryDay: [at('09:00'), mk([[9, 8, 'sunny', 0, false], [10, 11, 'sunny', 0, false], [11, 14, 'partlycloudy', 5, false], [12, 15.6, 'sunny', 0, false], [13, 15, 'sunny', 0, false]]), 0, null,
    ['Heute bleibt’s trocken.', 'Höchstens 16° gegen 12 Uhr, abends 15°.', null]], // german-ok
  lateDryClear: [at('20:30'), mk([[20, 9, 'clear-night', 0, false], [21, 8, 'clear-night', 0, false], [22, 7, 'clear-night', 0, false], [23, 6, 'clear-night', 0, false], [24, 5.4, 'clear-night', 0, false], [25, 5, 'cloudy', 0, false], [34, 9, 'sunny', 0, false], [35, 12, 'sunny', 0, false], [36, 13, 'sunny', 0, false]]), 0, { max: 14.4 },
    ['Bis morgen Mittag bleibt’s trocken.', 'Klare Nacht bis 5° runter, morgen bis 14°.', null]], // german-ok
  lateRainToNoon: [at('20:30'), mk([[20, 9, 'rainy', 70, true], [21, 8, 'rainy', 80, true], [22, 7, 'cloudy', 20, false], [23, 7, 'rainy', 60, true]]), 4, null,
    ['Regnet bis morgen Mittag.', 'Nachts bis 7° runter.', '80 % bis morgen Mittag']], // german-ok
  lateRainUntil: [at('20:30'), mk([[20, 9, 'rainy', 70, true], [21, 8, 'rainy', 80, true], [22, 7, 'cloudy', 20, false], [23, 7, 'cloudy', 10, false], [24, 6, 'cloudy', 10, false]]), 4, { max: 10 },
    ['Regnet noch bis etwa 22 Uhr.', 'Nachts bis 6° runter, morgen bis 10°.', '80 % bis morgen Mittag']], // german-ok
  empty: [at('11:05'), [], 0, null, ['Vorhersage wird geladen …', '', null]], // german-ok
};

for (const [name, [now, hours, mm, tomorrow, expected]] of Object.entries(CASES)) {
  test(`rainSentence de: ${name} (same as original)`, () => {
    const s = rainSentence(hours, now, z, mm, tomorrow, 'de');
    assert.deepEqual([s.head, s.sub, s.chip], expected);
  });
}

test('rainSentence en uses the English table with the same logic', () => {
  const [now, hours, mm, tomorrow] = CASES.dryThenRain;
  const s = rainSentence(hours, now, z, mm, tomorrow, 'en');
  assert.deepEqual([s.head, s.sub, s.chip], ['Dry until 13:00, then rain.', 'High of 16° around 13:00, 14° in the evening.', '13:00–15:00 · 70 %']);
  assert.equal(rainSentence(CASES.rainNow[1], CASES.rainNow[0], z, 3.25, null, 'en').chip, '3.3 mm today');
});

test('rainSentence window: evening window ends tomorrow 12:00, gust maximum', () => {
  const hours = mk([[20, 9, 'cloudy', 0, false], [35, 10, 'cloudy', 0, false], [36, 11, 'cloudy', 0, false]]);
  hours[0].gust = 30; hours[1].gust = 52;
  const s = rainSentence(hours, at('20:30'), z, 0, null, 'de');
  assert.equal(s.win.length, 2);
  assert.equal(s.gust, 52);
  const day = rainSentence(mk([[11, 9, 'cloudy', 0, false], [24, 9, 'cloudy', 0, false]]), at('11:00'), z, 0, null, 'de');
  assert.equal(day.win.length, 1);
  assert.equal(day.gust, 0);
});

test('weatherModel adds a now point before a later forecast and reads now/wet', () => {
  const now = at('14:20');
  const hass = { states: {
    'sensor.w': { attributes: { now: { c: 'rainy', temp: 11.5, p: 70, wet: true }, daily: [{ t: '2026-10-10' }],
      hourly: [{ t: '2026-10-10T12:00:00+02:00', temp: 9, c: 'cloudy', p: 1 }, { t: '2026-10-10T15:00:00+02:00', temp: 12, c: 'rainy', p: '40', wet: true, gust: 33 }, { t: 'x', temp: 1 }] } },
    'sun.sun': { state: 'above_horizon' } } };
  const m = weatherModel(hass, now, 'sensor.w');
  assert.equal(m.state, 'rainy');
  assert.equal(m.temp, 11.5);
  assert.deepEqual(m.hours.map(h => [h.time.getTime(), h.temp, h.cond, h.p, h.wet, h.gust, !!h.isNow]), [
    [now.getTime(), 11.5, 'rainy', 70, true, 33, true],
    [at('15:00').getTime(), 12, 'rainy', 40, true, 33, false],
  ]);
  assert.equal(m.daily.length, 1);
  assert.equal(isNight(m, z, now), false);
});

test('weatherModel without a source or data', () => {
  const m = weatherModel({ states: {} }, at('22:00'), null);
  assert.deepEqual([m.state, m.temp, m.hours, m.daily, m.sun], ['cloudy', null, [], [], undefined]);
  assert.equal(isNight(m, z, at('22:00')), true); // no sun.sun: 20–7 h
  assert.equal(isNight(m, z, at('07:00')), false);
  const m2 = weatherModel({ states: { s: { attributes: { hourly: [{ t: '2026-10-10T15:00:00+02:00', temp: 12, c: 'sunny' }] } } } }, at('14:20'), 's');
  assert.deepEqual([m2.state, m2.temp, m2.hours[0].isNow, m2.hours[0].p], ['sunny', 12, true, 0]);
});

test('icon composes parts per condition and night', () => {
  const classes = (s, o) => [...icon(s, 24, o).matchAll(/class="([^"]+)" d=/g)].map(m => m[1]);
  assert.deepEqual(classes('sunny'), Array(9).fill('sun'));
  assert.deepEqual(classes('sunny', { night: true, sunAtNight: true }), ['moon']);
  assert.deepEqual(classes('partlycloudy', { night: true }), ['moon', 'cloud-back', 'cloud-front']);
  assert.deepEqual(classes('pouring'), ['cloud-back', 'cloud-front', 'rain', 'rain', 'rain', 'rain', 'rain', 'rain']);
  assert.deepEqual(classes('windy', { wind: false }), ['cloud-back', 'cloud-front']);
  assert.deepEqual(classes('fog'), ['fog-b', 'fog-f', 'cloud-front', 'cloud-front', 'cloud-front']);
  assert.deepEqual(classes('lightning-rainy'), ['cloud-back', 'cloud-front', 'rain', 'rain', 'rain', 'rain', 'sun']);
  assert.match(icon('sunny', 24), /^<svg class="wi" viewBox="0 0 17 17" width="24" height="24">/);
  assert.match(icon('sunny', '3vh', { cls: 'x' }), /^<svg class="x" viewBox="0 0 17 17" style="width:3vh;height:3vh">/);
});

test('iconCss default colours and snow outline', () => {
  assert.ok(iconCss('.wi').startsWith('.wi .sun{fill:#fdd93c}.wi .moon{fill:#fcf497}.wi .cloud-back{fill:#d4d4d4}'));
  assert.ok(iconCss('.v', { snowOutline: true }).endsWith('.v .snow{fill:#f9f9f9;stroke:#d4d4d4;stroke-width:1;paint-order:stroke}'));
  assert.ok(iconCss('.v', { rain: 'var(--rain)' }).includes('.v .rain{fill:var(--rain)}'));
});

test('condition texts, tokens, alpha, calendar colour', () => {
  assert.equal(conditionText('clear-night', 'de'), 'Klar');
  assert.equal(conditionText('partlycloudy', 'en'), 'Partly cloudy');
  assert.equal(conditionText('nope', 'de'), '');
});

test('condition text: HA translation first, own table as fallback, never a raw key', () => {
  const keys = [];
  const ha = { language: 'de', localize: k => { keys.push(k); return k.endsWith('.sunny') ? 'Sonnig (HA)' : ''; } };
  assert.equal(conditionText('sunny', 'de', ha), 'Sonnig (HA)');
  assert.equal(keys[0], 'component.weather.entity_component._.state.sunny');
  assert.equal(conditionText('cloudy', 'de', ha), 'Bewölkt'); // lookup returned nothing → own text; german-ok
  assert.equal(conditionText('sunny', 'en', ha), 'Sunny'); // HA speaks another language than the card → own text
  assert.equal(conditionText('nope', 'de', ha), '');
  assert.equal(conditionText('sunny', 'de', { language: 'de-AT' }), 'Sonnig'); // no localize function
  assert.equal(alpha('#30b3ff', .2), 'rgba(48,179,255,.2)');
  assert.equal(alpha(tokens.rain, 1), 'rgba(79,179,255,1)');
  assert.equal(nightTokens.fg, 'rgba(214,206,192,.225)');
  assert.equal(calendarColor({ color: '#ff0000' }), '#ff0000');
  assert.equal(calendarColor({}), '#d4d4d4');
  assert.equal(calendarColor(null), '#d4d4d4');
});

test('time helpers: day keys and hours across DST, weekday labels de/en', () => {
  assert.equal(z.dayKey(new Date('2026-10-24T22:30:00Z')), '2026-10-25');
  assert.equal(z.dayKey(new Date('2026-10-25T22:30:00Z')), '2026-10-25'); // 23:30 CET
  assert.equal(z.hour(new Date('2026-10-25T01:30:00Z')), 2); // after the switch back
  assert.equal(z.hour(new Date('2026-03-29T01:30:00Z')), 3); // after the switch forward
  assert.equal(z.hour(new Date('2026-10-10T22:00:00Z')), 0);
  assert.equal(z.tz, 'Europe/Berlin');
  assert.match(z.weekday(at('12:00')), /^Sa/);
  assert.equal(timeHelpers({ config: { time_zone: 'Europe/Berlin' } }, 'en-GB').weekday(at('12:00')), 'Sat');
  assert.equal(z.part(new Intl.DateTimeFormat('en-US', { month: 'numeric', timeZone: 'Europe/Berlin' }), at('12:00'), 'month'), '10');
  assert.equal(z.part(new Intl.DateTimeFormat('en-US', { month: 'numeric' }), at('12:00'), 'hour'), '');
});
