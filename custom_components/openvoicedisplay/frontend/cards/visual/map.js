// SPDX-License-Identifier: AGPL-3.0-only
/* Visual card: the map pattern and the radar map's base.

   Rendering: no WebGL and no displayed canvas (slow Android WebViews show neither).
   - Default base map: OpenFreeMap vector tiles (OpenMapTiles schema) drawn by us as ONE inline SVG in light,
     Google-like colours (land, water, parks/wood, roads by class, buildings, rivers). Never dark: the map box
     background is the land colour, so missing tiles look like empty land, not like a dark map.
   - Option `tiles` = raster base ({url, attribution}, or {provider: 'esri', key}) drawn as <img> tiles with a
     satellite look (dark box, slightly dimmed tiles, white labels). Esri imagery only with the user's own key.
   - Borders and place names always come from the same vector tiles, labels as HTML in the card font with
     collision checks; our markers first.

   Performance limits (slow CPUs): vector tiles of one zoom level coarser than the map (OpenMapTiles tiles are made
   for 512 px), road classes and layers limited per zoom (DETAIL), coordinates rounded to whole pixels with
   sub-pixel points dropped, all features of one style merged into one <path> (≈ 20 SVG elements in total),
   features outside the view skipped. The card caches decoded tiles and finished map HTML (see visual.js).

   Everything here is pure (no DOM, no fetch): network access is injected via `ctx` (buildMap). */

import { esc, t, tokens } from '../base.js';


export const TILE = 256;
export const MAP_W = 1066, MAP_H = 538;
const E = 20037508.342789244;

/** OpenFreeMap TileJSON (its `tiles[0]` carries the current planet version). */
export const OFM_TILEJSON = 'https://tiles.openfreemap.org/planet';

/** Esri World Imagery for API keys (ArcGIS Location Platform); `{z}/{y}/{x}` + token. */
export const ESRI_URL = 'https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}?token={key}';
export const ESRI_ATTRIBUTION = 'Powered by Esri · Esri, Vantor, Earthstar Geographics';

/**
 * Web-Mercator pixel position at zoom z (256 px tiles).
 * @returns {[number, number]}
 */
export function mercator(lat, lon, z) {
  const n = TILE * Math.pow(2, z), s = Math.sin(lat * Math.PI / 180);
  return [(lon + 180) / 360 * n, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n];
}

/** Zoom per `extent` for a single place. */
export const EXTENT_ZOOM = { city: 11, region: 8, country: 5, world: 2 };

/**
 * Zoom and centre: radar → home at z 8; one place → EXTENT_ZOOM; several → the largest zoom (≤ 12) that fits them
 * with room for labels, centre shifted 110 px right (labels go right of the marker).
 * @param {{lat: number, lon: number}[]} places geocoded places (≥ 1 unless radar)
 * @param {{extent?: string, radar?: boolean}} m
 * @param {{lat: number, lon: number}} home
 * @returns {{z: number, cx: number, cy: number}}
 */
export function fitView(places, m, home, W = MAP_W, H = MAP_H) {
  let z, cx, cy;
  if (m.radar) { z = 8; [cx, cy] = mercator(home.lat, home.lon, z); }
  else if (places.length === 1) { z = EXTENT_ZOOM[m.extent] || 8; [cx, cy] = mercator(places[0].lat, places[0].lon, z); }
  else {
    for (z = 12; z > 2; z--) {
      const p = places.map(o => mercator(o.lat, o.lon, z)), xs = p.map(q => q[0]), ys = p.map(q => q[1]);
      if (Math.max(...xs) - Math.min(...xs) < W - 420 && Math.max(...ys) - Math.min(...ys) < H - 160) break;
    }
    const p = places.map(o => mercator(o.lat, o.lon, z)), xs = p.map(q => q[0]), ys = p.map(q => q[1]);
    cx = (Math.min(...xs) + Math.max(...xs)) / 2 + 110; cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  }
  return { z, cx, cy };
}

/**
 * Tiles covering the view [x0, x0 + W] × [y0, y0 + H] (pixels at zoom z) for tiles of zoom `tz` (≤ z).
 * x wraps around the antimeridian (wx), y is clamped to the world.
 * @returns {{tx: number, ty: number, wx: number}[]}
 */
export function tileGrid(x0, y0, W, H, z, tz = z) {
  const f = Math.pow(2, z - tz), n = Math.pow(2, tz), out = [];
  for (let tx = Math.floor(x0 / TILE / f); tx <= Math.floor((x0 + W) / TILE / f); tx++) {
    for (let ty = Math.max(0, Math.floor(y0 / TILE / f)); ty <= Math.min(n - 1, Math.floor((y0 + H) / TILE / f)); ty++) {
      out.push({ tx, ty, wx: ((tx % n) + n) % n });
    }
  }
  return out;
}

/** Vector tile zoom for map zoom z: one coarser (fewer, more important names; 512 px tile detail). */
export const vectorZoom = z => Math.max(0, Math.min(14, z - 1));

/** Fill `{z} {x} {y} {key}` of a tile URL template. */
export const tileUrl = (tpl, z, x, y, key = '') => tpl.replace('{z}', z).replace('{x}', x).replace('{y}', y).replace('{key}', encodeURIComponent(key));

/** Web-Mercator metres (EPSG:3857) bbox of the view, for WMS requests: "minx,miny,maxx,maxy". */
export function bbox3857(x0, y0, W, H, z) {
  const N = TILE * Math.pow(2, z), mx = p => p / N * 2 * E - E, my = p => E - p / N * 2 * E;
  return [mx(x0), my(y0 + H), mx(x0 + W), my(y0)].map(v => v.toFixed(0)).join(',');
}

/* ---------- options ---------- */

/**
 * Home location: card option `home` {name, lat, lon} → HA's location (`hass.config`). No personal default.
 * @returns {{name: string, lat: number, lon: number}|null}
 */
export function homeLocation(cfg, hass) {
  const h = cfg && cfg.home, c = (hass && hass.config) || {};
  if (h && isFinite(h.lat) && isFinite(h.lon)) return { name: h.name || c.location_name || '', lat: Number(h.lat), lon: Number(h.lon) };
  if (isFinite(c.latitude) && isFinite(c.longitude) && c.latitude !== null) return { name: c.location_name || '', lat: Number(c.latitude), lon: Number(c.longitude) };
  return null;
}

/** Rough coverage of the DWD radar composite (Germany plus border areas). */
export const DWD_COVERAGE = { south: 47.0, north: 55.2, west: 5.6, east: 15.3 };
export const inDwdCoverage = (lat, lon) => lat >= DWD_COVERAGE.south && lat <= DWD_COVERAGE.north && lon >= DWD_COVERAGE.west && lon <= DWD_COVERAGE.east;

/**
 * Radar provider: option `radar` (`dwd` | `none`); default `dwd` when home is inside the DWD coverage, else `none`.
 * @returns {'dwd'|'none'}
 */
export function radarProvider(cfg, home) {
  if (cfg && (cfg.radar === 'dwd' || cfg.radar === 'none')) return cfg.radar;
  return home && inDwdCoverage(home.lat, home.lon) ? 'dwd' : 'none';
}

/**
 * Base layer from option `tiles`: none → own vector map; {url, attribution} → raster; {provider: 'esri', key} → Esri
 * World Imagery with the user's key (no key → vector).
 * @returns {{kind: 'vector'} | {kind: 'raster', url: string, attribution: string}}
 */
export function baseLayer(cfg) {
  const o = cfg && cfg.tiles;
  if (o && o.provider === 'esri' && o.key) return { kind: 'raster', url: tileUrl(ESRI_URL, '{z}', '{x}', '{y}', o.key), attribution: o.attribution || ESRI_ATTRIBUTION };
  if (o && typeof o.url === 'string' && o.url) return { kind: 'raster', url: o.url, attribution: o.attribution || '' };
  return { kind: 'vector' };
}

/**
 * Attribution line (bottom right of the map).
 * @param {{kind: string, attribution?: string}} base
 * @param {boolean} radar
 */
export function attribution(base, radar, lang) {
  return [radar && t('visual.radarSource', null, lang), base.kind === 'raster' && base.attribution && t('visual.imagery', { a: base.attribution }, lang),
    t('visual.mapData', null, lang)].filter(Boolean).join(' · ');
}

/* ---------- vector rendering ---------- */

/** Colours of the light base map (Google-like). */
export const COLORS = {
  land: '#f3f1ec', water: '#aadaff', park: '#c8e6c0', wood: '#d3eacb', grass: '#e2f0d9', sand: '#f4ecd2', ice: '#ffffff',
  building: '#e4e1dc', motorway: '#fcd679', motorwayCase: '#e3a53b', trunk: '#fde293', trunkCase: '#e8b450',
  road: '#ffffff', roadCase: '#d5d1ca', border: '#8a8598', state: '#b0abbd',
};

/** Minimum map zoom per layer/road class (detail limit). */
export const DETAIL = { landcover: 8, park: 10, waterway: 9, building: 14,
  motorway: 6, trunk: 7, primary: 9, secondary: 10, tertiary: 11, minor: 13 };

const LANDCOVER = { wood: 'wood', forest: 'wood', grass: 'grass', farmland: null, wetland: 'grass', sand: 'sand', ice: 'ice', rock: null };
const ROADS = ['motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'minor'];

/* drawing order and SVG attributes per style bucket */
const BUCKETS = [
  ['water', () => `fill="${COLORS.water}"`],
  ['ice', () => `fill="${COLORS.ice}"`], ['sand', () => `fill="${COLORS.sand}"`], ['grass', () => `fill="${COLORS.grass}"`],
  ['wood', () => `fill="${COLORS.wood}"`], ['park', () => `fill="${COLORS.park}"`],
  ['building', () => `fill="${COLORS.building}"`],
  ['waterway', z => `fill="none" stroke="${COLORS.water}" stroke-width="${z >= 12 ? 3 : 1.5}"`],
];

/** Road line width in px per class and map zoom. */
export function roadWidth(cls, z) {
  const base = { motorway: 3, trunk: 2.6, primary: 2.2, secondary: 1.8, tertiary: 1.5, minor: 1.2 }[cls] || 1;
  return +(base * (z >= 12 ? 2 : z >= 10 ? 1.5 : z >= 8 ? 0.9 : 0.7)).toFixed(2);
}
const lineAttr = 'fill="none" stroke-linecap="round" stroke-linejoin="round"';
const roadFill = (c, z) => `${lineAttr} stroke="${c === 'motorway' ? COLORS.motorway : c === 'trunk' ? COLORS.trunk : COLORS.road}" stroke-width="${roadWidth(c, z)}"`;
const roadCase = (c, z) => (c === 'minor' && z < 14 ? null
  : `${lineAttr} stroke="${c === 'motorway' ? COLORS.motorwayCase : c === 'trunk' ? COLORS.trunkCase : COLORS.roadCase}" stroke-width="${+(roadWidth(c, z) + 1.6).toFixed(2)}"`);

/** OpenMapTiles transportation class → our road class (null = not drawn: service, track, path, rail …). */
export const roadClass = cls => (ROADS.includes(cls) ? cls : null);

/**
 * Path data of rings in view pixels: rounded to whole pixels, points closer than 2 px (lines) / 3 px (polygons) to the
 * previous one dropped (the last point of a ring is kept), rings entirely outside the view (with a margin) and
 * polygon rings smaller than 3 × 3 px skipped.
 * @param {{x: number, y: number}[][]} rings tile coordinates
 * @param {(gx: number, gy: number) => [number, number]} px tile → view pixel
 * @param {boolean} closed polygon rings (close with Z, need ≥ 3 points)
 */
export function ringsPath(rings, px, closed, W, H, margin = 8) {
  const step = closed ? 3 : 2;
  let d = '';
  for (const ring of rings) {
    let s = '', n = 0, lx = NaN, ly = NaN, minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (let i = 0; i < ring.length; i++) {
      const [fx, fy] = px(ring[i].x, ring[i].y), x = Math.round(fx), y = Math.round(fy);
      if (x < minX) minX = x; if (x > maxX) maxX = x; if (y < minY) minY = y; if (y > maxY) maxY = y;
      if (n && Math.abs(x - lx) + Math.abs(y - ly) < step && i !== ring.length - 1) continue;
      if (n && x === lx && y === ly) continue;
      s += (n ? ' ' : 'M') + x + ' ' + y; n++; lx = x; ly = y;
    }
    if (maxX < -margin || maxY < -margin || minX > W + margin || minY > H + margin) continue;
    if (closed ? n < 3 || (maxX - minX < 3 && maxY - minY < 3) : n < 2) continue;
    d += s + (closed ? 'Z' : '');
  }
  return d;
}

/**
 * Read decoded vector tiles (OpenMapTiles schema) into style buckets, border lines and place names.
 * @param {{tile: {layers: Object}, tx: number, ty: number}[]} tiles tiles of zoom vectorZoom(z), tx unwrapped
 * @param {{x0: number, y0: number, W: number, H: number, z: number, tz: number}} view
 * @param {{base: boolean, lang?: string}} opt base = also collect base-map layers (vector mode)
 * @returns {{buckets: Object<string, string>, borders: {lvl: number, d: string}[], places: Object[]}}
 */
export function readTiles(tiles, view, opt) {
  const { x0, y0, W, H, z, tz } = view, f = Math.pow(2, z - tz), buckets = {}, borders = [], places = [];
  const add = (k, d) => { if (d) buckets[k] = (buckets[k] || '') + d; };
  const each = (layer, fn) => { for (let i = 0; layer && i < layer.length; i++) fn(layer.feature(i)); };
  for (const { tile, tx, ty } of tiles) {
    const L = tile.layers || {};
    const pxOf = ext => (gx, gy) => [(tx + gx / ext) * TILE * f - x0, (ty + gy / ext) * TILE * f - y0];
    if (opt.base) {
      const geo = (layer, feat) => ringsPath(feat.loadGeometry(), pxOf(layer.extent), feat.type === 3, W, H);
      each(L.water, ft => { if (ft.type === 3) add('water', geo(L.water, ft)); });
      if (z >= DETAIL.landcover) each(L.landcover, ft => { const k = LANDCOVER[ft.properties.class]; if (k && ft.type === 3) add(k, geo(L.landcover, ft)); });
      if (z >= DETAIL.park) {
        each(L.park, ft => { if (ft.type === 3) add('park', geo(L.park, ft)); });
        each(L.landuse, ft => { const c = ft.properties.class; if (ft.type === 3 && (c === 'cemetery' || c === 'pitch' || c === 'park')) add('park', geo(L.landuse, ft)); });
      }
      if (z >= DETAIL.waterway) each(L.waterway, ft => { if (ft.type === 2 && ft.properties.class !== 'ditch' && ft.properties.class !== 'drain') add('waterway', geo(L.waterway, ft)); });
      if (z >= DETAIL.building) each(L.building, ft => { if (ft.type === 3) add('building', geo(L.building, ft)); });
      each(L.transportation, ft => {
        const c = roadClass(ft.properties.class);
        if (!c || ft.type !== 2 || z < DETAIL[c] || ft.properties.brunnel === 'tunnel') return;
        add('road:' + c, geo(L.transportation, ft));
      });
    }
    each(L.boundary, ft => {
      const p = ft.properties;
      if (p.maritime || (p.admin_level !== 2 && !(p.admin_level === 4 && z >= 7))) return;
      const d = ringsPath(ft.loadGeometry(), pxOf(L.boundary.extent), false, W, H);
      if (d) borders.push({ lvl: p.admin_level, d });
    });
    each(L.place, ft => {
      const p = ft.properties, g = ft.loadGeometry()[0][0], [x, y] = pxOf(L.place.extent)(g.x, g.y);
      if (x > -50 && y > -20 && x < W + 50 && y < H + 20) {
        places.push({ x, y, name: (opt.lang && p['name:' + opt.lang]) || p.name, cls: p.class, rank: p.rank || 99, cap: p.capital });
      }
    });
  }
  return { buckets, borders, places };
}

/**
 * Inline SVG of the base map + borders (+ route): one <path> per style bucket; each road class is defined once and
 * drawn twice with <use> (casing below, fill on top).
 * @param {{buckets: Object, borders: Object[]}} data from readTiles
 * @param {number} z map zoom
 * @param {{light: boolean, route?: string}} o light = vector base colours; route = polyline points
 */
export function mapSvg(data, z, W, H, o) {
  let s = '<svg style="left:0;top:0" width="' + W + '" height="' + H + '">';
  if (o.light) {
    for (const [k, attr] of BUCKETS) {
      const d = data.buckets[k], a = d && attr(z);
      if (a) s += '<path d="' + d + '" ' + a + '/>';
    }
    const roads = ROADS.slice().reverse().filter(c => data.buckets['road:' + c]);
    if (roads.length) {
      s += '<defs>' + roads.map(c => '<path id="ovd-road-' + c + '" d="' + data.buckets['road:' + c] + '"/>').join('') + '</defs>';
      for (const c of roads) { const a = roadCase(c, z); if (a) s += '<use xlink:href="#ovd-road-' + c + '" ' + a + '/>'; }
      for (const c of roads) s += '<use xlink:href="#ovd-road-' + c + '" ' + roadFill(c, z) + '/>';
    }
  }
  const lvl2 = data.borders.filter(b => b.lvl === 2).map(b => b.d).join(''), lvl4 = data.borders.filter(b => b.lvl !== 2).map(b => b.d).join('');
  if (o.light) {
    if (lvl4) s += '<path d="' + lvl4 + '" fill="none" stroke="' + COLORS.state + '" stroke-width="1.2" stroke-dasharray="5 4"/>';
    if (lvl2) s += '<path d="' + lvl2 + '" fill="none" stroke="' + COLORS.border + '" stroke-width="1.6"/>';
  } else {
    if (lvl2) s += '<path d="' + lvl2 + '" fill="none" stroke="rgba(255,255,255,.7)" stroke-width="2"/>';
    if (lvl4) s += '<path d="' + lvl4 + '" fill="none" stroke="rgba(255,255,255,.3)" stroke-width="1.2" stroke-dasharray="5 4"/>';
  }
  if (o.route) s += '<polyline points="' + o.route + '" fill="none" stroke="' + tokens.rain + '" stroke-width="5" stroke-dasharray="12 8" stroke-linecap="round"/>';
  return s + '</svg>';
}

/* ---------- labels ---------- */

const ORDER = { country: 0, state: 4, city: 1, town: 2, village: 3 }, SIZE = { country: 24, city: 21, town: 19, village: 17, state: 17 };

/** Place classes shown per map zoom. */
export const allowedClasses = z => (z <= 4 ? ['country'] : z <= 6 ? ['country', 'city'] : z <= 8 ? ['city', 'town'] : ['city', 'town', 'village']);

/**
 * Markers and place names with collision checks : our markers first, their name pill
 * right/left/above/below at a fixed distance (note dropped when tight, least overlap as last resort); then place
 * names by importance (max. 80 candidates), 10 px spacing, 40 px free at the bottom for legend/attribution.
 * @param {{name: string, note?: string, x: number, y: number}[]} markers view pixels
 * @param {Object[]} places from readTiles
 * @param {{z: number, W: number, H: number, radar?: boolean, measure: (text: string, px: number, weight: number, extra?: number) => number}} o
 * @returns {string} HTML (.mk pills, .pt dots, .lb labels)
 */
export function placeLabels(markers, places, o) {
  const { W, H, measure } = o, used = [], names = new Set();
  let h = '';
  const free = (r, own) => r.x >= 6 && r.y >= 6 && r.x + r.w <= W - 6 && r.y + r.h <= H - 40
    && !used.some(b => b !== own && r.x < b.x + b.w + 10 && r.x + r.w + 10 > b.x && r.y < b.y + b.h + 10 && r.y + r.h + 10 > b.y);
  if (o.radar) used.push({ x: 0, y: 0, w: 250, h: 52 });   /* time pill top left */
  const hh = 40, G = 14;
  const pts = markers.map(p => ({ ...p, box: { x: p.x - 11, y: p.y - 11, w: 22, h: 22 } }));
  pts.forEach(p => used.push(p.box));
  const overlap = r => used.reduce((s, b) => s + Math.max(0, Math.min(r.x + r.w, b.x + b.w) - Math.max(r.x, b.x)) * Math.max(0, Math.min(r.y + r.h, b.y + b.h) - Math.max(r.y, b.y)), 0)
    + Math.max(0, 6 - r.x) * hh + Math.max(0, r.x + r.w - (W - 6)) * hh + Math.max(0, 6 - r.y) * r.w + Math.max(0, r.y + r.h - (H - 40)) * r.w;
  const spots = (p, w) => [[p.x + 11 + G, p.y - hh / 2], [p.x - 11 - G - w, p.y - hh / 2], [p.x - w / 2, p.y - 11 - G - hh], [p.x - w / 2, p.y + 11 + G]];
  pts.forEach(p => {
    const widthWith = note => 26 + measure(p.name, 22, 500) + (note ? 8 + measure(p.note, 18, 400) : 0);
    let pick = null;
    for (const note of p.note ? [true, false] : [false]) {
      const w = widthWith(note), c = spots(p, w).find(s => free({ x: s[0], y: s[1], w, h: hh }, p.box));
      if (c) { pick = { c, w, note }; break; }
    }
    if (!pick) { const w = widthWith(false); pick = { c: spots(p, w).sort((a, b) => overlap({ x: a[0], y: a[1], w, h: hh }) - overlap({ x: b[0], y: b[1], w, h: hh }))[0], w, note: false }; }
    used.push({ x: pick.c[0], y: pick.c[1], w: pick.w, h: hh }); names.add(p.name.toLowerCase());
    h += '<div class="mk" style="left:' + pick.c[0].toFixed(0) + 'px;top:' + pick.c[1].toFixed(0) + 'px"><span>' + esc(p.name) + (pick.note ? '<small>' + esc(p.note) + '</small>' : '') + '</span></div>';
  });
  pts.forEach(p => { h += '<div class="pt" style="left:' + (p.x - 9).toFixed(0) + 'px;top:' + (p.y - 9).toFixed(0) + 'px"></div>'; });
  const allowed = allowedClasses(o.z);
  places.filter(p => p.name && allowed.includes(p.cls) && !names.has(p.name.toLowerCase()))
    .sort((a, b) => (ORDER[a.cls] - ORDER[b.cls]) || (a.rank - b.rank)).slice(0, 80).forEach(p => {
      const country = p.cls === 'country', fs = SIZE[p.cls] || 17;
      const w = measure(country ? p.name.toUpperCase() : p.name, fs, country ? 600 : 500, country ? 1.12 : 1) + (country ? 0 : 15), lh = fs + 8;
      const cand = country ? [[p.x - w / 2, p.y - lh / 2]] : [[p.x - 4, p.y - lh / 2], [p.x - w + 4, p.y - lh / 2]];
      const c = cand.find(s => free({ x: s[0], y: s[1], w, h: lh })); if (!c) return;
      used.push({ x: c[0], y: c[1], w, h: lh }); names.add(p.name.toLowerCase());
      h += '<div class="lb' + (country ? ' land' : '') + '" style="left:' + c[0].toFixed(0) + 'px;top:' + c[1].toFixed(0) + 'px;font-size:' + fs + 'px;'
        + (c === cand[1] ? 'flex-direction:row-reverse' : '') + '">' + (country ? '' : '<i></i>') + esc(p.name) + '</div>';
    });
  return h;
}

/* ---------- assembly ---------- */

/**
 * Map HTML for the `.karte` box (without the radar frames).
 * @param {{places?: {name: string, note?: string}[], extent?: string, route?: boolean, radar?: boolean}} m
 * @param {{home: {lat: number, lon: number}|null, base: Object, lang: string,
 *   geocode: (name: string) => Promise<{lat: number, lon: number}|null>,
 *   vectorTile: (z: number, x: number, y: number) => Promise<{layers: Object}|null>,
 *   measure: Function}} ctx
 * @returns {Promise<{html: string, radarBbox: string|null, light: boolean, complete: boolean}|null>} null = nothing to show
 *   (no place found); complete = all vector tiles loaded (else the card does not cache the result)
 */
export async function buildMap(m, ctx) {
  const W = MAP_W, H = MAP_H, light = ctx.base.kind === 'vector';
  let places;
  if (m.radar) { if (!ctx.home) return null; places = [{ ...ctx.home, note: '' }]; }
  else {
    const found = await Promise.all((m.places || []).filter(o => o && o.name).map(o => ctx.geocode(o.name).then(g => g && { ...o, lat: g.lat, lon: g.lon }, () => null)));
    places = found.filter(Boolean);
    if (!places.length) return null;
  }
  const { z, cx, cy } = fitView(places, m, ctx.home, W, H), x0 = cx - W / 2, y0 = cy - H / 2;
  let h = '';
  if (!light) {
    const n = Math.pow(2, z);
    for (const g of tileGrid(x0, y0, W, H, z)) {
      h += '<img class="k" src="' + esc(tileUrl(ctx.base.url, z, ((g.tx % n) + n) % n, g.ty)) + '" style="left:' + Math.round(g.tx * TILE - x0) + 'px;top:'
        + Math.round(g.ty * TILE - y0) + 'px;width:' + TILE + 'px;height:' + TILE + 'px" alt="">';
    }
  }
  if (m.radar) h += '<div class="radar" style="left:0;top:0;width:' + W + 'px;height:' + H + 'px"></div>';
  const tz = vectorZoom(z), grid = tileGrid(x0, y0, W, H, z, tz);
  const tiles = (await Promise.all(grid.map(g => ctx.vectorTile(tz, g.wx, g.ty).then(tile => tile && { tile, tx: g.tx, ty: g.ty }, () => null)))).filter(Boolean);
  const data = readTiles(tiles, { x0, y0, W, H, z, tz }, { base: light, lang: ctx.lang });
  const route = m.route && places.length > 1 ? places.map(o => { const p = mercator(o.lat, o.lon, z); return (p[0] - x0).toFixed(0) + ',' + (p[1] - y0).toFixed(0); }).join(' ') : '';
  h += mapSvg(data, z, W, H, { light, route });
  const markers = places.map(o => { const [px, py] = mercator(o.lat, o.lon, z); return { name: o.name, note: o.note, x: px - x0, y: py - y0 }; });
  h += placeLabels(markers, data.places, { z, W, H, radar: m.radar, measure: ctx.measure });
  h += (m.radar ? '<div class="leg">' + esc(t('visual.legendLight', null, ctx.lang)) + ' <i></i> ' + esc(t('visual.legendHeavy', null, ctx.lang)) + '</div><div class="time-label num"></div>' : '') + '<div class="source">' + esc(attribution(ctx.base, m.radar, ctx.lang)) + '</div>';
  return { html: h, radarBbox: m.radar ? bbox3857(x0, y0, W, H, z) : null, light, complete: tiles.length === grid.length };
}
