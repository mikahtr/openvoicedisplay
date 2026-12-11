import { test, beforeEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import * as B from './base.js';

/* minimal window.openvoicedisplay like the panel builds it */
function openvoicedisplay(extra = {}) {
  const handlers = {};
  const ovd = {
    deviceId: 'dev1', mode: 'normal', calls: [], modes: [],
    config: { mute: 'switch.echo_mute', sources: { weather: 'sensor.ovd_weather', timers: 'sensor.echo_timer', return_seconds: 'number.echo_return', hints: ['sensor.x_hints'] } },
    on(type, fn) { (handlers[type] ||= new Set()).add(fn); return () => handlers[type].delete(fn); },
    emit(type, msg) { for (const fn of handlers[type] || []) fn(msg); },
    handlers,
    setMode(m) { ovd.modes.push(m); },
    call(service, data) { ovd.calls.push([service, data]); return Promise.reject(new Error('x')); },
    ...extra,
  };
  return ovd;
}
const classList = () => { const s = new Set(); return { toggle: (c, on) => (on ? s.add(c) : s.delete(c)), contains: c => s.has(c) }; };

beforeEach(() => { globalThis.window = { openvoicedisplay: openvoicedisplay(), innerWidth: 0, innerHeight: 0 }; });

test('base exposes its contract', () => {
  for (const name of ['tokens', 'nightTokens', 'alpha', 'background', 'STAGE_CSS', 'NIGHT_CSS', 'fitStage', 'connect', 'disconnect',
    'fadeIn', 'applyNight', 'FONT', 'loadFont', 'gestures', 'call', 'callDomain', 'sources', 'timers', 'returnMs', 't',
    'locale', 'icon', 'iconCss', 'conditionText', 'timeHelpers', 'weatherModel', 'isNight', 'rainSentence', 'calendarColor',
    'esc', 'registered', 'backgroundUrl', 'VIGNETTE', 'DEFAULT_BACKGROUND', 'language', 'extend']) {
    assert.ok(name in B, name);
  }
});

test('sources: panel config, null for missing ones', () => {
  assert.deepEqual(B.sources(), { weather: 'sensor.ovd_weather', calendar: null, speakers: null,
    timers: 'sensor.echo_timer', return_seconds: 'number.echo_return', display_size: null, hints: ['sensor.x_hints'] });
  globalThis.window = {};
  assert.deepEqual(Object.values(B.sources()), [null, null, null, null, null, null, []]);
});

test('timers and returnMs read the source entities', () => {
  const hass = { states: { 'sensor.echo_timer': { attributes: { timers: [{ id: 1 }] } }, 'number.echo_return': { state: '30' } } };
  assert.deepEqual(B.timers(hass), [{ id: 1 }]);
  assert.equal(B.returnMs(hass), 30000);
  assert.deepEqual(B.timers({ states: {} }), []);
  assert.equal(B.returnMs({ states: { 'number.echo_return': { state: 'unavailable' } } }), 15000);
  globalThis.window = {};
  assert.deepEqual(B.timers(hass), []);
  assert.equal(B.returnMs(hass), 15000);
});

test('weatherModel uses sources().weather', () => {
  const hass = { states: { 'sensor.ovd_weather': { attributes: { now: { c: 'sunny', temp: 20 } } } } };
  assert.deepEqual([B.weatherModel(hass, new Date()).state, B.weatherModel(hass, new Date()).temp], ['sunny', 20]);
});

test('background: card config → device option → shipped image, gradient only as fallback', () => {
  window.openvoicedisplay.assets = 'http://ha/openvoicedisplay_static/1/cards/';
  assert.equal(B.backgroundUrl({}), 'http://ha/openvoicedisplay_static/1/cards/assets/background.jpg');
  assert.equal(B.background({}), B.VIGNETTE + ", center / cover no-repeat url(\"http://ha/openvoicedisplay_static/1/cards/assets/background.jpg\"), " + B.DEFAULT_BACKGROUND);
  delete window.openvoicedisplay.assets;
  assert.match(B.backgroundUrl({}), /\/cards\/assets\/background\.jpg$/);   /* next to base.js */
  window.openvoicedisplay.config.background = '/local/openvoicedisplay/background.jpg';
  assert.equal(B.backgroundUrl(), '/local/openvoicedisplay/background.jpg');
  /* the default overlay for a background image; the gradient underneath only shows when the image fails */
  assert.equal(B.background({}), "radial-gradient(ellipse at 50% 42%, rgba(0, 0, 0, 0) 45%, rgba(0, 0, 0, 0.4) 100%), center / cover no-repeat url(\"/local/openvoicedisplay/background.jpg\"), " + B.DEFAULT_BACKGROUND);
  assert.equal(B.backgroundUrl({ background: '/x.jpg' }), '/x.jpg');
  assert.equal(B.backgroundUrl({ background: 'https://cdn.example.com/a b.jpg'.replace(' ', '%20') }), 'https://cdn.example.com/a%20b.jpg');
  /* anything that could break out of url("…") falls back to the next source */
  for (const bad of ['/x.jpg");color:red;("', "/x.jpg')", 'javascript:alert(1)', 'data:image/png;base64,AAAA', '/a b.jpg', '/x.jpg\\', 42]) {
    assert.equal(B.backgroundUrl({ background: bad }), '/local/openvoicedisplay/background.jpg', String(bad));
  }
  assert.match(B.NIGHT_CSS, /\.bg \{ background: radial-gradient/);
});

test('setBackground: image src, removed again when it fails (NIGHT_CSS gradient shows)', () => {
  const attrs = {};
  const img = { set src(v) { attrs.src = v; }, removeAttribute: n => delete attrs[n] };
  B.setBackground(img, { background: '/x.jpg' });
  assert.equal(attrs.src, '/x.jpg');
  img.onerror();
  assert.equal('src' in attrs, false);
});

test('call goes through window.openvoicedisplay.call and logs errors; callDomain uses hass', async t => {
  const logged = t.mock.method(console, 'error', () => {});
  B.call('timer_cancel', { id: 'a' });
  B.call('timer_stop');
  assert.deepEqual(window.openvoicedisplay.calls, [['timer_cancel', { id: 'a' }], ['timer_stop', {}]]);
  window.openvoicedisplay.call = () => { throw new Error('boom'); };
  B.call('x');
  globalThis.window = {};
  B.call('x');
  const seen = [];
  B.callDomain({ callService: (...a) => { seen.push(a); return Promise.reject(new Error('y')); } }, 'media_player', 'media_pause', { entity_id: 'media_player.a' });
  assert.deepEqual(seen, [['media_player', 'media_pause', { entity_id: 'media_player.a' }]]);
  B.callDomain(undefined, 'a', 'b', {});
  await new Promise(r => setTimeout(r, 0));
  /* two rejected timer calls, the thrown 'boom', the rejected media_pause */
  assert.equal(logged.mock.callCount(), 4);
  assert.ok(logged.mock.calls.some(c => c.arguments.some(a => a instanceof Error && a.message === 'boom')));
});

test('applyNight follows the mode; disconnect clears all subscriptions', () => {
  const card = { classList: classList() }, stage = { classList: classList() };
  B.applyNight(card, stage);
  assert.equal(card.classList.contains('night'), false);
  window.openvoicedisplay.mode = 'night';
  window.openvoicedisplay.emit('mode', { mode: 'night' });
  assert.equal(card.classList.contains('night'), true);
  assert.equal(stage.classList.contains('night'), true);
  assert.equal(window.openvoicedisplay.handlers.mode.size, 1);
  let ro = 0, gest = 0, data = 0;
  Object.assign(card, { _iv: 0, _gesturesOff: () => gest++, _ro: { disconnect: () => ro++ }, _dataOff: () => data++ });
  B.disconnect(card);
  assert.deepEqual([ro, gest, data, card._ro, card._modeOff, card._dataOff], [1, 1, 1, null, null, null]);
  assert.equal(window.openvoicedisplay.handlers.mode.size, 0);
});

test('fitStage centres the 1280 × 800 stage', () => {
  const stage = { style: {} };
  assert.equal(B.fitStage({ clientWidth: 1280, clientHeight: 1000 }, stage), 1);
  assert.equal(stage.style.transform, 'translate(0.0px,100.0px) scale(1.0000)');
  assert.equal(B.fitStage({ clientWidth: 0, clientHeight: 0 }, stage), 0);
  let fits = 0;
  B.connect({}, () => fits++);
  assert.equal(fits, 1);
});

test('esc', () => {
  assert.equal(B.esc('<a href="x">&'), '&lt;a href=&quot;x&quot;&gt;&amp;');
  assert.equal(B.esc(null), '');
  assert.equal(B.esc("it's"), 'it&#39;s');
});

test('fadeIn animates opacity and scale (stage: around its centre)', () => {
  const calls = [];
  B.fadeIn({ animate: (k, o) => calls.push([k, o]) }, true);
  assert.deepEqual(calls[0][0], [{ opacity: 0 }, { opacity: 1 }]);
  assert.equal(calls[1][0][0].transform, 'translate(19.2px,12px) scale(.97)');
  assert.equal(calls[1][1].composite, 'add');
});

test('gestures: hold toggles mute, double tap sets mode normal, tap passes through, move cancels hold', () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  try {
    const h = {};
    const root = { addEventListener: (t, fn) => { h[t] = fn; } };
    const svc = [], taps = [], dbl = [];
    const card = { _hass: { callService: (...a) => svc.push(a) } };
    B.gestures(root, card, { tap: e => taps.push(e), double: e => dbl.push(e) });
    const p = (x = 0, y = 0) => ({ clientX: x, clientY: y });

    h.pointerdown(p()); mock.timers.tick(600); h.click({});
    assert.deepEqual(svc, [['switch', 'toggle', { entity_id: 'switch.echo_mute' }]]);
    assert.equal(taps.length, 0); // the click after a hold is swallowed

    h.pointerdown(p()); h.pointermove(p(10, 5)); mock.timers.tick(700);
    assert.equal(svc.length, 1); // moved > 12 px: no hold

    mock.timers.tick(1000);
    h.click('a'); assert.deepEqual(taps, ['a']);
    mock.timers.tick(200); h.click('b');
    assert.deepEqual(window.openvoicedisplay.modes, ['normal']);
    assert.deepEqual(dbl, ['b']);
    mock.timers.tick(400); h.click('c');
    assert.deepEqual(taps, ['a', 'c']);
  } finally {
    mock.timers.reset();
  }
});

test('language-bound wrappers', () => {
  window.openvoicedisplay.config.language = 'de';
  assert.equal(B.conditionText('sunny'), 'Sonnig');
  assert.equal(B.conditionText('sunny', 'en'), 'Sunny');
  assert.equal(B.locale(), 'de');
  assert.equal(B.timeHelpers({ config: { time_zone: 'Europe/Berlin' } }, 'en').weekday(new Date('2026-10-10T12:00:00Z')), 'Sat');
  assert.equal(B.rainSentence([], new Date(), B.timeHelpers({}), 0, null).head, 'Vorhersage wird geladen …'); // german-ok
});

test('elementName: <domain>-<name>-card from the card module URL (one helper for all cards, via registerCard)', async () => {
  assert.equal(B.elementName('http://h/my_view_static/0.13.0/cards/clock.js', 'clock'), 'my_view-clock-card');
  assert.equal(B.elementName('http://h/openvoicedisplay_static/0.13.0/cards/visual/visual.js', 'visual'), 'openvoicedisplay-visual-card');
  assert.equal(B.elementName('file:///x/cards/alarm.js', 'alarm'), 'openvoicedisplay-alarm-card');
  const { readFileSync } = await import('node:fs');
  for (const f of ['clock', 'alarm', 'info', 'weather', 'calendar', 'music', 'visual/visual']) {
    const code = readFileSync(new URL('./' + f + '.js', import.meta.url), 'utf8');
    assert.doesNotMatch(code, /_static\\\//, f);
    assert.match(code, /registerCard\(import\.meta\.url, '/, f);
  }
});

test('StageCard: config copy, size, missing config on connect, teardown on disconnect', () => {
  const card = new B.StageCard();
  card.connectedCallback();
  assert.deepEqual(card._cfg, {});
  const cfg = { a: 1 };
  card.setConfig(cfg);
  assert.notEqual(card._cfg, cfg);
  assert.equal(card.getCardSize(), 12);
  let off = 0;
  card._dataOff = () => off++;
  card.disconnectedCallback();
  assert.equal(off, 1);
  assert.equal(card._dataOff, null);
});

test('errorHtml escapes the exception text (it may carry entity data)', () => {
  B.extend({ de: { 'x.error': 'DE: {msg}' }, en: { 'x.error': 'EN: {msg}' } });
  const html = B.errorHtml('x.error', new Error('<img src=x onerror="alert(1)">'), 'de');
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('DE: &lt;img src=x onerror=&quot;alert(1)&quot;&gt;'));
  assert.ok(B.errorHtml('x.error', 'a & b', 'en').includes('EN: a &amp; b'));
});

test('weather and calendar cards render errors through errorHtml', async () => {
  const { readFileSync } = await import('node:fs');
  for (const f of ['weather', 'calendar']) {
    const code = readFileSync(new URL('./' + f + '.js', import.meta.url), 'utf8');
    assert.doesNotMatch(code, /e && e\.message/, f);
    assert.match(code, /errorHtml\('/, f);
  }
});

test('displayOption: card config, then device display options, then the fallback', () => {
  assert.equal(B.displayOption({}, 'rain_ahead_h', 6), 6);
  window.openvoicedisplay.config.display = { rain_ahead_h: 3, event_ahead_min: '90' };
  assert.equal(B.displayOption({}, 'rain_ahead_h', 6), 3);
  assert.equal(B.displayOption({ rain_ahead_h: 8 }, 'rain_ahead_h', 6), 8);
  assert.equal(B.displayOption(undefined, 'event_ahead_min', 180), 90);
  assert.equal(B.rainThreshold({}), 30);
  window.openvoicedisplay.config.display.rain_threshold = 50;
  assert.equal(B.rainThreshold({}), 50);
});

test('uiScale: a view-row ui_scale wins, else the display size number, else 1', () => {
  window.openvoicedisplay.config.sources.display_size = 'number.echo_size';
  const hass = { states: { 'number.echo_size': { state: '125' } } };
  assert.equal(B.uiScale(hass, {}), 1.25);
  assert.equal(B.uiScale(hass, { ui_scale: 1.5 }), 1.5);
  assert.equal(B.uiScale({ states: { 'number.echo_size': { state: 'unavailable' } } }, {}), 1);
  assert.equal(B.uiScale(hass, undefined), 1.25);
});

test('stageSize: phone portrait gets the narrow full-height stage, every other screen the 1280 × 800 stage', () => {
  assert.deepEqual(B.stageSize(390, 844), { lw: 720, lh: 844 * 720 / 390, s: 390 / 720 });
  for (const [w, h] of [[960, 480], [1280, 800], [1200, 1920], [1920, 1080], [600, 1000]]) {
    const r = B.stageSize(w, h);
    if (w === 600) assert.equal(r.lw, 720); else assert.deepEqual(r, { lw: 1280, lh: 800, s: Math.min(w / 1280, h / 800) });
  }
  const stage = { style: {} };
  B.fitStage({ clientWidth: 390, clientHeight: 844 }, stage);   /* cards that did not opt in keep the 1280 stage */
  assert.equal(stage.style.width, '1280px');
  B.fitStage({ clientWidth: 390, clientHeight: 844 }, stage, true);
  assert.equal(stage.style.width, '720px');
});
