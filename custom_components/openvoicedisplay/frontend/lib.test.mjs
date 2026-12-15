import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fill, browserId, throttle, pairingTarget, autoPair, pickDevice } from './lib.js';

test('fill replaces {{key}} in nested strings', () => {
  assert.deepEqual(
    fill({ type: 'iframe', url: '{{url}}', x: ['a{{n}}'], k: 1 }, { url: 'https://a', n: 2 }),
    { type: 'iframe', url: 'https://a', x: ['a2'], k: 1 });
  assert.deepEqual(fill({ url: '{{missing}}' }, {}), { url: '' });
});

const jar = () => ({
  cookies: {},
  get cookie() { return Object.entries(this.cookies).map(c => c.join('=')).join('; '); },
  set cookie(text) { const [key, value] = text.split(';')[0].split('='); this.cookies[key] = value; this.last = text; },
});

test('browserId gives a stored random id', () => {
  const doc = jar();
  const store = new Map();
  const ls = { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  const a = browserId(ls, 'openvoicedisplay', doc);
  assert.match(a, /^ovd-[0-9a-f]{32}$/);
  assert.equal(browserId(ls, 'openvoicedisplay', doc), a);
  assert.deepEqual([...store.keys()], ['openvoicedisplay_browser_id']); // the key stays stable
  assert.notEqual(browserId(ls, 'other', doc), a); // per domain
});

test('browserId survives a logout, which empties localStorage', () => {
  const store = new Map();
  const ls = { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  const doc = jar();
  doc.cookie = 'other=1';
  const id = browserId(ls, 'openvoicedisplay', doc);
  assert.match(doc.last, /; path=\/openvoicedisplay; max-age=\d+; samesite=strict/);
  store.clear();
  assert.equal(browserId(ls, 'openvoicedisplay', doc), id);
  assert.equal(store.get('openvoicedisplay_browser_id'), id);
});

test('throttle sends first call, then one trailing call', async () => {
  const calls = [];
  const t = throttle(() => calls.push(Date.now()), 50);
  t(); t(); t();
  assert.equal(calls.length, 1);
  await new Promise(r => setTimeout(r, 80));
  assert.equal(calls.length, 2);
});

import { versionFromUrl, domainFromUrl, keepSubscribed } from './lib.js';

test('versionFromUrl reads the version the module was loaded with', () => {
  assert.equal(versionFromUrl('http://ha:8123/openvoicedisplay_static/0.2.0/openvoicedisplay-panel.js'), '0.2.0');
  assert.equal(versionFromUrl('http://ha:8123/my_view_static/1.0.0b1/my_view-panel.js?x=1'), '1.0.0b1');
  assert.equal(versionFromUrl('http://ha/x.js'), '');
});

test('domainFromUrl reads the domain from the static path', () => {
  assert.equal(domainFromUrl('http://ha:8123/openvoicedisplay_static/0.2.0/openvoicedisplay-panel.js'), 'openvoicedisplay');
  assert.equal(domainFromUrl('https://ha.example/my_view_static/0.2.0/my_view-panel.js'), 'my_view');
  assert.equal(domainFromUrl('http://ha/x.js'), '');
});

test('the panel spells no domain itself', async () => {
  const { readFile } = await import('node:fs/promises');
  const src = await readFile(new URL('./openvoicedisplay-panel.js', import.meta.url), 'utf8');
  const code = src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/.*$/gm, '');
  assert.equal(code.match(/openvoicedisplay/g), null);
  assert.match(code, /import \{[^}]*\bDOMAIN\b[^}]*\} from '\.\/lib\.js'/);
  assert.match(code, /customElements\.define\(`\$\{DOMAIN\}-panel`/);
  assert.match(code, /type: `\$\{DOMAIN\}\/subscribe`/);
  assert.match(code, /callService\(DOMAIN, 'navigate'/);
});

function fakeConn() {
  const listeners = {};
  const conn = {
    attempts: 0, failUntil: 0, unsubscribed: 0,
    addEventListener: (t, fn) => { listeners[t] = fn; },
    removeEventListener: t => { delete listeners[t]; },
    fire: t => listeners[t] && listeners[t](),
    subscribeMessage: async (cb, msg) => {
      conn.attempts += 1;
      if (conn.attempts <= conn.failUntil) throw { code: 'unknown_command' };
      conn.cb = cb; conn.msg = msg;
      return () => { conn.unsubscribed += 1; };
    },
  };
  return conn;
}

test('keepSubscribed retries until the command exists', async () => {
  const conn = fakeConn();
  conn.failUntil = 2;
  const got = [];
  const stop = keepSubscribed(conn, { type: 'x' }, m => got.push(m), 10);
  await new Promise(r => setTimeout(r, 60));
  assert.equal(conn.attempts, 3);
  conn.cb('hello');
  assert.deepEqual(got, ['hello']);
  stop();
  assert.equal(conn.unsubscribed, 1);
});

test('keepSubscribed subscribes again after reconnect (ready)', async () => {
  const conn = fakeConn();
  keepSubscribed(conn, { type: 'x' }, () => {}, 10);
  await new Promise(r => setTimeout(r, 5));
  conn.fire('ready');
  await new Promise(r => setTimeout(r, 5));
  assert.equal(conn.attempts, 2);
});

import { builtinCard, serviceData, BUILTIN_CARDS } from './lib.js';

test('builtinCard resolves shipped cards below the assets URL', () => {
  const assets = 'http://ha:8123/openvoicedisplay_static/0.13.0/cards/';
  assert.deepEqual(builtinCard('builtin:clock', 'openvoicedisplay', assets), {
    name: 'clock', module: `${assets}clock.js`, tag: 'openvoicedisplay-clock-card',
  });
  assert.equal(builtinCard('builtin:visual', 'my_view', assets).module, `${assets}visual/visual.js`);
  assert.equal(builtinCard('builtin:visual', 'my_view', assets).tag, 'my_view-visual-card');
  assert.match(builtinCard('builtin:nope', 'openvoicedisplay', assets).error, /builtin:nope/);
  assert.equal(builtinCard('builtin:nope', 'openvoicedisplay', assets).module, undefined);
  assert.equal(builtinCard('custom:my-clock-card', 'openvoicedisplay', assets), null);
  assert.equal(builtinCard('clock', 'openvoicedisplay', assets), null); // HA's own clock card
});

test('BUILTIN_CARDS matches the Python list (const.py)', async () => {
  const { readFile } = await import('node:fs/promises');
  const constPy = await readFile(new URL('../const.py', import.meta.url), 'utf8');
  const list = /BUILTIN_CARDS = \(([^)]*)\)/.exec(constPy)[1].match(/"(\w+)"/g).map(s => s.slice(1, -1));
  assert.deepEqual(list, BUILTIN_CARDS);
});

test('serviceData adds device_id only where the service takes it', () => {
  const services = { openvoicedisplay: { timer_stop: { fields: { device_id: {}, snooze: {} } }, timer_cancel: { fields: { timer_id: {} } } } };
  assert.deepEqual(serviceData(services, 'openvoicedisplay', 'timer_stop', { snooze: true }, 'd1'), { device_id: 'd1', snooze: true });
  assert.deepEqual(serviceData(services, 'openvoicedisplay', 'timer_stop', { device_id: 'x' }, 'd1'), { device_id: 'x' });
  assert.deepEqual(serviceData(services, 'openvoicedisplay', 'timer_cancel', { timer_id: ['a'] }, 'd1'), { timer_id: ['a'] });
  assert.deepEqual(serviceData(undefined, 'openvoicedisplay', 'calendar', { action: 'undo' }, 'd1'), { action: 'undo' });
});

test('keepSubscribed resubscribe() replaces the subscription', async () => {
  const conn = fakeConn();
  const sub = keepSubscribed(conn, { type: 'x' }, () => {}, 10);
  await new Promise(r => setTimeout(r, 5));
  sub.resubscribe();
  await new Promise(r => setTimeout(r, 5));
  assert.equal(conn.attempts, 2);
  assert.equal(conn.unsubscribed, 1);
});

test('domain from a card module url below cards/', () => {
  assert.equal(domainFromUrl('http://h/openvoicedisplay_static/0.13.0/cards/visual/visual.js'), 'openvoicedisplay');
  assert.equal(versionFromUrl('http://h/openvoicedisplay_static/0.13.0/cards/clock.js'), '0.13.0');
});

test('cardsStale: views, background or language changed → rebuild the cards', async () => {
  const { cardsStale } = await import('./lib.js');
  const cfg = { views: [{ name: 'clock' }], background: null, language: null, sources: { weather: null } };
  assert.equal(cardsStale(undefined, cfg), true);
  assert.equal(cardsStale(cfg, { ...cfg, sources: { weather: 'sensor.w' } }), false);   /* cards read sources live */
  assert.equal(cardsStale(cfg, { ...cfg, views: [{ name: 'alarm' }] }), true);
  assert.equal(cardsStale(cfg, { ...cfg, background: '/local/bg.jpg' }), true);
  assert.equal(cardsStale(cfg, { ...cfg, language: 'en' }), true);
});

function memory() {
  const store = new Map();
  return { store, getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
}

test('fill keeps only http(s) URLs in URL fields', () => {
  const card = { type: 'iframe', url: '{{url}}', other: '{{url}}', nested: { thumb_url: 'x{{url}}' } };
  assert.deepEqual(fill(card, { url: 'javascript:alert(1)' }), { type: 'iframe', url: '', other: 'javascript:alert(1)', nested: { thumb_url: '' } });
  assert.equal(fill(card, { url: 'data:text/html,x' }).url, '');
  assert.equal(fill(card, { url: '//evil.example' }).url, '');
  assert.equal(fill(card, { url: 'https://a.example/x' }).url, 'https://a.example/x');
  assert.equal(fill({ url: '/local/page.html' }, {}).url, '/local/page.html');
});

test('pairingTarget: the URL beats the remembered choice', () => {
  const ls = memory();
  assert.equal(pairingTarget('', ls, 'openvoicedisplay'), null);
  ls.setItem('openvoicedisplay_device', 'abc');
  assert.equal(pairingTarget('', ls, 'openvoicedisplay'), 'abc');
  assert.equal(pairingTarget('?device=Kitchen%20Echo', ls, 'openvoicedisplay'), 'Kitchen Echo');
  assert.equal(pairingTarget('?device=x', ls, 'other'), 'x');
  assert.equal(pairingTarget('', ls, 'other'), null);
});

test('autoPair pairs without a click and remembers; no target or a refusal gives false', async () => {
  const ls = memory();
  const sent = [];
  const ok = { sendMessagePromise: async m => { sent.push(m); } };
  assert.equal(await autoPair(ok, 'openvoicedisplay', ls, 'ovd-1', ''), false);
  assert.equal(sent.length, 0);
  assert.equal(await autoPair(ok, 'openvoicedisplay', ls, 'ovd-1', '?device=Kitchen'), true);
  assert.deepEqual(sent, [{ type: 'openvoicedisplay/pair', browser_id: 'ovd-1', device: 'Kitchen' }]);
  assert.equal(ls.getItem('openvoicedisplay_device'), 'Kitchen');
  const refuse = { sendMessagePromise: async () => { throw { code: 'unknown_device' }; } };
  const other = memory();
  assert.equal(await autoPair(refuse, 'openvoicedisplay', other, 'ovd-1', '?device=Nope'), false);
  assert.equal(other.getItem('openvoicedisplay_device'), null);
});

test('autoPair never forces and reports a device that is shown elsewhere', async () => {
  const ls = memory();
  const sent = [];
  const taken = { sendMessagePromise: async m => { sent.push(m); throw { code: 'device_taken' }; } };
  assert.equal(await autoPair(taken, 'openvoicedisplay', ls, 'ovd-1', '?device=Kitchen'), 'taken');
  assert.equal(sent[0].force, undefined);
  assert.equal(ls.getItem('openvoicedisplay_device'), null);
});

test('pickDevice pairs, remembers and passes a refusal on', async () => {
  const ls = memory();
  const sent = [];
  await pickDevice({ sendMessagePromise: async m => { sent.push(m); } }, 'openvoicedisplay', ls, 'ovd-1', 'e1');
  assert.deepEqual(sent, [{ type: 'openvoicedisplay/pair', browser_id: 'ovd-1', device: 'e1', force: true }]);
  assert.equal(ls.getItem('openvoicedisplay_device'), 'e1');
  const refuse = { sendMessagePromise: async () => { throw new Error('no'); } };
  await assert.rejects(pickDevice(refuse, 'openvoicedisplay', memory(), 'ovd-1', 'e2'));
});
