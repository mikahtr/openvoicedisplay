/* alarm.js pure logic. Expected German texts are frozen outputs (TZ Europe/Berlin). */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { AlarmCard, entries, chooseMode, signature, remainingText, dayLabel, inText, durationText, describe, ringingText, serviceFor, snoozeLabel } from './alarm.js';
import { timeHelpers } from './base.js';
import { missingKeys } from './i18n.js';

const TZ = 'Europe/Berlin';
const fmts = loc => ({
  hm: new Intl.DateTimeFormat(loc, { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: TZ }),
  wd: new Intl.DateTimeFormat(loc, { weekday: 'long', timeZone: TZ }),
  dm: new Intl.DateTimeFormat(loc, { day: 'numeric', month: 'numeric', timeZone: TZ }),
  z: timeHelpers({ config: { time_zone: TZ } }, loc),
});
const de = fmts('de-DE'), en = fmts('en-GB');
const now = new Date('2026-10-10T20:30:00+02:00');
const raw = (id, kind, status, min, total, name = '') => ({
  id, kind, name, status,
  expires: new Date(now.getTime() + min * 6e4).toISOString(),
  created: new Date(now.getTime() + (min - total) * 6e4).toISOString(),
});
const E = (...a) => entries([raw(...a)])[0];

test('entries: filters unknown kinds, hidden ids, bad dates; sorts; ringing -> expired', () => {
  const list = [raw('b', 'alarm', 'running', 60, 90), raw('a', 'timer', 'ringing', -1, 5), { id: 'x', kind: 'other', expires: now.toISOString() },
    { id: 'y', kind: 'timer', status: 'running', expires: 'nope', created: '' }, raw('h', 'timer', 'running', 5, 10)];
  const out = entries(list, new Set(['h']));
  assert.deepEqual(out.map(e => [e.id, e.status]), [['a', 'expired'], ['b', 'running']]);
  assert.deepEqual(entries(null), []);
});

test('entries: pending reminders belong to the clock chip, not the alarm view', () => {
  assert.deepEqual(entries([raw('p', 'reminder', 'pending', -30, 60), raw('r', 'reminder', 'running', 30, 60)]).map(e => e.id), ['r']);
});

test('chooseMode: ringing / solo / list / empty and signature', () => {
  const t1 = raw('t1', 'timer', 'running', 5, 10), a1 = raw('a1', 'alarm', 'snoozed', 50, 60), r = raw('r', 'timer', 'ringing', -1, 5);
  assert.equal(chooseMode(entries([])).mode, 'empty');
  assert.equal(chooseMode(entries([t1])).mode, 'solo');
  assert.equal(chooseMode(entries([t1, a1])).mode, 'list');
  const s = chooseMode(entries([t1, a1, r]));
  assert.equal(s.mode, 'ringing'); assert.equal(s.ringing.id, 'r'); assert.equal(s.active.length, 2);
  assert.equal(signature(s), 'ringing|r');
  assert.equal(signature(chooseMode(entries([t1, a1]))), 'list|t1running,a1snoozed');
  assert.equal(signature(chooseMode(entries([]))), 'empty|');
});

test('remainingText', () => {
  assert.equal(remainingText(0), '0:00');
  assert.equal(remainingText(65), '1:05');
  assert.equal(remainingText(3600), '1:00:00');
  assert.equal(remainingText(7325), '2:02:05');
});

test('inText and durationText', () => {
  assert.equal(inText(10, 'de'), 'in 1 Min.');
  assert.equal(inText(300, 'de'), 'in 5 Min.');
  assert.equal(inText(3600, 'de'), 'in 1 Std.');
  assert.equal(inText(5400, 'en'), 'in 2 h');
  const d = (min, total) => durationText(E('t', 'timer', 'running', min, total), 'de');
  assert.equal(d(0, 0.5), '30 Sek');
  assert.equal(d(0, 10), '10 Min');
  assert.equal(d(0, 60), '1 Std');
  assert.equal(d(0, 90), '1 Std 30 Min');
  assert.equal(durationText(E('t', 'timer', 'running', 0, 90), 'en'), '1 h 30 min');
});

test('dayLabel: today, tomorrow, later, across the DST change', () => {
  assert.equal(dayLabel(new Date('2026-10-10T23:30:00+02:00'), now, de, 'de'), 'heute'); // german-ok
  assert.equal(dayLabel(new Date('2026-10-11T07:00:00+02:00'), now, de, 'de'), 'morgen, Sonntag'); // german-ok
  assert.equal(dayLabel(new Date('2026-10-13T07:00:00+02:00'), now, de, 'de'), 'Dienstag, 13.10.'); // german-ok
  assert.equal(dayLabel(new Date('2026-10-11T07:00:00+02:00'), now, en, 'en'), 'tomorrow, Sunday');
  /* 25.10.2026 has 25 hours: 23:30 the evening before + 24 h is still the same calendar day -> "tomorrow" is by calendar key */
  const late = new Date('2026-10-24T23:30:00+02:00');
  assert.equal(dayLabel(new Date('2026-10-25T23:00:00+01:00'), late, de, 'de'), 'morgen, Sonntag'); // german-ok
});

test('describe: timer solo / list, alarm solo / list / snoozed', () => {
  const t1 = E('t1', 'timer', 'running', 4.5, 15);
  assert.deepEqual(describe(t1, now, 'solo', de, 'de'), { big: '4:30', small: 'fertig um 20:34', p: 0.3, long: false }); // german-ok
  const long = describe(E('t2', 'timer', 'running', 95, 120), now, 'solo', de, 'de');
  assert.equal(long.big, '1:35:00'); assert.equal(long.long, true);
  const l = (min, total, st = 'running') => describe(E('t', 'timer', st, min, total), now, 'list', de, 'de');
  assert.equal(l(5, 10).big, '5:00');                    /* < 10 min: m:ss */
  assert.equal(l(12.2, 20).big, '13<small>Min</small>'); /* rounded up */
  assert.equal(l(95, 120).big, '1:35<small>Std</small>');
  assert.equal(l(5, 10, 'snoozed').small, 'Timer · schlummert bis 20:35');
  const a = E('a1', 'alarm', 'running', 600, 700, 'Arbeit'); // german-ok
  assert.deepEqual(describe(a, now, 'solo', de, 'de'), { big: '06:30', small: 'morgen, Sonntag · in 10 Std.', p: 600 / 700, long: false }); // german-ok
  assert.equal(describe(a, now, 'list', de, 'de').small, 'Wecker · morgen, Sonntag'); // german-ok
  assert.equal(describe(E('a1', 'alarm', 'snoozed', 9, 20), now, 'list', de, 'de').small, 'Wecker · schlummert · heute'); // german-ok
  assert.equal(describe(E('r1', 'reminder', 'running', 120, 180), now, 'list', de, 'de').small, 'Erinnerung · heute'); // german-ok
  assert.equal(describe(a, now, 'list', en, 'en').small, 'Alarm · tomorrow, Sunday');
});

test('describe: progress is clamped and zero total does not divide by zero', () => {
  const past = describe(E('t', 'timer', 'running', -5, 10), now, 'solo', de, 'de');
  assert.equal(past.p, 0); assert.equal(past.big, '0:00');
  assert.ok(describe(E('t', 'timer', 'running', 5, 0), now, 'solo', de, 'de').p <= 1);
});

test('ringingText', () => {
  const t1 = E('t1', 'timer', 'ringing', -1, 5);   /* expired 1 min ago, 5 min timer */
  assert.equal(ringingText(t1, now, de, 'de'), 'Timer 5 Min · seit 1:00');
  assert.equal(ringingText(t1, now, en, 'en'), 'Timer 5 min · for 1:00');
  assert.equal(ringingText(E('a1', 'alarm', 'ringing', -2, 600), now, de, 'de'), 'Wecker 20:28 · seit 2:00'); // german-ok
});

test('serviceFor: stop returns after 10 s, snooze does not, delete cancels', () => {
  assert.deepEqual(serviceFor('stop', 'x', 'dev'), ['timer_stop', { device_id: 'dev', timer_ids: ['x'], snooze: false, return_after: 10 }]);
  assert.deepEqual(serviceFor('snooze', 'x', 'dev'), ['timer_stop', { device_id: 'dev', timer_ids: ['x'], snooze: true, return_after: 0 }]);
  assert.deepEqual(serviceFor('delete', 'x', 'dev'), ['timer_cancel', { timer_id: 'x' }]);
  assert.equal(serviceFor('nope', 'x', 'dev'), null);
});

test('i18n: all alarm keys exist in de and en', () => assert.deepEqual(missingKeys('alarm.'), []));

test('card formats: 12 h config → 9:05 PM, 24 h → 21:05, auto + HA profile 12 → 12 h, auto + language + de → 21:05', () => {
  const d = new Date('2026-10-10T19:05:00Z'), saved = globalThis.window;
  const hm = (config, hass, lang) => {
    globalThis.window = { openvoicedisplay: { config } };
    try { const c = new AlarmCard(); c._hass = { config: { time_zone: TZ }, ...hass }; return c._formats(lang).hm.format(d); } finally { globalThis.window = saved; }
  };
  assert.match(hm({ time_format: '12', locale: 'en-US' }, {}, 'en'), /9:05\s?PM/);
  assert.equal(hm({ time_format: '24' }, {}, 'de'), '21:05');
  assert.match(hm({ time_format: 'auto', locale: 'en-US' }, { locale: { time_format: '12' } }, 'en'), /9:05\s?PM/);
  assert.equal(hm({ time_format: 'auto' }, { locale: { time_format: 'language' } }, 'de'), '21:05');
});

test('snoozeLabel: a ringing timer gets +5 min, alarms and reminders snooze', () => {
  assert.equal(snoozeLabel('timer', 'de'), '+5 Min.');
  assert.equal(snoozeLabel('timer', 'en'), '+5 min');
  assert.equal(snoozeLabel('alarm', 'de'), 'Schlummern');
  assert.equal(snoozeLabel('reminder', 'en'), 'Snooze');
});

test('the entry id is escaped where it goes into markup', () => {
  const c = new AlarmCard(), e = { id: 'x"><b>', kind: 'timer', name: 'T' };
  c._lang = 'en';
  for (const html of [c._htmlSolo(e), c._htmlList([e]), c._htmlRinging(e)]) assert.ok(!html.includes('"><b>'));
});
