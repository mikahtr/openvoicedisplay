// SPDX-License-Identifier: AGPL-3.0-only
/* openvoicedisplay visual card (`builtin:visual`, element `<domain>-visual-card`): shows content matching the voice assistant's
   answer. The display agent decides and passes the view data
   (`<domain>.show`, window[DOMAIN].data(<own view name>)): {view: 'pattern' | 'radar', title, subtitle, photo, image, image_source,
   pattern: {type, …}}.
   Patterns are described in prompts/<language>/display_catalog.json; patterns.js draws them, map.js the map, radar.js the radar.

   Card options: `home` {name, lat, lon} (default: HA's location), `wiki_language` (default: the card language),
   `tiles` (base map, see map.js baseLayer), `radar` (`dwd` | `none`, default dwd inside the DWD coverage),
   `background`, `language`.

   External services: Wikipedia/Wikidata/Commons (photos with author + licence), OpenFreeMap vector tiles (vendored
   decoder in vendor/), geocoding through the integration (`<domain>/geocode`, Nominatim server side), DWD radar.
   The panel shows only when photos/map are loaded (max. 6 s, map 12 s). */

import { DOMAIN } from '../../lib.js';
import * as B from '../base.js';
import { renderPattern, header, chips, PHOTO_PATTERNS, photoFiles, pickPhoto, plainText } from './patterns.js';
import { buildMap, baseLayer, homeLocation, radarProvider, MAP_W, MAP_H, OFM_TILEJSON, tileUrl, COLORS } from './map.js';
import { runRadar } from './radar.js';
import { VectorTile } from './vendor/vector-tile.js';
import Pbf from './vendor/pbf.js';

const { tokens: C, esc, t } = B;


const CSS = B.STAGE_CSS + `
.bg { position: absolute; inset: 0; }
.stage { display: flex; align-items: center; justify-content: center; padding: 40px;
  font-family: "${B.FONT}", Roboto, sans-serif; font-weight: 300; color: ${C.fg}; text-shadow: ${C.tshadow}; }
.pnl { width: 1160px; max-height: 720px; padding: 40px 46px 42px; display: flex; flex-direction: column; gap: 28px; border-radius: 34px; background: ${C.glass}; border: 1px solid ${C.line}; box-shadow: ${C.shadow};
  opacity: 0; transition: opacity .25s; }
.pnl.da { opacity: 1; }
.pnl.eng { width: auto; min-width: 760px; max-width: 1160px; }
.pnl.eng .tb { width: auto; min-width: 100%; }
.pnl.eng .tb th, .pnl.eng .tb td { padding-left: 34px; padding-right: 34px; }
.pnl.eng .tb th:first-child, .pnl.eng .tb td:first-child { padding-left: 4px; padding-right: 60px; }
.kopf .t { font-size: 46px; font-weight: 400; line-height: 1.12; }
.kopf .u { font-size: 26px; color: ${C.fg2}; margin-top: 8px; line-height: 1.3; }
.num { font-variant-numeric: tabular-nums; }
.chips { display: flex; gap: 12px; flex-wrap: wrap; }
.chips span { font-size: 24px; font-weight: 400; padding: 10px 20px; border-radius: 999px; background: rgba(255,255,255,.1); border: 1px solid rgba(255,255,255,.18); }
/* calculation */
.calc { display: flex; align-items: center; gap: 56px; padding: 6px 10px; }
.calc .expr { font-size: 34px; color: ${C.fg2}; }
.calc .result { font-size: 130px; line-height: 1; letter-spacing: -.02em; margin: 8px 0 16px; }
.calc .result small { font-size: 48px; color: ${C.fg2}; margin-left: 12px; letter-spacing: 0; }
.calc .steps { display: flex; flex-direction: column; gap: 8px; font-size: 26px; color: ${C.fg2}; }
.calc .steps span::before { content: '→ '; opacity: .6; }
/* figure */
.kz { display: flex; flex-direction: column; gap: 30px; padding: 4px 6px; }
.kz .z { font-size: 150px; line-height: .9; letter-spacing: -.03em; }
.kz .z small { font-size: 46px; color: ${C.fg2}; letter-spacing: 0; margin-left: 16px; }
.kz .eo { display: flex; gap: 14px; flex-wrap: wrap; }
.kz .eo span { font-size: 26px; font-weight: 400; padding: 14px 22px; border-radius: 18px; background: rgba(255,255,255,.08); border: 1px solid rgba(255,255,255,.16); }
/* ranking */
.rl { display: grid; grid-template-columns: 36px minmax(0, 330px) 1fr auto; align-items: center; gap: 18px 20px; }
.rl .z { display: contents; }
.rl .n { font-size: 26px; color: ${C.fg2}; }
.rl .t { font-size: 32px; font-weight: 400; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.rl .bar { height: 16px; border-radius: 8px; background: rgba(255,255,255,.1); overflow: hidden; }
.rl .bar i { display: block; height: 100%; border-radius: 8px; background: rgba(255,255,255,.55); }
.rl .z:first-child .bar i { background: ${C.rain}; }
.rl .w { font-size: 30px; text-align: right; white-space: nowrap; }
/* share */
.an { display: flex; align-items: center; gap: 64px; padding: 0 10px; }
.an .lg { display: flex; flex-direction: column; gap: 16px; flex: 1; }
.an .lg div { display: grid; grid-template-columns: 24px 1fr auto; gap: 18px; align-items: center; font-size: 30px; }
.an .lg i { width: 24px; height: 24px; border-radius: 6px; }
.an .lg b { font-weight: 400; color: ${C.fg2}; }
/* comparison */
.vg { display: grid; column-gap: 32px; }
.vg .h { font-size: 30px; font-weight: 500; padding-bottom: 14px; }
.vg .m { font-size: 24px; color: ${C.fg2}; padding: 16px 0; border-top: 1px solid ${C.line}; }
.vg .v { font-size: 29px; padding: 16px 0; border-top: 1px solid ${C.line}; line-height: 1.25; }
/* steps */
.sr { display: grid; gap: 26px 44px; }
.sr .s { display: flex; gap: 20px; align-items: flex-start; font-size: 29px; line-height: 1.3; }
.sr .s b { flex: none; width: 46px; height: 46px; border-radius: 50%; display: grid; place-items: center; font-size: 23px; font-weight: 500; background: rgba(255,255,255,.12); border: 1px solid rgba(255,255,255,.22); margin-top: -5px; }
/* table */
.tb { width: 100%; border-collapse: collapse; }
.tb th { font-size: 20px; font-weight: 500; letter-spacing: .06em; text-transform: uppercase; color: ${C.fg2}; text-align: left; padding: 0 18px 16px; white-space: nowrap; }
.tb td { font-size: 36px; padding: 18px 18px; border-top: 1px solid ${C.line}; }
.tb .r { text-align: right; width: 1%; white-space: nowrap; }
.tb th:first-child, .tb td:first-child { padding-left: 4px; } .tb th:last-child, .tb td:last-child { padding-right: 4px; }
/* timeline */
.zl { display: flex; flex-direction: column; }
.zl .e { display: grid; grid-template-columns: 170px 40px 1fr; align-items: baseline; padding: 11px 0; }
.zl .w { font-size: 30px; font-weight: 500; text-align: right; padding-right: 8px; }
.zl .d { position: relative; align-self: stretch; }
.zl .d::before { content: ''; position: absolute; left: 19px; top: -11px; bottom: -11px; width: 2px; background: rgba(255,255,255,.18); }
.zl .e:first-child .d::before { top: 24px; } .zl .e:last-child .d::before { bottom: calc(100% - 24px); }
.zl .d i { position: absolute; left: 12px; top: 14px; width: 16px; height: 16px; border-radius: 50%; background: ${C.rain}; box-shadow: 0 0 0 5px ${B.alpha(C.rain, 0.25)}; }
.zl .t { font-size: 29px; line-height: 1.3; }
/* countdown */
.cd { display: flex; align-items: center; gap: 56px; padding: 4px 6px; }
.cd .z { font-size: 180px; line-height: .85; letter-spacing: -.03em; }
.cd .z small { display: block; font-size: 44px; color: ${C.fg2}; letter-spacing: 0; margin-top: 16px; }
.cd .a { font-size: 40px; font-weight: 400; }
.cd .dt { font-size: 28px; color: ${C.fg2}; margin-top: 10px; }
.cd .wk { display: flex; flex-wrap: wrap; gap: 7px; margin-top: 26px; max-width: 580px; }
.cd .wk i { width: 16px; height: 16px; border-radius: 4px; background: rgba(255,255,255,.14); }
.cd .wk i.v { background: ${C.rain}; }
/* term, quote, suggestion */
.bg2 .w { font-size: 70px; font-weight: 400; letter-spacing: -.01em; line-height: 1.05; }
.bg2 .e { font-size: 36px; line-height: 1.4; margin-top: 20px; max-width: 1000px; }
.bg2 .syn { display: flex; align-items: center; gap: 16px; margin-top: 30px; }
.bg2 .syn .chips { margin-top: 0; }
.bg2 .syn .k { font-size: 18px; font-weight: 500; letter-spacing: .06em; text-transform: uppercase; color: ${C.fg2}; }
.zt { position: relative; padding: 10px 40px 6px 96px; }
.zt::before { content: '„'; position: absolute; left: 0; top: -66px; font-size: 210px; color: ${C.rain}; opacity: .8; font-family: Georgia, serif; }
.zt .t { font-size: 46px; line-height: 1.3; }
.zt .v { font-size: 28px; color: ${C.fg2}; margin-top: 24px; }
.vs { display: flex; gap: 40px; align-items: center; }
.vs .x { flex: 1; min-width: 0; }
.vs .a { font-size: 60px; font-weight: 400; line-height: 1.1; letter-spacing: -.01em; }
.vs .b { font-size: 32px; color: ${C.fg2}; line-height: 1.35; margin-top: 18px; }
.vs .chips { margin-top: 28px; }
/* profile */
.sb { display: flex; gap: 38px; align-items: center; }
.foto { flex: none; position: relative; border-radius: 24px; overflow: hidden; border: 1px solid ${C.line}; box-shadow: ${C.shadow}; }
.foto img { display: block; object-fit: cover; }
.foto .cr a { color: inherit; text-decoration: underline; }
.source, .foto .cr { position: absolute; right: 12px; bottom: 10px; font-size: 14px; font-weight: 400; color: ${C.fg2}; padding: 5px 11px; border-radius: 999px; background: rgba(20,20,20,.7); border: 1px solid rgba(255,255,255,.18); max-width: calc(100% - 24px); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; text-shadow: none; }
.sb .rest { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 24px; }
.fk { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.fk .f { padding: 18px 22px; border-radius: 22px; background: rgba(255,255,255,.07); border: 1px solid rgba(255,255,255,.14); }
.fk .f.breit { grid-column: 1 / -1; }
.fk .k { font-size: 18px; font-weight: 500; letter-spacing: .06em; text-transform: uppercase; color: ${C.fg2}; }
.fk .v { font-size: 30px; margin-top: 6px; line-height: 1.2; }
/* other patterns next to the photo (.sb, about 650px wide): the unit of the big number wraps as a whole; denser timeline */
.sb .kz .z small { display: inline-block; }
.sb .zl .e { padding: 7px 0; }
.sb .zl .t { font-size: 27px; }
/* map: raster base (option tiles) keeps the satellite look; .vec = own light vector map (default) */
.karte { position: relative; width: ${MAP_W}px; height: ${MAP_H}px; border-radius: 22px; overflow: hidden; border: 1px solid ${C.line}; background: #0d1310; }
.karte > * { position: absolute; }
.karte img.k { filter: brightness(.82) saturate(.9); }
.lb { white-space: nowrap; color: #fff; text-shadow: 0 0 3px rgba(0,0,0,.95), 0 1px 6px rgba(0,0,0,.85); display: flex; align-items: center; gap: 7px; pointer-events: none; }
.lb i { width: 8px; height: 8px; border-radius: 50%; background: #fff; box-shadow: 0 0 0 2px rgba(0,0,0,.5); flex: none; }
.lb.land { font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: rgba(255,255,255,.92); }
.mk { white-space: nowrap; }
.pt { width: 18px; height: 18px; border-radius: 50%; background: #fff; box-shadow: 0 0 0 5px rgba(255,255,255,.25), 0 2px 8px rgba(0,0,0,.6); }
.mk span { font-size: 22px; font-weight: 500; color: #fff; padding: 6px 14px; border-radius: 999px; background: rgba(20,20,20,.72); border: 1px solid rgba(255,255,255,.22); }
.mk span small { font-weight: 400; color: ${C.fg2}; margin-left: 8px; font-size: 18px; }
.karte.vec { background: ${COLORS.land}; }
.vec .lb { color: #3c4043; font-weight: 500; text-shadow: 0 0 2px #fff, 0 0 3px #fff, 0 0 5px rgba(255,255,255,.9); }
.vec .lb i { background: #5f6368; box-shadow: 0 0 0 2px #fff; }
.vec .lb.land { color: #5f6368; }
.vec .pt { background: #1a73e8; box-shadow: 0 0 0 4px #fff, 0 0 0 9px rgba(26,115,232,.25), 0 2px 8px rgba(0,0,0,.35); }
.leg { left: 12px; bottom: 10px; display: flex; gap: 8px; align-items: center; font-size: 15px; color: ${C.fg2}; padding: 5px 12px; border-radius: 999px; background: rgba(20,20,20,.7); }
.leg i { display: inline-block; width: 140px; height: 9px; border-radius: 5px; background: linear-gradient(90deg, rgb(150,205,255), rgb(60,135,240), rgb(25,60,175), rgb(14,30,120) 70%, rgb(150,50,205) 72%, rgb(225,70,230)); }
.radar img { position: absolute; inset: 0; opacity: 0; }
.radar img.an { opacity: 1; }
.time-label { left: 12px; top: 12px; font-size: 22px; font-weight: 500; padding: 6px 14px; border-radius: 999px; background: rgba(20,20,20,.7); border: 1px solid rgba(255,255,255,.2); }
`;

/* ---------- small LRU caches (until reload) ---------- */
/* get(key, make): cached value or make(); a promise resolving to null (failure) is dropped so the next call retries */
const lru = (max) => {
  const m = new Map();
  return (key, make) => {
    if (m.has(key)) { const v = m.get(key); m.delete(key); m.set(key, v); return v; }
    const v = make(); m.set(key, v);
    if (m.size > max) m.delete(m.keys().next().value);
    Promise.resolve(v).then(r => { if ((r == null || r.complete === false) && m.get(key) === v) m.delete(key); });
    return v;
  };
};
const photoCache = lru(30), geoCache = lru(200), tileCache = lru(48), mapCache = lru(8);

/* ---------- photos: Wikipedia article → Wikidata main image (P18), else the article image; credit from Commons ---------- */
async function wikiPhoto(topic, search, wiki, lang) {
  if (!topic) return null;
  const ua = (window.openvoicedisplay && window.openvoicedisplay.config || {}).user_agent;   /* Wikimedia asks for an identifying Api-User-Agent */
  const api = (host, q) => fetch('https://' + host + '/w/api.php?format=json&origin=*&' + q, ua ? { headers: { 'Api-User-Agent': ua } } : undefined).then(r => r.json());
  const wp = wiki + '.wikipedia.org';
  const pageOf = async title => {
    const q = await api(wp, 'action=query&redirects=1&prop=pageprops|pageimages&ppprop=wikibase_item|disambiguation&piprop=name&titles=' + encodeURIComponent(title));
    const s = Object.values((q.query || {}).pages || {})[0] || {};
    return s.missing !== undefined || (s.pageprops || {}).disambiguation !== undefined ? null : s;
  };
  let page = await pageOf(topic);
  if (!page && search) {
    const q = await api(wp, 'action=query&list=search&srlimit=3&srsearch=' + encodeURIComponent(topic));
    for (const r of ((q.query || {}).search || [])) { page = await pageOf(r.title); if (page) break; }
  }
  if (!page) return null;
  let files = [];
  const qid = (page.pageprops || {}).wikibase_item;
  if (qid) {
    const c = await api('www.wikidata.org', 'action=wbgetclaims&property=P18&entity=' + qid);
    ((c.claims || {}).P18 || []).slice(0, 2).forEach(x => { const v = ((x.mainsnak || {}).datavalue || {}).value; if (v) files.push(v); });
  }
  if (page.pageimage && !files.includes(page.pageimage.replace(/_/g, ' '))) files.push(page.pageimage);
  files = photoFiles(files);
  if (!files.length) return null;
  /* Wikimedia serves fixed thumbnail widths only (960) */
  const ii = await api('commons.wikimedia.org', 'action=query&prop=imageinfo&iiprop=size|url|extmetadata&iiextmetadatafilter=Artist|LicenseShortName|LicenseUrl&iiextmetadatalanguage='
    + encodeURIComponent(lang) + '&iiurlwidth=960&titles=' + files.map(d => encodeURIComponent('File:' + d)).join('|'));
  const info = {};
  Object.values((ii.query || {}).pages || {}).forEach(p => {
    const i = (p.imageinfo || [])[0]; if (!i) return;
    const meta = i.extmetadata || {};
    info[p.title.replace(/^[^:]+:/, '').replace(/_/g, ' ')] = { src: i.thumburl || i.url, w: i.thumbwidth || i.width, h: i.thumbheight || i.height,
      artist: plainText((meta.Artist || {}).value), license: plainText((meta.LicenseShortName || {}).value),
      licenseUrl: (meta.LicenseUrl || {}).value, sourceUrl: i.descriptionurl };
  });
  const k = pickPhoto(files.map(d => info[d.replace(/_/g, ' ')]).filter(Boolean));
  if (!k) return null;
  const img = new Image(); img.src = k.src; await new Promise(r => { img.onload = r; img.onerror = r; });
  return img.naturalWidth ? Object.assign(k, { title: page.title }) : null;
}
const cachedPhoto = (topic, search, wiki, lang) => photoCache([topic, search, wiki, lang].join('|'), () => wikiPhoto(topic, search, wiki, lang).catch(() => null));

/* current photo from the image search (display agent): `a.image` is the id of the display's image entity; its
   entity_picture (authenticated proxy URL, token rotates every few minutes) is read from hass.states at render time. */
export const photoSrc = (a, hass) => {
  const st = hass && hass.states[a.image], pic = st && st.attributes.entity_picture;
  return pic ? pic + (pic.includes('?') ? '&' : '?') + 'v=' + encodeURIComponent(st.state) : '';   /* v: new photo, same token */
};
async function ownPhoto(a, hass) {
  const src = photoSrc(a, hass);
  if (!src) return null;
  const img = new Image(); img.src = src; await new Promise(r => { img.onload = r; img.onerror = r; });
  return img.naturalWidth ? { src, w: img.naturalWidth, h: img.naturalHeight, source: a.image_source } : null;
}

/* ---------- map services ---------- */
let ofmTemplate = null;
const vectorTile = (z, x, y) => {
  if (!ofmTemplate) ofmTemplate = fetch(OFM_TILEJSON).then(r => r.json()).then(j => j.tiles[0]).catch(e => { ofmTemplate = null; throw e; });
  return ofmTemplate.then(tpl => tileCache(tpl + '|' + z + '/' + x + '/' + y, () => fetch(tileUrl(tpl, z, x, y))
    .then(r => (r.ok ? r.arrayBuffer() : null)).then(buf => (buf ? new VectorTile(new Pbf(buf)) : null)).catch(() => null)));
};
/** Place of a name via the panel's window[DOMAIN].geocode (integration-side Nominatim): {lat, lon, bb} or null. */
export const geocoder = lang => name => geoCache(lang + '|' + name, () => {
  const ovd = window[DOMAIN];
  return ovd && ovd.geocode ? ovd.geocode(name, lang).catch(() => null) : Promise.resolve(null);
}).then(r => (r && isFinite(r.lat) && isFinite(r.lon) ? r : null));
let measureCtx = null;
const measure = (text, px, weight, extra) => {
  if (!measureCtx) measureCtx = document.createElement('canvas').getContext('2d');   /* off-screen, never displayed */
  measureCtx.font = weight + ' ' + px + 'px "' + B.FONT + '", Roboto, sans-serif';
  return measureCtx.measureText(text).width * (extra || 1);
};

const waitImages = (root, ms) => Promise.race([new Promise(r => setTimeout(r, ms)),
  Promise.all([...root.querySelectorAll('img')].map(i => (i.complete ? 0 : new Promise(r => { i.addEventListener('load', r, { once: true }); i.addEventListener('error', r, { once: true }); }))))]);

/** Wikipedia language (sub-domain): option `wiki_language` → card language; `en` when not a code. */
export function wikiLanguage(cfg, lang) {
  const code = String(cfg.wiki_language || lang).split('-')[0].toLowerCase();
  return /^[a-z]{2,3}$/.test(code) ? code : 'en';
}

class VisualCard extends B.StageCard {
  /** Show display data directly (rig/tests); normally it arrives via window[DOMAIN]. */
  set display(a) { this._a = a; this._render(); }
  get _view() { return this._cfg._view || 'visual'; }
  get _lang() { return B.language(this._cfg, this._hass); }
  connectedCallback() {
    super.connectedCallback();
    B.loadFont();
    if (!this.shadowRoot) {
      const r = this.attachShadow({ mode: 'open' });
      r.innerHTML = '<style>' + CSS + '</style><div class="bg"></div><div class="stage"><div class="pnl"></div></div>';
      this._st = r.querySelector('.stage'); this._p = r.querySelector('.pnl');
      this._gesturesOff = B.gestures(r, this);
    }
    this.shadowRoot.querySelector('.bg').style.background = B.background(this._cfg);
    B.connect(this, () => B.fitStage(this, this._st));
    B.fadeIn(this._st, true);
    const ovd = window[DOMAIN], raw = ovd && ovd.data ? ovd.data(this._view) : {};
    if (raw && Object.keys(raw).length) this._a = raw;   /* state when attached; later data comes via <domain>.show */
    if (ovd && ovd.on && !this._dataOff) this._dataOff = ovd.on('data', m => { if (m.view === this._view) this.display = m.data; });
    this._render();
  }
  /* this.ready: promise, resolved once everything is loaded and visible */
  _render() {
    let a = this._a; if (!a || !this._p) return;
    const lang = this._lang, hass = this._hass, cfg = this._cfg;
    if (a.view === 'radar') a = { title: t('visual.radarTitle', null, lang), subtitle: '', pattern: { type: 'map', radar: true, places: [] } };
    const m = a.pattern || {}, nr = (this._nr = (this._nr || 0) + 1), p = this._p;
    const wiki = wikiLanguage(cfg, lang);
    p.classList.remove('da');
    this.ready = (async () => {
      const photo = PHOTO_PATTERNS.includes(m.type)
        ? (a.image && await ownPhoto(a, hass).catch(() => null)) || await cachedPhoto(a.photo, m.type === 'profile', wiki, lang) : null;
      if (nr !== this._nr) return;
      p.classList.toggle('eng', m.type === 'table');
      p.innerHTML = renderPattern(a, { hass, photo, lang });
      if (m.type === 'map') await this._map(m, a, nr).catch(e => console.error(`${DOMAIN} visual: map`, e));
      await waitImages(p, m.type === 'map' ? 12000 : 6000);
      if (nr === this._nr) p.classList.add('da');
      await new Promise(r => setTimeout(r, 300));
    })();
  }
  async _map(m, a, nr) {
    const lang = this._lang, home = homeLocation(this._cfg, this._hass), base = baseLayer(this._cfg), p = this._p;
    const fallback = body => { if (nr === this._nr) p.innerHTML = header(a) + body; };
    if (m.radar && (radarProvider(this._cfg, home) === 'none' || !home)) return fallback(chips([t('visual.radarUnavailable', null, lang)]));
    const key = JSON.stringify([m.radar ? home : m.places, m.extent, m.route, !!m.radar, base.url || '', lang]);
    const res = await mapCache(key, () => buildMap(m, { home, base, lang, geocode: geocoder(lang), vectorTile, measure })
      .then(r => r, () => null));
    if (nr !== this._nr) return;
    /* no place found (geocoder off or unknown names): the map pattern falls back to text */
    if (!res) return fallback(chips((m.places || []).filter(o => o && o.name).map(o => o.name + (o.note ? ' · ' + o.note : ''))));
    const box = p.querySelector('.karte'); if (!box) return;
    box.classList.toggle('vec', res.light);
    box.innerHTML = res.html;
    if (m.radar) await runRadar(box, res.radarBbox, MAP_W, MAP_H, lang);
  }
}

B.registerCard(import.meta.url, 'visual', VisualCard, { name: 'Visual', description: 'Content matching the voice assistant answer (patterns, map, rain radar)' });
