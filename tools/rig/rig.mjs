/* Screenshot rig for the openvoicedisplay stage cards.
   node rig.mjs defaults [--new DIR]   cards with default options, language en: screenshots to out/defaults/ (review by eye)
   node rig.mjs matrix   [--new DIR]   screen matrix (scenarios.mjs MATRIX): cards at several screen sizes, de/en, with layout checks; exit 1 on failure
   node rig.mjs checks   [--new DIR]   interaction checks (checks.mjs); exit 1 on failure
   Common: --filter a,b (scenario name contains any; =name matches exactly)  --out DIR
   Env equivalents: RIG_NEW RIG_OUT RIG_FILTER RIG_PHOTOS RIG_JOBS PORT.
   --new = folder with cards/ (default: custom_components/openvoicedisplay/frontend of this repo). */
import http from 'http';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import { chromium } from 'playwright';
import { DEFAULTS, ACCEPT, MATRIX, KNOWN, FIXED_TIME } from './scenarios.mjs';
import { makeSnapshot } from './fixtures.mjs';
import { runChecks } from './checks.mjs';

process.env.TZ = 'Europe/Berlin';   /* the fixture builds dates in local time */
const HERE = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2), mode = args[0];
const opt = (name, env, def) => { const i = args.indexOf('--' + name); return i >= 0 ? args[i + 1] : process.env[env] || def; };
if (!['defaults', 'matrix', 'checks'].includes(mode)) { console.error('usage: node rig.mjs defaults|matrix|checks [options], see header'); process.exit(2); }

const NEW = path.resolve(opt('new', 'RIG_NEW', path.join(HERE, '../../custom_components/openvoicedisplay/frontend')));
const OUT = path.resolve(opt('out', 'RIG_OUT', path.join(HERE, 'out')), mode);
const FILTER = (opt('filter', 'RIG_FILTER', '') || '').split(',').filter(Boolean);
const PORT = Number(process.env.PORT) || 28417, URL_ = 'http://localhost:' + PORT;
const TIME = new Date(FIXED_TIME);
if (!fs.existsSync(path.join(NEW, 'cards'))) { console.error(path.join(NEW, 'cards') + ' does not exist'); process.exit(2); }

/* ---------- static server: rig files, cards (/openvoicedisplay_static/rig/), fixtures ---------- */
let background, photo;   /* jpeg buffers, set below */
const TYPES = { '.js': 'text/javascript', '.mjs': 'text/javascript', '.html': 'text/html', '.json': 'application/json', '.jpg': 'image/jpeg', '.woff2': 'font/woff2', '.txt': 'text/plain', '.png': 'image/png' };
/* hass.services of the mock: fields per service from the integration's services.yaml (only `device_id` matters) */
const servicesJson = () => {
  const out = { openvoicedisplay: {} }; let cur = null;
  for (const line of fs.readFileSync(path.join(NEW, '../services.yaml'), 'utf8').split('\n')) {
    let m = line.match(/^([a-z_]+):/); if (m) { cur = out.openvoicedisplay[m[1]] = { fields: {} }; continue; }
    m = line.match(/^    ([a-z_]+):/); if (m && cur) cur.fields[m[1]] = {};
  }
  return JSON.stringify(out);
};
const RIG_FILES = new Set(['/page.html', '/fixtures.mjs']);
function resolveFile(url) {
  const p = decodeURIComponent(url);
  const under = (root, rel) => { const f = path.resolve(root, '.' + path.sep + rel); return f.startsWith(root + path.sep) ? f : null; };
  if (RIG_FILES.has(p)) return path.join(HERE, p);
  if (p.startsWith('/openvoicedisplay_static/rig/')) return under(NEW, p.slice('/openvoicedisplay_static/rig/'.length));
  return null;
}
const server = http.createServer((req, res) => {
  const p = decodeURIComponent(new URL(req.url, URL_).pathname);
  let f = resolveFile(p);
  if (!f || !fs.existsSync(f) || fs.statSync(f).isDirectory()) {
    if (p === '/services.json') { res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end(servicesJson()); }
    if (p === '/snapshot.json') { res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end(JSON.stringify(makeSnapshot(TIME))); }   /* anonymised fixture */
    if (p === '/photo.jpg') { res.writeHead(200, { 'Content-Type': 'image/jpeg' }); return res.end(photo); }
    /* photos for display data: /photos/<file> from tools/rig/photos, or from RIG_PHOTOS=/dir */
    const own = p.startsWith('/photos/') && path.join(process.env.RIG_PHOTOS || path.join(HERE, 'photos'), path.basename(p));
    if (own && fs.existsSync(own)) { res.writeHead(200, { 'Content-Type': 'image/jpeg' }); return fs.createReadStream(own).pipe(res); }
    const font = path.join(NEW, 'cards/assets/rubik-latin.woff2');
    if (p.endsWith('/rubik-latin.woff2') && fs.existsSync(font)) f = font;
    else { res.writeHead(404); return res.end(); }
  }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(f)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
  fs.createReadStream(f).pipe(res);
}).listen(PORT);

const browser = await chromium.launch();
const newContext = (extra = {}) => browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1, locale: 'de-DE', timezoneId: 'Europe/Berlin', ...extra });

{ /* neutral picture for every external image request, rendered once (no binary in the repo) */
  const ctx = await newContext(), page = await ctx.newPage();
  await page.setContent('<body style="margin:0;width:1280px;height:800px;background:radial-gradient(ellipse at 30% 40%,#2f6b3f,#12301f 60%,#07120c)"></body>');
  background = await page.screenshot({ type: 'jpeg', quality: 90 });
  await ctx.close();
}
{ /* test photo for the visual patterns (scenarios.mjs TEST_PHOTO): 4:3, clearly different from the background */
  const ctx = await newContext({ viewport: { width: 800, height: 600 } }), page = await ctx.newPage();
  await page.setContent('<body style="margin:0;width:800px;height:600px;background:linear-gradient(#f6a65b,#8a5fa8 55%,#2b2f5e)">'
    + '<div style="position:absolute;left:470px;top:150px;width:150px;height:150px;border-radius:50%;background:#ffe9a8"></div>'
    + '<div style="position:absolute;left:-100px;right:-100px;top:400px;height:400px;border-radius:50%;background:#1e3b2c"></div></body>');
  photo = await page.screenshot({ type: 'jpeg', quality: 90 });
  await ctx.close();
}
fs.mkdirSync(OUT, { recursive: true });

/* ---------- matrix checks (run inside the page): page overflow, visible text outside the viewport ---------- */
function layoutProblems() {
  const vw = innerWidth, vh = innerHeight, out = [], de = document.documentElement;
  if (de.scrollWidth > vw) out.push(`horizontal page overflow (${de.scrollWidth} > ${vw})`);
  if (de.scrollHeight > vh) out.push(`vertical page overflow (${de.scrollHeight} > ${vh})`);
  const clips = el => {   /* rects of scroll containers among the ancestors (their overflow is scrolled, not broken), across shadow roots */
    const rs = [];
    for (let e = el; e; e = e.parentElement || (e.getRootNode() && e.getRootNode().host)) {
      if (e.nodeType === 1 && /auto|scroll/.test(getComputedStyle(e).overflow + getComputedStyle(e).overflowY) && e !== el) rs.push(e.getBoundingClientRect());
      if (e === document.documentElement) break;
    }
    return rs;
  };
  const hidden = el => { for (let e = el; e; e = e.parentElement || (e.getRootNode() && e.getRootNode().host)) { if (e.nodeType !== 1) break; const c = getComputedStyle(e); if (c.display === 'none' || c.visibility === 'hidden' || c.opacity === '0') return true; } return false; };
  const bad = new Set();
  const walk = root => {
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_ALL);
    for (let n = tw.currentNode; n; n = tw.nextNode()) {
      if (n.nodeType === 1 && n.shadowRoot) walk(n.shadowRoot);
      if (n.nodeType !== 3 || !n.textContent.trim() || /^(STYLE|SCRIPT)$/.test(n.parentElement.tagName) || hidden(n.parentElement)) continue;
      const rg = document.createRange(); rg.selectNodeContents(n);
      let r = rg.getBoundingClientRect(); if (!r.width || !r.height) continue;
      let L = r.left, T = r.top, R = r.right, B = r.bottom;
      for (const c of clips(n.parentElement)) { L = Math.max(L, c.left); T = Math.max(T, c.top); R = Math.min(R, c.right); B = Math.min(B, c.bottom); }
      if (L >= R || T >= B) continue;   /* scrolled out of its scroll container: intended */
      if (L < -1 || T < -1 || R > vw + 1 || B > vh + 1) bad.add(n.textContent.trim().slice(0, 40) + ` [${Math.round(L)},${Math.round(T)} - ${Math.round(R)},${Math.round(B)}]`);
    }
  };
  walk(window.card.shadowRoot || window.card);
  bad.forEach(b => out.push('text outside viewport: ' + b));
  return out;
}

/* ---------- one scenario ---------- */
async function run(sz) {
  const ctx = await newContext({ ...(sz.viewport ? { viewport: sz.viewport } : {}), ...(sz.scale ? { deviceScaleFactor: sz.scale } : {}), locale: sz.kiosk || sz.language === 'en' ? 'en-US' : 'de-DE' });
  await ctx.clock.setFixedTime(TIME);
  await ctx.route('**/*', r => {
    const u = r.request().url();
    if (u.startsWith(URL_)) return r.continue();
    if (/dwd\.de/.test(u)) return r.abort();                    /* radar: no frames, display stays fixed */
    if (r.request().resourceType() === 'image') return r.fulfill({ status: 200, contentType: 'image/jpeg', body: background, headers: { 'Access-Control-Allow-Origin': '*' } });
    return r.abort();                                           /* Wikipedia, Nominatim, vector tiles, CDN */
  });
  const page = await ctx.newPage(), consoleLines = [];
  page.on('response', r => { if (r.status() >= 400 && r.url().startsWith(URL_)) consoleLines.push('HTTP ' + r.status() + ' ' + new URL(r.url()).pathname); });
  page.on('console', m => { if ((m.type() === 'error' || m.type() === 'warning') && !/^Failed to load resource/.test(m.text())) consoleLines.push(m.type() + ': ' + m.text().split('\n')[0].replace(/Failed to fetch dynamically imported module: \S+/, 'Failed to fetch')); });
  page.on('pageerror', e => consoleLines.push('pageerror: ' + e.message));
  await page.goto(URL_ + '/page.html');
  await page.waitForFunction(() => window.ready);
  await page.evaluate(sz => window.show(sz), sz);
  const chipCenter = text => page.evaluate(text => {
    const c = [...window.card.shadowRoot.querySelectorAll('.chip')].find(e => e.textContent.includes(text)), r = c.getBoundingClientRect();
    return [r.x + r.width / 2, r.y + r.height / 2];
  }, text);
  if (sz.tapEmpty) { await page.mouse.click(sz.viewport.width * 0.04, sz.viewport.height * 0.5); await page.waitForTimeout(1200); }
  if (sz.clickText) { const [x, y] = await chipCenter(sz.clickText); await page.mouse.click(x, y); await page.waitForTimeout(1000); }
  const layout = sz.viewport ? await page.evaluate(layoutProblems) : [];
  const png = await page.screenshot({ animations: 'disabled', caret: 'hide' });
  const calls = await page.evaluate(() => window.calls);
  await ctx.close();
  return { png, layout, errors: consoleLines.filter(l => /^(error|pageerror|HTTP)/.test(l)), calls, console: consoleLines.sort() };
}

const list = (mode === 'matrix' ? MATRIX : mode === 'defaults' ? [...DEFAULTS, ...ACCEPT] : []).filter(s => !FILTER.length || FILTER.some(f => (f.startsWith('=') ? s.n === f.slice(1) : s.n.includes(f))));
const save = (name, png) => fs.writeFileSync(path.join(OUT, name + '.png'), png);
let failures = 0;

const doOne = async sz => {
  try {
    const r = await run(sz);
    save(sz.n, r.png);
    if (mode === 'matrix') {
      const problems = [...r.layout, ...r.errors.map(e => 'console: ' + e.slice(0, 140))], key = sz.base + '@' + sz.vp + '/' + sz.language, known = KNOWN[sz.base + '@' + sz.vp] || KNOWN[key];
      if (problems.length && !known) failures++;
      console.log((problems.length ? (known ? 'KNOWN    ' : 'FAIL     ') : 'OK       ') + sz.n.padEnd(40) + problems.map(p => '\n         ' + p).join('') + (known && problems.length ? '\n         (known: ' + known + ')' : ''));
    } else {
      console.log('SHOT ' + sz.n.padEnd(30) + (r.calls.length ? ' calls: ' + JSON.stringify(r.calls) : '')
        + (r.console.length ? ' console: ' + [...new Set(r.console)].map(k => k.slice(0, 120)).join(' | ') : ''));
    }
  } catch (e) { failures++; console.log('ERROR    ' + sz.n.padEnd(30) + ' ' + String(e.message).split('\n')[0]); }
};
if (mode === 'checks') {
  const f = await runChecks(browser, { url: URL_, time: TIME, newContext });
  console.log((f.length ? 'FAIL     ' : 'OK       ') + 'interaction checks' + f.map(x => '\n         ' + x).join(''));
  failures += f.length ? 1 : 0;
} else {
  if (mode === 'matrix') { const q = [...list]; await Promise.all(Array.from({ length: Number(process.env.RIG_JOBS) || 4 }, async () => { for (let sz; (sz = q.shift());) await doOne(sz); })); }
  else for (const sz of list) await doOne(sz);
  console.log('\n' + list.length + ' scenarios, ' + failures + ' failing; images in ' + OUT);
}
await browser.close();
server.close();
process.exit(failures ? 1 : 0);
