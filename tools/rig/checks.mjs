/* Interaction checks (node rig.mjs checks): undo chip tapping and the window.openvoicedisplay wiring of the clock and info cards. */
import { UNDO_TEXT, UNDO_ASK, UNDO_ID, UNDO_CHIP } from './scenarios.mjs';

const SEL = { chip: '.chip', hintChip: '.chip.hint', weatherDate: '.dtap', answer: '.a', dots: '.a .dots', stage: '.stage' };
const BASE = ['/openvoicedisplay_static/rig/cards/base.js', 'returnMs'];

export async function runChecks(browser, o) {
  const { url, time, newContext } = o, sel = SEL;
  const fails = [], expect = (ok, what) => { if (!ok) fails.push(what); };
  const open = async sz => {
    const ctx = await newContext();
    await ctx.clock.install({ time });
    await ctx.route('**/*', r => r.request().url().startsWith(url) ? r.continue() : r.abort());
    const page = await ctx.newPage();
    await page.goto(url + '/page.html');
    await page.waitForFunction(() => window.ready);
    await page.evaluate(sz => window.show(sz), sz);
    return [ctx, page];
  };
  const drain = page => page.evaluate(() => { const a = window.calls.slice(); window.calls.length = 0; return a; });
  const center = (page, s) => page.evaluate(s => { const r = window.card.shadowRoot.querySelector(s).getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }, s);
  const chipCenter = (page, text) => page.evaluate(([s, text]) => {
    const c = [...window.card.shadowRoot.querySelectorAll(s)].find(e => e.textContent.includes(text)), r = c.getBoundingClientRect();
    return [r.x + r.width / 2, r.y + r.height / 2];
  }, [sel.chip, text]);

  /* 1. undo chip: first tap asks, second tap calls once; the list rebuild keeps the prompt; without a second tap it falls back after 5 s */
  try {
    let [ctx, page] = await open({ card: 'clock', mut: UNDO_CHIP });
    const state = () => page.evaluate(s => ({
      texts: [...window.card.shadowRoot.querySelectorAll(s.hintChip)].map(e => e.textContent), calls: window.calls,
      path: location.pathname, detail: window.card.shadowRoot.querySelector(s.stage).classList.contains('detail')
    }), sel);
    const tap = async text => { const [x, y] = await chipCenter(page, text); await page.mouse.click(x, y); };
    await page.evaluate(() => { window.calls = []; });
    const path0 = (await state()).path;
    await tap(UNDO_TEXT);
    let s = await state();
    expect(s.texts.some(x => x.includes(UNDO_ASK)) && !s.texts.includes(UNDO_TEXT), 'undo, 1st tap: prompt missing ' + JSON.stringify(s.texts));
    expect(!s.calls.length && !s.detail, 'undo, 1st tap: call/detail ' + JSON.stringify(s.calls));
    await page.evaluate(() => { const a = window.card._hass.states['sensor.openvoicedisplay_planner'].attributes; a.chips = ['New hint', ...a.chips]; });
    await page.clock.runFor(1100);
    s = await state();
    expect(s.texts.some(x => x.includes(UNDO_ASK)) && s.texts.includes('New hint'), 'undo, rebuild: prompt lost ' + JSON.stringify(s.texts));
    await page.evaluate(() => { window.calls.length = 0; });
    await tap(UNDO_ASK);
    s = await state();
    const want = JSON.stringify(['openvoicedisplay', 'calendar', { action: 'undo', id: UNDO_ID }]);
    expect(s.calls.length === 1 && JSON.stringify(s.calls[0]) === want, 'undo, 2nd tap: call ' + JSON.stringify(s.calls));
    expect(s.texts.includes(UNDO_TEXT) && s.path === path0 && !s.detail, 'undo, 2nd tap: text/view ' + JSON.stringify(s.texts));
    await page.evaluate(() => { window.calls.length = 0; });
    await tap(UNDO_TEXT);
    await page.clock.runFor(4000);
    s = await state();
    expect(s.texts.some(x => x.includes(UNDO_ASK)), 'undo, after 4 s: prompt gone');
    await page.clock.runFor(2100);
    s = await state();
    expect(s.texts.includes(UNDO_TEXT) && !s.calls.length && s.path === path0, 'undo, after 6 s: ' + JSON.stringify(s.texts) + ' ' + JSON.stringify(s.calls));
    await ctx.close();

    /* 2. window.openvoicedisplay wiring: date tap -> navigate, double tap -> set_mode normal, hold -> mic switch, mode and data messages, return time */
    [ctx, page] = await open({ card: 'clock' });
    const dev = await page.evaluate(() => window.openvoicedisplay.deviceId), mute = await page.evaluate(() => window.openvoicedisplay.config.mute);
    let [x, y] = await center(page, sel.weatherDate);
    await page.mouse.click(x, y);
    let a = await drain(page);
    expect(JSON.stringify(a) === JSON.stringify([['openvoicedisplay', 'navigate', { device_id: dev, view: 'weather' }]]), 'date tap: ' + JSON.stringify(a));
    await page.clock.runFor(500);
    await page.mouse.click(640, 400); await page.mouse.click(640, 400);
    a = await drain(page);
    expect(JSON.stringify(a) === JSON.stringify([['openvoicedisplay', 'set_mode', { device_id: dev, mode: 'normal' }]]), 'double tap: ' + JSON.stringify(a));
    await page.clock.runFor(500);
    await page.mouse.move(640, 400); await page.mouse.down(); await page.clock.runFor(700); await page.mouse.up();
    a = await drain(page);
    expect(JSON.stringify(a) === JSON.stringify([['switch', 'toggle', { entity_id: mute }]]), 'hold: ' + JSON.stringify(a));
    await page.evaluate(() => window.openvoicedisplay.send('mode', { mode: 'night' }));
    expect(await page.evaluate(s => window.card.classList.contains('night') && window.card.shadowRoot.querySelector(s).classList.contains('night'), sel.stage), 'mode night: class missing');
    await page.evaluate(() => window.openvoicedisplay.send('mode', { mode: 'normal' }));
    expect(await page.evaluate(() => !window.card.classList.contains('night')), 'mode normal: class stays');
    const [basePath, fn] = BASE;
    const ms = await page.evaluate(async ([basePath, fn]) => {
      const B = await import(basePath), h = window.card._hass, ret = h.entities['number.rig_echo_return_seconds'], v = [B[fn](h)];
      h.states[ret.entity_id].state = '30'; v.push(B[fn](h));
      delete h.entities[ret.entity_id]; delete h.states[ret.entity_id]; v.push(B[fn](h));
      return v;
    }, [basePath, fn]);
    expect(JSON.stringify(ms) === '[15000,30000,15000]', 'return time: ' + JSON.stringify(ms));
    await ctx.close();
    [ctx, page] = await open({ card: 'info', info: { message: 'Old' } });
    const text = () => page.evaluate(s => window.card.shadowRoot.querySelector(s).textContent, sel.answer);
    expect(await text() === 'Old', 'info: start ' + await text());
    await page.evaluate(() => window.openvoicedisplay.send('data', { view: 'visual', data: { message: 'Wrong view' } }));
    expect(await text() === 'Old', 'info: foreign view changes text');
    await page.evaluate(() => window.openvoicedisplay.send('data', { view: 'info', data: { message: 'New' } }));
    expect(await text() === 'New', 'info: new data ' + await text());
    await page.evaluate(() => window.openvoicedisplay.send('data', { view: 'info', data: { loading: true } }));
    expect(await page.evaluate(s => !!window.card.shadowRoot.querySelector(s), sel.dots), 'info: loading without dots');
    await ctx.close();
  } catch (e) { fails.push('check aborted: ' + String(e.stack).split('\n').slice(0, 4).join(' ; ')); }
  return fails;
}
