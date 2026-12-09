/* Screenshots of the panel's setup page.
   node setup.mjs [--out DIR] [--filter a,b]
   The rig page only renders cards, so this script mounts the real panel element with a mocked hass connection that
   answers the setup commands from the scenarios below; no Home Assistant needed. Output: <out>/<scenario>-<lang>-<size>.png
   (default out/setup). Exit code 1 when a scenario fails its check. */
import http from 'http';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import { chromium } from 'playwright';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND = path.resolve(HERE, '../../custom_components/openvoicedisplay/frontend');
const args = process.argv.slice(2);
const opt = (name, def) => { const i = args.indexOf('--' + name); return i >= 0 ? args[i + 1] : def; };
const OUT = path.resolve(opt('out', path.join(HERE, 'out/setup')));
const FILTER = opt('filter', '').split(',').filter(Boolean);
const PORT = Number(process.env.PORT) || 28418, URL_ = 'http://localhost:' + PORT;

const line = (text, values = {}) => ({ text: `setup.${text}`, values });
const link = (text, href) => ({ id: 'link', text: `setup.action.${text}`, href });
const agent = {
  missing: { key: 'agent', state: 'missing', lines: [line('agent.unset')], action: { id: 'choose', text: 'setup.action.choose_agent', choices: [{ id: 'conversation.gpt', name: 'GPT' }, { id: 'conversation.local', name: 'Ollama local' }] } },
  none: { key: 'agent', state: 'missing', lines: [line('agent.none')], action: link('add_integration', '/config/integrations/dashboard') },
  api: { key: 'agent', state: 'missing', lines: [line('agent.api_missing', { name: 'GPT' })], action: link('open', '/config/integrations/integration/openai_conversation') },
  done: { key: 'agent', state: 'done', lines: [line('agent.done', { name: 'GPT' })], action: null },
};
const speech = {
  missing: { key: 'speech', state: 'missing', lines: [line('speech.stt_missing'), line('speech.tts_missing')], action: { id: 'recommended', text: 'setup.action.recommended' } },
  language: { key: 'speech', state: 'missing', lines: [line('speech.pipeline_language', { set_language: 'en', language: 'de' }), line('speech.stt_language', { set_language: 'en', language: 'de' }), line('speech.tts_language', { set_language: 'en', language: 'de' })], action: { id: 'recommended', text: 'setup.action.recommended' } },
  none: { key: 'speech', state: 'missing', lines: [line('speech.stt_missing'), line('speech.tts_missing'), line('speech.no_engine', { language: 'de' })], action: link('open', '/config/voice-assistants/assistants') },
  upgrade: { key: 'speech', state: 'optional', lines: [line('speech.in_use', { stt: 'faster-whisper', tts: 'Piper' }), line('speech.stt_upgrade')], action: { id: 'recommended', text: 'setup.action.recommended' } },
  done: { key: 'speech', state: 'done', lines: [line('speech.done', { stt: 'OpenAI', tts: 'Piper' })], action: null },
};
const voice = {
  other: { key: 'voice_agent', state: 'missing', lines: [line('voice_agent.other', { name: 'GPT', current: 'Home Assistant' })], action: { id: 'voice_agent', text: 'setup.action.voice_agent', values: { name: 'GPT' } } },
  done: { key: 'voice_agent', state: 'done', lines: [line('voice_agent.done', { name: 'GPT' })], action: null },
};
const devices = {
  found: { key: 'devices', state: 'done', lines: [line('devices.ready', { name: 'Tablet · Kitchen' }), line('devices.offline', { name: 'Hall' }), line('devices.discovered', { name: 'Voice PE' })], action: link('add', '#add-device') },
  none: { key: 'devices', state: 'missing', lines: [line('devices.none')], action: link('add', '#add-device') },
};
const change = { id: 'choose', text: 'setup.action.change', choices: [{ id: 'weather', text: 'setup.extras.weather_page', href: '#settings/e/modules/weather' }, { id: 'calendars', text: 'setup.extras.calendars_page', href: '#settings/e/modules/calendars' }] };
const extras = {
  some: { key: 'extras', state: 'done', lines: [line('extras.weather', { weather: 'Forecast Home' }), line('extras.calendars', { calendars: 2 })], action: change },
  none: { key: 'extras', state: 'optional', lines: [line('extras.none')], action: change },
};
const features = {
  off: { key: 'features', state: 'optional', lines: [line('features.none_on'), line('features.off', { names: 'Memory, Music, Web search, Display with answers' })], action: link('features', '#settings/e/modules') },
  on: { key: 'features', state: 'done', lines: [line('features.on', { names: 'Memory' }), line('features.off', { names: 'Music, Web search, Display with answers' })], action: link('features', '#settings/e/modules') },
};
const needs = { key: 'needs', state: 'missing', lines: [line('needs.line', { feature: 'Memory', text: 'A part that is switched on has no AI task. Add an AI provider or pick one here.' })], action: link('fix', '#settings/e/assistant') };
const PAIRABLE = [{ entry_id: 'e1', name: 'Kitchen tablet' }];
/* `choose`: click the primary button, pick the first agent */
const SCENARIOS = {
  fresh: { rows: [agent.none, speech.none, devices.none, extras.none, features.off], pairable: [] },
  agents: { rows: [agent.missing, speech.missing, devices.found, extras.some, features.off], pairable: PAIRABLE },
  choose: { rows: [agent.missing, speech.missing, devices.found, extras.some, features.off], pairable: PAIRABLE, choose: true, after: { 'setup/agent': [agent.done, voice.other, speech.missing, devices.found, extras.some, features.off] } },
  api: { rows: [agent.api, speech.done, devices.found, extras.some, features.off], pairable: PAIRABLE },
  german: { rows: [agent.done, voice.other, speech.language, devices.found, extras.some, features.on, needs], pairable: PAIRABLE },
  done: { rows: [agent.done, voice.done, speech.done, devices.found, extras.some, features.on], pairable: PAIRABLE },
  upgrade: { rows: [agent.done, voice.done, speech.upgrade, devices.found, extras.some, features.on], pairable: PAIRABLE },
  notice: { rows: null, pairable: [] },
};

const PAGE = `<!doctype html><meta charset=utf-8><body style="margin:0"><script type=module>
window.start = async (sc, language) => {
  await import('/openvoicedisplay_static/rig/openvoicedisplay-panel.js');
  const answers = { setup: sc.rows, pairable: sc.pairable, ...sc.after };
  const conn = {
    addEventListener() {}, removeEventListener() {},
    subscribeMessage: async cb => { setTimeout(() => cb({ type: 'unregistered', browser_id: 'ovd-rig' }), 0); return () => {}; },
    sendMessagePromise: async msg => {
      const key = msg.type.replace('openvoicedisplay/', '');
      if (key === 'setup' && !sc.rows) throw new Error('unauthorized');
      return answers[key];
    },
  };
  const panel = document.createElement('openvoicedisplay-panel');
  panel.style.display = 'block';
  document.body.replaceChildren(panel);
  panel.hass = { language, connection: conn, callService() {} };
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
    for (const [size, width, height] of [['desktop', 1280, 800], ['phone', 390, 844], ['desktop-full', 1280, 1150], ['phone-full', 390, 1750]]) {
      const ctx = await browser.newContext({ viewport: { width, height }, locale: language });
      const page = await ctx.newPage();
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
      await page.goto(URL_ + '/page.html');
      await page.waitForFunction(() => window.ready);
      await page.evaluate(([s, l]) => window.start(s, l), [sc, language]);
      const root = page.locator('openvoicedisplay-panel');
      try {
        await root.locator(sc.rows ? '.setup .row' : '.setup .notice').first().waitFor({ timeout: 5000 });
        if (sc.choose) {
          await root.locator('.btn.primary').click();
          await root.locator('.choices .act').first().click();
          await page.waitForFunction(() => document.querySelector('openvoicedisplay-panel').shadowRoot.querySelectorAll('.row.missing').length === 2);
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
