/* Screenshots of the panel's settings view.
   node settings.mjs [--out DIR] [--filter a,b]
   Mounts the real panel element with a mocked hass: the options flow API answers from settings-flow.json (pages captured from
   a OpenVoiceDisplay in a test Home Assistant), the translations are the integration's own files. No Home Assistant needed.
   Output: <out>/<scenario>-<lang>-<size>.png (default out/settings). Exit code 1 when a scenario fails. */
import http from 'http';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import { chromium } from 'playwright';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const COMPONENT = path.resolve(HERE, '../../custom_components/openvoicedisplay');
const FRONTEND = path.join(COMPONENT, 'frontend');
const args = process.argv.slice(2);
const opt = (name, def) => { const i = args.indexOf('--' + name); return i >= 0 ? args[i + 1] : def; };
const OUT = path.resolve(opt('out', path.join(HERE, 'out/settings')));
const FILTER = opt('filter', '').split(',').filter(Boolean);
const PORT = Number(process.env.PORT) || 28419, URL_ = 'http://localhost:' + PORT;
const PAGES = JSON.parse(fs.readFileSync(path.join(HERE, 'settings-flow.json'), 'utf8'));

/* the integration's translations as get_translations answers them: flat keys under component.<domain>. */
function flatten(object, prefix, out) {
  for (const [key, value] of Object.entries(object)) {
    if (value && typeof value === 'object') flatten(value, `${prefix}${key}.`, out);
    else out[prefix + key] = value;
  }
  return out;
}
const translations = Object.fromEntries(['de', 'en'].map(lang => {
  const file = JSON.parse(fs.readFileSync(path.join(COMPONENT, 'translations', `${lang}.json`), 'utf8'));
  return [lang, { options: flatten(file.options, 'component.openvoicedisplay.options.', {}), config: flatten(file.config, 'component.openvoicedisplay.config.', {}), selector: flatten(file.selector, 'component.openvoicedisplay.selector.', {}) }];
}));

const MAIN = 'main-entry', DEVICE = 'device-entry';
const ERRORS = { ...PAGES.general, errors: { rain_threshold: 'invalid_number', base: 'no_ai_task' } };
/* hash = where the panel opens; open = how many folded sections to unfold; click = selectors to click (optional: the control only exists when a text is long enough to fold); submit = the flow's answer to Save; act = what to do before the shot */
const SCENARIOS = {
  menu: { hash: '#settings' },
  general: { hash: `#settings/${MAIN}/general` },
  assistant: { hash: `#settings/${MAIN}/assistant` },
  module: { hash: `#settings/${MAIN}/modules/memory` },
  calendars: { hash: `#settings/${MAIN}/modules/calendars` },
  picker: { hash: `#settings/${MAIN}/assistant`, click: ['.picker-btn'] },
  more: { hash: `#settings/${MAIN}/general`, click: ['.act.more'], optional: true },
  device: { hash: `#settings/${DEVICE}`, open: 2 },
  'add-device': { hash: '#add-device' },
  'add-device-found': { hash: '#add-device', discovered: true },
  'add-device-confirm': { hash: '#add-device', discovered: true, click: ['.row.menu'], then: '.settings .actions' },
  paired: { hash: '#settings', paired: true },
  'paired-guest': { hash: '#settings', paired: true, admin: false, wait: '.view > *', check: 'display' },
  'paired-back': { hash: '#settings', paired: true, click: ['.act.back'], wait: '.view > *', check: 'left' },
  saved: { hash: `#settings/${MAIN}/general`, submit: PAGES.init, save: true },
  errors: { hash: `#settings/${MAIN}/general`, submit: ERRORS, save: true },
};

const STATES = {
  'conversation.gpt': { state: 'unknown', attributes: { friendly_name: 'GPT' } },
  'script.goodnight': { state: 'off', attributes: { friendly_name: 'Good night' } },
  'calendar.family': { state: 'off', attributes: { friendly_name: 'Family' } },
  'weather.home': { state: 'sunny', attributes: { friendly_name: 'Forecast Home' } },
  'ai_task.gpt': { state: 'unknown', attributes: { friendly_name: 'GPT task' } },
};

const PAGE = `<!doctype html><meta charset=utf-8><body style="margin:0"><script type=module>
window.start = async (sc, language, pages, translations, states) => {
  await import('/openvoicedisplay_static/rig/openvoicedisplay-panel.js');
  const flows = { current: null };
  const open = handler => { flows.current = handler; return handler === 'device-entry' ? pages.device : pages.init; };
  const next = (body) => {
    if (!('next_step_id' in body)) return sc.submit || pages.init;
    return pages[body.next_step_id] || { type: 'form', step_id: body.next_step_id, data_schema: [], flow_id: 'f' };
  };
  const answers = {
    setup: [], pairable: [],
    'config_entries/flow/progress': sc.discovered ? [{ handler: 'openvoicedisplay', flow_id: 'found1', context: { source: 'integration_discovery', title_placeholders: { name: 'Voice PE' } } }] : [],
    'settings/entries': { domain: 'openvoicedisplay', main: { entry_id: 'main-entry', title: 'OpenVoiceDisplay' }, devices: [{ entry_id: 'device-entry', title: 'Kitchen tablet' }] },
  };
  const conn = {
    addEventListener() {}, removeEventListener() {},
    subscribeMessage: async cb => {
      const message = sc.paired
        ? { type: 'registered', device_id: 'd1', config: { views: [{ name: 'clock', card: { type: 'builtin:clock' } }], language }, state: { view: 'clock', mode: 'normal', data: {}, overlay: 'idle' } }
        : { type: 'unregistered', browser_id: 'ovd-rig' };
      setTimeout(() => cb(message), 0);
      return () => {};
    },
    sendMessagePromise: async msg => {
      if (sc.admin === false && msg.type.startsWith('openvoicedisplay/')) throw new Error('unauthorized');
      if (msg.type === 'frontend/get_translations') return { resources: translations[msg.language][msg.category] };
      return answers[msg.type.replace('openvoicedisplay/', '')];
    },
  };
  const callApi = async (method, path, body) => {
    if (method === 'DELETE') return {};
    if (!path.includes('/options/')) { /* the config flow: a discovered device asks to confirm, a new one for the satellite */
      if (method === 'GET') return { flow_id: 'found1', type: 'form', step_id: 'confirm_no_area', description_placeholders: { name: 'Voice PE', area: '' }, data_schema: [] };
      return { flow_id: 'new1', type: 'form', step_id: 'satellite', data_schema: [{ name: 'satellite', required: true, selector: { entity: { domain: ['assist_satellite'] } } }] };
    }
    const result = path.endsWith('/flow') ? open(body.handler) : next(body);
    return { flow_id: 'f1', ...result };
  };
  const panel = document.createElement('openvoicedisplay-panel');
  panel.style.display = 'block';
  document.body.replaceChildren(panel);
  panel.hass = { language, connection: conn, callService() {}, callApi, states };
};
window.ready = true;
</script>`;

const TYPES = { '.js': 'text/javascript', '.json': 'application/json', '.jpg': 'image/jpeg', '.woff2': 'font/woff2' };
const server = http.createServer((req, res) => {
  const p = decodeURIComponent(new URL(req.url, URL_).pathname);
  if (p === '/page.html') { res.writeHead(200, { 'Content-Type': 'text/html' }); return res.end(PAGE); }
  const prefix = '/openvoicedisplay_static/rig/';
  const file = p.startsWith(prefix) ? path.resolve(FRONTEND, p.slice(prefix.length)) : null;
  if (!file || !file.startsWith(FRONTEND + path.sep) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(file)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
  fs.createReadStream(file).pipe(res);
}).listen(PORT);

fs.mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch();
let failed = 0;
for (const [name, sc] of Object.entries(SCENARIOS)) {
  if (FILTER.length && !FILTER.some(f => name.includes(f))) continue;
  for (const language of ['de', 'en']) {
    for (const [size, width, height] of [['desktop', 1280, 800], ['phone', 390, 844]]) {
      const ctx = await browser.newContext({ viewport: { width, height }, locale: language });
      const page = await ctx.newPage();
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
      await page.goto(`${URL_}/page.html${sc.hash}`);
      await page.waitForFunction(() => window.ready);
      await page.evaluate(([s, l, p, tr, st]) => window.start(s, l, p, tr, st), [sc, language, PAGES, translations, STATES]);
      const root = page.locator('openvoicedisplay-panel');
      try {
        await root.locator(sc.wait || '.settings .menu, .settings .field, .settings summary').first().waitFor({ timeout: 5000 });
        for (let i = 0; i < (sc.open || 0); i++) await root.locator('.settings > div > section > details > summary').nth(i).click();
        for (const selector of sc.click || []) await root.locator(selector).first().click(sc.optional ? { timeout: 1500 } : {}).catch(e => { if (!sc.optional) throw e; });
        if (sc.then) await root.locator(sc.then).first().waitFor({ timeout: 5000 });
        if (sc.check) {
          /* a paired display: the display (not the settings) is in front; after leaving the settings the address lost their route */
          await page.waitForTimeout(300);
          if (await root.locator('.settings').count()) throw new Error('settings shown instead of the display');
          if (sc.check === 'left' && page.url().includes('#settings')) throw new Error('settings route still in the address');
        }
        if (sc.save) {
          await root.locator('.primary').click();
          await root.locator(sc.submit.type === 'menu' ? '.saved' : '.banner').first().waitFor({ timeout: 5000 });
        }
        await page.screenshot({ path: path.join(OUT, `${name}-${language}-${size}.png`), fullPage: true });
      } catch (err) {
        failed++;
        console.error(`FAIL ${name} ${language} ${size}: ${err.message.split('\n')[0]}`);
      }
      if (errors.length) { failed++; console.error(`console errors in ${name} ${language} ${size}:`, errors); }
      await ctx.close();
    }
  }
}
await browser.close();
server.close();
console.log(failed ? `${failed} problem(s)` : `ok, screenshots in ${OUT}`);
process.exit(failed ? 1 : 0);
