/* Clock card pure logic (lib/chips.js, clock-panels.js). Expected German outputs are frozen cases (TZ Europe/Berlin via hass.config). */
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { timeHelpers, clockTimeHtml, hmFormat, timeWithSmallPeriod } from './lib/time.js';
import { missingKeys } from './i18n.js';
import {
  normalizeEvents, rainChip, usageInfo, pickPlayer, countdown, startsIn, buildChips, confirmCall, fitChips, chipsHtml, applyCovers, rainPct, shareWidth,
} from './lib/chips.js';
import { weatherPanelHtml, eventsPanelHtml } from './clock-panels.js';
import { DEFAULTS, TAG, ClockCard } from './clock.js';
import { DOMAIN } from '../lib.js';

beforeEach(() => { globalThis.window = { [DOMAIN]: { config: {} } }; });

const z = timeHelpers({ config: { time_zone: 'Europe/Berlin' } }, 'de-DE');
const zEn = timeHelpers({ config: { time_zone: 'Europe/Berlin' } }, 'en-GB');
const hmFmt = new Intl.DateTimeFormat('de-DE', { hour: 'numeric', minute: '2-digit', hour12: false, timeZone: 'Europe/Berlin' });
const hm = d => hmFmt.format(d);
const at = (s, day = 10) => new Date(`2026-10-${String(day).padStart(2, '0')}T${s}:00+02:00`);
const NOW = at('20:30');
const mins = m => new Date(NOW.getTime() + m * 6e4);

test('element name and defaults', () => {
  assert.equal(TAG, `${DOMAIN}-clock-card`);   /* no _static URL under node → default domain */
  assert.deepEqual({ ...DEFAULTS }, { event_ahead_min: 180, rain_ahead_h: 6, reminder_ahead_h: 12 });
  const c = new ClockCard();
  c.setConfig({ ui_scale: 1.2 });
  assert.equal(c._cfg.ui_scale, 1.2);
  assert.equal(c._cfg.event_ahead_min, undefined);
});

test('no personal values hard-coded', () => {
  const src = ['./clock.js', './lib/chips.js', './clock-panels.js'].map(f => readFileSync(new URL(f, import.meta.url), 'utf8')).join('\n');
  for (const s of ['sensor.my_usage', 'Springfield', 'my_calendar']) assert.ok(!src.includes(s), s); // german-ok
});

test('i18n: every clock key in de and en', () => assert.deepEqual(missingKeys('clock.'), []));

test('normalizeEvents: drops past, keeps today all-day, sorts all-day first, first location part', () => {
  const raw = [
    { start: mins(60).toISOString(), end: mins(120).toISOString(), title: 'B', location: 'Büro, Hamburg', color: '#111111' }, // german-ok
    { start: '2026-10-10', end: '2026-10-11', title: 'All day', color: '#222222' },
    { start: '2026-10-09', end: '2026-10-12', title: 'Ongoing multi-day' },
    { start: mins(-120).toISOString(), end: mins(-60).toISOString(), title: 'Over' },
    { start: mins(-10).toISOString(), end: mins(20).toISOString(), title: 'Running', location: 'Line 1\nLine 2' },
    { start: 'garbage', end: 'x', title: 'Bad' },
    { start: '2026-10-11T08:00:00+02:00', end: '2026-10-11T09:00:00+02:00', title: 'Tomorrow' },
  ];
  const ev = normalizeEvents(raw, NOW, z.dayKey);
  assert.deepEqual(ev.map(e => [e.title, e.allDay, e.key, e.location]), [
    ['All day', true, '2026-10-10', ''], ['Running', false, '2026-10-10', 'Line 1'], ['B', false, '2026-10-10', 'Büro'], // german-ok
    ['Tomorrow', false, '2026-10-11', ''],
  ]);
  assert.deepEqual(normalizeEvents(undefined, NOW, z.dayKey), []);
});

const hours = (wet, from = NOW) => wet.map((w, i) => ({ time: i ? new Date(Math.ceil(from / 36e5) * 36e5 + (i - 1) * 36e5) : from, wet: w, temp: 10, p: 0, cond: 'cloudy' }));
test('rainChip: value of the rain chip (from / until / now / dry), 6 h window', () => {
  assert.equal(rainChip(hours([false, false, true, true]), NOW, z.hour, 6, 'de'), 'ab 22 Uhr'); // german-ok
  assert.equal(rainChip(hours([true, true, false]), NOW, z.hour, 6, 'de'), 'bis 22 Uhr'); // german-ok
  assert.equal(rainChip(hours([true, true, true]), NOW, z.hour, 6, 'de'), 'jetzt'); // german-ok
  assert.equal(rainChip(hours([false, false, false, false, false, false, false, false, true]), NOW, z.hour, 6, 'de'), null);
  assert.equal(rainChip(hours([false, false, false, false, false, false, false, false, true]), NOW, z.hour, 8, 'de'), 'ab 4 Uhr'); // german-ok
  assert.equal(rainChip(hours([false, false, true]), NOW, z.hour, 6, 'en'), 'from 22:00');
  assert.equal(rainChip([], NOW, z.hour, 6, 'de'), null);
});

const USAGE = { entity: 'sensor.usage', attribute: 'level', levels: { notice: 'warn', throttled: 'throttle', stopped: 'stop' } };
const usageStates = (level, state = '1000') => ({ 'sensor.usage': { state, attributes: { level } } });
test('usageInfo: levels, colours, amounts, no chip for ok/unmapped/no option', () => {
  assert.deepEqual(usageInfo(usageStates('notice', '345678'), USAGE, 'de'), { level: 'warn', text: 'KI-Verbrauch hoch', color: '#ff9f0a', amount: '346k' }); // german-ok
  assert.deepEqual(usageInfo(usageStates('stopped', '1534567'), USAGE, 'de'), { level: 'stop', text: 'KI gestoppt bis 0 Uhr', color: '#ff453a', amount: '1,5 Mio.' }); // german-ok
  assert.equal(usageInfo(usageStates('throttled'), USAGE, 'de').text, 'KI gedrosselt'); // german-ok
  assert.equal(usageInfo(usageStates('stopped', '1534567'), USAGE, 'en').amount, '1.5M');
  const costs = (level, state) => ({ 'sensor.usage': { state, attributes: { level, unit_of_measurement: 'USD' } } });
  const COSTS = { entity: 'sensor.usage', attribute: 'level' };
  assert.deepEqual(usageInfo(costs('notice', '0.4'), COSTS, 'en'), { level: 'notice', text: 'AI usage high', color: '#ff9f0a', amount: '$0.40', money: true });
  assert.deepEqual(usageInfo(costs('save', '1.234'), COSTS, 'de'), { level: 'save', text: 'KI im Sparmodus', color: '#ff453a', amount: '$1.23', money: true }); // german-ok
  assert.equal(usageInfo(costs('stop', '2'), COSTS, 'en').text, 'AI stopped until midnight');
  assert.equal(usageInfo(costs('ok', '0.1'), COSTS, 'en'), null);
  assert.equal(usageInfo(usageStates('ok'), USAGE, 'de'), null);
  assert.equal(usageInfo(usageStates('other'), USAGE, 'de'), null);
  assert.equal(usageInfo(usageStates('notice'), undefined, 'de'), null);
  assert.equal(usageInfo({}, USAGE, 'de'), null);
  /* without levels the attribute value is the level; unknown level → generic text */
  assert.equal(usageInfo(usageStates('warn'), { entity: 'sensor.usage', attribute: 'level' }, 'en').text, 'AI usage high');
  assert.equal(usageInfo(usageStates('odd'), { entity: 'sensor.usage', attribute: 'level' }, 'de').text, 'KI-Verbrauch'); // german-ok
});

test('pickPlayer: playing before paused before idle with title; needs a queue; group leader', () => {
  const sp = [{ id: 'a' }, { id: 'b' }, { id: 'c' }];
  const st = (state, attrs = {}) => ({ state, attributes: { active_queue: 'q', ...attrs } });
  assert.equal(pickPlayer(sp, { a: st('idle', { media_title: 'x' }), b: st('paused'), c: st('playing') }), 'c');
  assert.equal(pickPlayer(sp, { a: st('idle', { media_title: 'x' }), b: st('paused') }), 'b');
  assert.equal(pickPlayer(sp, { a: st('idle'), b: st('idle', { media_title: 'x' }) }), 'b');
  assert.equal(pickPlayer(sp, { a: { state: 'playing', attributes: {} } }), null);
  assert.equal(pickPlayer(sp, { b: st('playing', { group_members: ['c', 'b'] }) }), 'c');
  assert.equal(pickPlayer([], {}), null);
});

test('countdown and startsIn texts', () => {
  assert.equal(countdown(420), '7:00');
  assert.equal(countdown(59), '0:59');
  assert.equal(countdown(5700), '1:35:00');
  assert.equal(startsIn(45, 'de'), 'in 45 Min.');
  assert.equal(startsIn(90, 'de'), 'in 2 Std.');
  assert.equal(startsIn(0, 'de'), 'jetzt'); // german-ok
  assert.equal(startsIn(-3, 'en'), 'now');
  assert.equal(startsIn(45, 'en'), 'in 45 min');
});

const TIMERS = [
  { kind: 'alarm', name: '', exp: mins(630), start: mins(-90), orig: mins(630) },
  { kind: 'timer', name: 'Nudeln', exp: mins(7), start: mins(-3), orig: mins(7) },
  { kind: 'reminder', name: 'Müll', exp: mins(120), start: mins(-60), orig: mins(120) }, // german-ok
  { kind: 'reminder', name: 'Far', exp: mins(13 * 60), start: mins(-60), orig: mins(13 * 60) },
  { kind: 'alarm', name: 'Arbeit', exp: mins(4320), start: mins(-80), orig: mins(4320) }, // german-ok
  { kind: 'timer', name: '', exp: mins(-1), start: mins(-10), orig: mins(-1) },
];
const chipInput = extra => ({
  now: NOW, lang: 'de', hm, dayKey: z.dayKey, weekday: z.weekday, events: [], rain: null, timers: [], hints: [], colors: {},
  eventAheadMin: 180, reminderAheadH: 12, ...extra,
});

const tv = c => [c.kind, c.title, c.value || ''];

test('a paused timer shows its frozen rest and the word paused', () => {
  const timers = [{ kind: 'timer', status: 'paused', name: 'Nudeln', exp: mins(7), start: mins(-3), orig: mins(7), rest: 300 }]; // german-ok
  assert.deepEqual(buildChips(chipInput({ timers })).map(tv), [['timer', 'Nudeln', 'noch 5:00 · pausiert']]); // german-ok
});

test('buildChips: full titles; a short form from the model replaces a title, its side line goes before the time', () => {
  const events = normalizeEvents([{ start: mins(45).toISOString(), end: mins(105).toISOString(), title: 'Telefonat mit der Hausverwaltung wegen Heizung' }], NOW, z.dayKey); // german-ok
  const timers = [{ kind: 'timer', name: 'Kartoffeln für den Gemüseauflauf', exp: mins(7), start: mins(-3), orig: mins(7) }]; // german-ok
  assert.deepEqual(buildChips(chipInput({ events, timers })).map(tv), [
    ['timer', 'Kartoffeln für den Gemüseauflauf', 'noch 7:00'], ['event', 'Telefonat mit der Hausverwaltung wegen Heizung', 'in 45 Min.']]); // german-ok
  const short = new Map([['Telefonat mit der Hausverwaltung wegen Heizung', { title: 'Hausverwaltung', side: 'Telefonat' }], // german-ok
    ['Kartoffeln für den Gemüseauflauf', { title: 'Kartoffeln', side: 'für Auflauf' }]]); // german-ok
  const list = buildChips(chipInput({ events, timers, short }));
  assert.deepEqual(list.map(tv), [['timer', 'Kartoffeln', 'noch 7:00'], ['event', 'Hausverwaltung', 'Telefonat in 45 Min.']]); // german-ok
  assert.deepEqual(list.map(c => c.text), ['Kartoffeln für den Gemüseauflauf', 'Telefonat mit der Hausverwaltung wegen Heizung']); // german-ok
  assert.equal(list[1].dyn, 'Telefonat in 45 Min.'); // german-ok
});

test('buildChips: a hint about an event that has its own chip is left out', () => {
  const events = normalizeEvents([{ start: mins(45).toISOString(), end: mins(105).toISOString(), title: 'Concert' }], NOW, z.dayKey);
  const hints = [{ text: 'Concert today 21:15', calendar: 'Uni', event: 'Concert' }, { text: 'Essay due', event: 'Essay' }, 'Parcel'];
  assert.deepEqual(buildChips(chipInput({ events, hints })).map(c => [c.kind, c.title]),
    [['event', 'Concert'], ['hint', 'Essay due'], ['hint', 'Parcel']]);
});

const UNDO = { id: 'undo:u1', service: `${DOMAIN}.calendar`, data: { action: 'undo', id: 'u1' }, ask: 'Rückgängig?' }; // german-ok

test('buildChips: most important first, title and value of all kinds', () => {
  const events = normalizeEvents([{ start: mins(45).toISOString(), end: mins(105).toISOString(), title: 'Telefonat', color: '#30b3ff' }], NOW, z.dayKey);
  const list = buildChips(chipInput({
    events, rain: 'ab 22 Uhr', timers: TIMERS, reminderCalendar: 'Assistant', colors: { Uni: '#7ed99b', Assistant: '#2dd4bf' }, // german-ok
    usage: usageInfo(usageStates('notice', '345678'), USAGE, 'de'),
    music: { id: 'media_player.x', attrs: { media_title: 'Song', media_artist: 'Band', media_content_id: 'library://track/1' }, playing: false, where: 'Living room' },
    hints: [{ text: 'Frist', calendar: 'Uni', early: true }, 'Paket abholen', { text: 'Abgabe', calendar: 'Uni' }, { text: 'Changed', calendar: 'Uni', confirm: UNDO }], // german-ok
  }));
  assert.deepEqual(list.map(tv), [
    ['timer', 'Nudeln', 'noch 7:00'], ['usage', 'KI-Verbrauch hoch', '346k Tokens heute'], ['event', 'Telefonat', 'in 45 Min.'], // german-ok
    ['alarm', 'Wecker', 'morgen 7:00'], ['alarm', 'Arbeit', z.weekday(mins(4320)) + ' 20:30'], ['reminder', 'Müll', '22:30'], // german-ok
    ['hint', 'Paket abholen', ''], ['hint', 'Abgabe', ''], ['hint', 'Changed', ''], ['rain', 'Regen', 'ab 22 Uhr'], // german-ok
    ['music', 'Song', 'pausiert'], ['hint', 'Frist', ''], // german-ok
  ]);
  const byKind = k => list.filter(c => c.kind === k);
  const money = buildChips(chipInput({ usage: usageInfo({ 'sensor.usage': { state: '1.5', attributes: { level: 'save', unit_of_measurement: 'USD' } } }, { entity: 'sensor.usage', attribute: 'level' }, 'de') }));
  assert.equal(money.find(c => c.kind === 'usage').value, '$1.50 heute'); // german-ok
  assert.equal(byKind('timer')[0].dyn, 'noch 7:00'); // german-ok
  assert.equal(byKind('timer')[0].ring, '49.5 70.7');   /* ring r = 11.25 */
  assert.deepEqual(byKind('hint').map(c => [c.k, c.go, c.confirm]), [['var(--fg)', 'calendar', ''], ['#7ed99b', 'calendar', ''], ['#7ed99b', '', 'undo:u1'], ['#7ed99b', 'calendar', '']]);
  assert.equal(byKind('event')[0].dyn, 'in 45 Min.');
  assert.equal(byKind('reminder')[0].k, '#2dd4bf');
  for (const c of list) {   /* markup: icon, then title over value */
    assert.match(c.html, /^<span class="(ic|mini)"/, c.kind);
    assert.match(c.html, new RegExp('<span class="tx"><span class="t">' + c.title.replace(/[?.]/g, '\\$&') + '</span>' + (c.value ? '<span class="v[^"]*"( data-dyn)?>' : '') ), c.kind);
  }
});

test('buildChips: confirm prompt, apply chips, reminder without calendar option, english', () => {
  const apply = { id: 'apply:p1', service: 'other.apply', data: { id: 'p1' }, ask: 'Apply?' };
  const hints = [{ text: 'Changed', calendar: 'Uni', confirm: UNDO }, { text: 'Proposal', confirm: apply }];
  let list = buildChips(chipInput({ hints, confirm: 'undo:u1' }));
  assert.deepEqual(list.map(c => [c.title, c.value, c.confirm]), [['Rückgängig?', 'Nochmal tippen', 'undo:u1'], ['Proposal', undefined, 'apply:p1']]); // german-ok
  list = buildChips(chipInput({ hints, confirm: 'apply:p1', lang: 'en' }));
  assert.deepEqual([list[1].title, list[1].value], ['Apply?', 'Tap again']);
  assert.deepEqual(confirmCall(hints, 'apply:p1'), ['other', 'apply', { id: 'p1' }]);
  assert.deepEqual(confirmCall(hints, 'undo:u1'), [DOMAIN, 'calendar', { action: 'undo', id: 'u1' }]);
  assert.equal(confirmCall(hints, 'gone'), undefined);
  assert.equal(confirmCall([{ text: 'x', confirm: { id: 'bad', service: 'noDot' } }], 'bad'), undefined);
  list = buildChips(chipInput({ timers: TIMERS }));
  assert.equal(list.find(c => c.kind === 'reminder').k, 'var(--fg)');
  list = buildChips(chipInput({ timers: TIMERS, lang: 'en' }));
  assert.deepEqual(list.slice(0, 2).map(tv), [['timer', 'Nudeln', '7:00 left'], ['alarm', 'Alarm', 'tomorrow 7:00']]);
});

test('buildChips: events of today (countdown from 180 min), irregular ones the day before, all-day last; music', () => {
  const ev = (m, title = 'E') => ({ start: mins(m).toISOString(), end: mins(m + 60).toISOString(), title });
  const chips = (raw, extra) => buildChips(chipInput({ events: normalizeEvents(raw, NOW, z.dayKey), ...extra }));
  assert.deepEqual(chips([ev(181)]).map(tv), [['event', 'E', 'um 23:31']]);
  assert.equal(chips([ev(180)])[0].dyn, 'in 3 Std.');
  assert.equal(chips([ev(-4)])[0].dyn, 'jetzt'); // german-ok
  assert.equal(chips([ev(-6)]).length, 0);
  assert.equal(chips([ev(150)], { eventAheadMin: 120 })[0].value, 'um 23:00');
  assert.deepEqual(chips([ev(45, 'Schlittschuhlaufen mit Lea')]).map(tv), [['event', 'Schlittschuhlaufen mit Lea', 'in 45 Min.']]); // german-ok
  const tomorrow = ev(12 * 60, 'Elternabend'), work = d => ev(d * 24 * 60 - 12 * 60 - 30, 'Work');   /* 8:00 on later days */
  assert.deepEqual(chips([tomorrow, work(1), work(2)]).map(tv), [['event', 'Elternabend', 'morgen 8:30']]);   /* Work comes back: no notice the day before */ // german-ok
  assert.deepEqual(chips([tomorrow, work(1)], { lang: 'en' }).map(tv), [['event', 'Work', 'tomorrow 8:00'], ['event', 'Elternabend', 'tomorrow 8:30']]); // german-ok
  const allDay = { start: '2026-10-10', end: '2026-10-11', title: 'Geburtstag Oma' }; // german-ok
  const mixed = chips([allDay, ev(30, 'B'), ev(10, 'A')], { timers: TIMERS.slice(0, 1) });
  assert.deepEqual(mixed.map(tv), [['event', 'A', 'in 10 Min.'], ['event', 'B', 'in 30 Min.'], ['event', 'Geburtstag Oma', 'heute'], ['alarm', 'Wecker', 'morgen 7:00']]); // german-ok
  /* all-day today before tomorrow's events */
  const order = chips([{ start: '2026-10-10', end: '2026-10-11', title: 'Frist' }, ev(12 * 60, 'Elternabend'), ev(30, 'B')]).map(c => c.title); // german-ok
  assert.deepEqual(order, ['B', 'Frist', 'Elternabend']); // german-ok
  const radio = buildChips(chipInput({ music: { id: 'm', attrs: { media_title: 'Song', media_album_name: 'Station', media_content_id: 'library://radio/5', entity_picture: '/p?a=1&b="2"' }, playing: true, where: 'A + B' } }))[0];
  assert.deepEqual([radio.title, radio.value, radio.keep], ['Station', 'Song', true]);
  assert.match(radio.html, /<span class="mini" data-cover="\/p\?a=1&amp;b=&quot;2&quot;"><\/span>/);   /* no style attribute: set through el.style */
  const el = { dataset: { cover: '/p?a=1&b="2"' }, style: {} };
  applyCovers({ querySelectorAll: () => [el] });
  assert.equal(el.style.backgroundImage, 'url("/p?a=1&b=\\"2\\"")');
  const paused = buildChips(chipInput({ music: { id: 'm', attrs: { media_title: 'Song' }, playing: false, where: '' } }))[0];
  assert.deepEqual([paused.title, paused.value, !!paused.keep], ['Song', 'pausiert', false]); // german-ok
  assert.match(paused.html, /<span class="mini"><svg/);   /* no cover: note icon */
});

test('buildChips: pending reminders first, tap confirms', () => {
  const timers = [
    { id: 'r3', kind: 'reminder', status: 'running', name: 'Trash', exp: mins(120), start: mins(-60), orig: mins(120) },
    { id: 'r2', kind: 'reminder', status: 'pending', name: '', exp: mins(-5), start: mins(-60), orig: mins(-5) },
    { id: 'r1', kind: 'reminder', status: 'pending', name: 'Milk for the cake', exp: mins(-30), start: mins(-90), orig: mins(-30) },
    { id: 't1', kind: 'timer', status: 'running', name: 'Pasta', exp: mins(7), start: mins(-3), orig: mins(7) },
  ];
  const input = { timers, reminderCalendar: 'Assistant', colors: { Assistant: '#2dd4bf' }, hints: ['Parcel'], lang: 'en' };
  const list = buildChips(chipInput(input));
  assert.deepEqual(list.map(c => [c.kind, c.done || '']), [['reminder', 'r1'], ['reminder', 'r2'], ['timer', ''], ['reminder', ''], ['hint', '']]);
  const pending = list.filter(c => c.done);
  assert.deepEqual(pending.map(c => [c.k, c.go || '', c.cls]), [['#2dd4bf', '', 'pending'], ['#2dd4bf', '', 'pending']]);
  assert.deepEqual(pending.map(c => [c.title, c.value]), [['Milk for the cake', '20:00'], ['Reminder', '20:25']]);
  assert.ok(pending.every(c => c.html.endsWith('<path d="M18 6 6 18M6 6l12 12"/></svg>')));   /* X */
});

test('fitChips: as many as fit in one row, the least important leave first, playing music stays', () => {
  const chip = (sig, early, keep) => ({ sig, early, keep });
  const sigs = l => l.map(c => c.sig).join(' ');
  const per = n => l => Math.ceil(l.length / n);   /* rows for n chips per row */
  assert.equal(sigs(fitChips('abcdefgh'.split('').map(x => chip(x)), per(3))), 'a b c');
  assert.equal(sigs(fitChips('abcdefgh'.split('').map(x => chip(x)), per(4))), 'a b c d');
  assert.equal(sigs(fitChips([chip('a'), chip('b'), chip('c', true)], per(3))), 'a b c');
  assert.equal(sigs(fitChips([chip('a'), chip('b', true), chip('c')], per(2))), 'a c');
  assert.equal(sigs(fitChips([chip('a'), chip('b'), chip('c')], per(2))), 'a b');
  assert.equal(sigs(fitChips([chip('a'), chip('b'), chip('c'), chip('m', false, true)], per(2))), 'a m');
  assert.equal(sigs(fitChips([chip('m', false, true)], per(1))), 'm');
  assert.deepEqual(fitChips([], per(3)), []);
});

test('buildChips: a pending reminder of an earlier day shows the day', () => {
  const timers = [{ id: 'r1', kind: 'reminder', status: 'pending', name: 'Milk', exp: mins(-24 * 60), start: mins(-25 * 60), orig: mins(-24 * 60) }];
  const chip = buildChips(chipInput({ timers })).find(c => c.done);
  assert.match(chip.value, /^\S+ 20:30$/);
});

test('chipsHtml: buttons, attributes and escaping', () => {
  const html = chipsHtml([{ kind: 'hint', cls: 'hint', k: '#fff', go: '', confirm: 'undo:"x"', html: 'T' }, { kind: 'rain', k: 'var(--rain)', go: 'weather', html: 'R' },
    { kind: 'reminder', cls: 'pending', k: '#fff', done: 'id"1', html: 'M' }]);
  assert.equal(html, '<button type="button" class="chip hint" data-kind="hint" style="--k:#fff" data-confirm="undo:&quot;x&quot;">T</button>'
    + '<button type="button" class="chip" data-kind="rain" style="--k:var(--rain)" data-go="weather">R</button>'
    + '<button type="button" class="chip pending" data-kind="reminder" style="--k:#fff" data-done="id&quot;1">M</button>');
});

test('eventsPanelHtml: labels today/tomorrow/weekday, all-day, running, empty', () => {
  const events = normalizeEvents([
    { start: '2026-10-10', end: '2026-10-11', title: 'All day', color: '#222222' },
    { start: mins(-10).toISOString(), end: mins(20).toISOString(), title: 'Running', location: 'Room, X' },
    { start: '2026-10-11T08:00:00+02:00', end: '2026-10-11T09:00:00+02:00', title: '<Tomorrow>' },
    { start: '2026-10-13T08:00:00+02:00', end: '2026-10-13T09:00:00+02:00', title: 'Later' },
  ], NOW, z.dayKey);
  const text = html => html.split('<div class="ev">').slice(1).map(s => s.replace(/<[^>]+>/g, '|').replace(/\|+/g, '|'));
  assert.deepEqual(text(eventsPanelHtml(events, NOW, z, hm, 'de')), ['|All day|Heute · ganztägig|', '|Running|Heute, bis 20:50 · Room|', '|&lt;Tomorrow&gt;|Morgen, 8:00|']); // german-ok
  assert.deepEqual(text(eventsPanelHtml(events, NOW, zEn, hm, 'en')).slice(0, 2), ['|All day|Today · all day|', '|Running|Today, until 20:50 · Room|']);
  assert.match(eventsPanelHtml(events, NOW, z, hm, 'de'), /background:#222222/);
  assert.equal(eventsPanelHtml([], NOW, z, hm, 'de'), '<div class="ev-none">Keine Termine in den nächsten Tagen.</div>'); // german-ok
});

test('weatherPanelHtml: temperature, condition, high/low with rain probability, sentence, arrow', () => {
  const html = weatherPanelHtml({ state: 'cloudy', temp: 19, night: true, today: { max: 18.6, min: 9.4 }, sentence: { head: 'Regnet bis morgen Mittag.', win: [{}] }, pct: 80, lang: 'de' }); // german-ok
  assert.match(html, /^<svg class="chev"/);
  assert.match(html, /<div class="pw-temp num">19<sup>°<\/sup><\/div><div class="pw-hl num">Bewölkt<br>19° \/ 9°<span class="pct">80 %<\/span><\/div><\/div>/); // german-ok
  assert.match(html, /<div class="pw-say">Regnet bis morgen Mittag\.<\/div>$/);
  assert.doesNotMatch(html, /pchip/);
  const dry = weatherPanelHtml({ state: 'cloudy', temp: 19, night: false, today: { max: 19, min: 10 }, sentence: { head: 'Bleibt trocken.', win: [{}] }, pct: null, lang: 'en' }); // german-ok
  assert.match(dry, /<div class="pw-hl num">Cloudy<br>19° \/ 10°<\/div>/);
  const bare = weatherPanelHtml({ state: 'sunny', temp: null, night: false, today: undefined, sentence: { head: 'Vorhersage wird geladen …', win: [] }, pct: null, lang: 'en' }); // german-ok
  assert.match(bare, /<div class="pw-temp num">–<sup>°<\/sup><\/div><div class="pw-hl num">Sunny<\/div><\/div>$/);
});

test('rainPct: highest probability of the sentence window when it rains, from the given threshold on', () => {
  const h = (p, wet) => ({ p, wet });
  assert.equal(rainPct([h(10, false), h(80, true), h(60, true)], 30), 80);
  assert.equal(rainPct([h(10, false), h(30, true)], 30), 30);
  assert.equal(rainPct([h(10, false), h(20, true)], 30), null);
  assert.equal(rainPct([h(10, false), h(40, true)], 50), null);
  assert.equal(rainPct([h(70, false), h(50, false)]), null);   /* no wet hour: no number */
  assert.equal(rainPct([]), null);
});

test('shareWidth: short chips keep their width, the long ones share the rest; too narrow does not fit', () => {
  assert.deepEqual(shareWidth([300, 500], 1000, 300), [300, 500]);   /* fits: natural widths */
  assert.deepEqual(shareWidth([320, 900], 1000, 300), [320, 680]);   /* two chips: the long one gets the rest */
  assert.deepEqual(shareWidth([320, 700, 900], 1100, 300), [320, 390, 390]);   /* the long ones share equally */
  assert.deepEqual(shareWidth([400, 450, 900], 1100, 300), [366, 366, 366]);   /* all above the share: equal parts */
  assert.equal(shareWidth([500, 500, 500, 500], 1100, 300), null);   /* would go below the minimum */
  assert.deepEqual(shareWidth([], 1000, 300), []);
});

test('clockTimeHtml: 12-hour day period hangs outside the digits, 24-hour has none', () => {
  const at = new Date(Date.UTC(2026, 9, 10, 20, 30));
  const f = (loc, h12) => clockTimeHtml(new Intl.DateTimeFormat(loc, { hour: 'numeric', minute: '2-digit', hour12: h12, timeZone: 'UTC' }).formatToParts(at));
  assert.equal(f('en-US', true), '<span class="d">8</span><span class="c">:</span><span class="d">3</span><span class="d">0</span><span class="ap">PM</span>');
  assert.equal(f('de-DE', false), '<span class="d">2</span><span class="d">0</span><span class="c">:</span><span class="d">3</span><span class="d">0</span>');
  assert.ok(!f('en-US', false).includes('class="ap"'));
});

test('hmFormat: no leading zero in 12-hour locales, two digits in 24-hour; timeWithSmallPeriod', () => {
  const at = new Date(Date.UTC(2026, 9, 10, 5, 50));
  assert.equal(hmFormat('en-US', undefined, 'UTC').format(at), '5:50 AM');
  assert.equal(hmFormat('de-DE', undefined, 'UTC').format(at), '05:50');
  assert.equal(hmFormat('de-DE', true, 'UTC').resolvedOptions().hour12, true);
  assert.equal(timeWithSmallPeriod(hmFormat('en-US', undefined, 'UTC'), at), '5:50<small>AM</small>');
  assert.equal(timeWithSmallPeriod(hmFormat('de-DE', undefined, 'UTC'), at), '05:50');
});
