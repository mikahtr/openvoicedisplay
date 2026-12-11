// SPDX-License-Identifier: AGPL-3.0-only
/* Visual card: rain radar. DWD radar with nowcast (WMS layer dwd:Niederschlagsradar),
   now up to 2 h ahead in 10-minute steps, recoloured to the usual scale (light → dark blue, purple from ~15 mm/h like
   thunderstorms), animated.

   Coverage: the DWD composite covers Germany and the border areas only (map.js DWD_COVERAGE). Outside, the card's
   `radar` option defaults to `none` and the radar view shows a short notice instead (visual.js).
   The recolouring uses an off-screen canvas; the result is inserted as <img> (slow Android WebViews show no canvas). */

import { t, locale } from '../base.js';


/** DWD legend colours, 0.1 … ≥ 150 mm/h. */
export const DWD_LEVELS = [[51, 255, 255], [26, 204, 154], [1, 153, 52], [77, 179, 27], [153, 204, 1], [204, 230, 1], [255, 255, 1], [255, 196, 1],
  [255, 137, 1], [255, 69, 1], [254, 0, 0], [229, 0, 76], [204, 0, 152], [102, 0, 203], [0, 0, 254]];
/** Our colours (RGBA) per DWD level. */
export const OUR_LEVELS = [[170, 215, 255, 150], [150, 205, 255, 175], [110, 175, 250, 195], [75, 145, 242, 210], [55, 120, 228, 220], [40, 95, 210, 228],
  [30, 75, 190, 232], [22, 58, 165, 236], [14, 40, 135, 240], [150, 50, 205, 242], [170, 45, 215, 245], [190, 50, 222, 248], [210, 60, 228, 250],
  [225, 70, 230, 252], [240, 95, 238, 255]];

const colorCache = new Map();
/**
 * Our RGBA for a DWD pixel colour: nearest DWD level (squared RGB distance < 4000), else transparent.
 * @returns {number[]} [r, g, b, a]
 */
export function radarColor(r, g, b) {
  const k = (r << 16) | (g << 8) | b; let v = colorCache.get(k);
  if (!v) {
    let best = 0, d = 1e9;
    DWD_LEVELS.forEach((c, i) => { const e = (c[0] - r) ** 2 + (c[1] - g) ** 2 + (c[2] - b) ** 2; if (e < d) { d = e; best = i; } });
    v = d < 4000 ? OUR_LEVELS[best] : [0, 0, 0, 0]; colorCache.set(k, v);
  }
  return v;
}

/**
 * Recolour RGBA pixel data in place (alpha < 40 → transparent).
 * @param {Uint8ClampedArray|number[]} p
 */
export function recolor(p) {
  for (let j = 0; j < p.length; j += 4) {
    if (p[j + 3] < 40) { p[j + 3] = 0; continue; }
    const v = radarColor(p[j], p[j + 1], p[j + 2]); p[j] = v[0]; p[j + 1] = v[1]; p[j + 2] = v[2]; p[j + 3] = v[3];
  }
  return p;
}

/**
 * Frame times: the last finished 5-minute step (now − 5 min, floored) and 12 more every 10 minutes.
 * @param {number} nowMs
 * @returns {Date[]}
 */
export function frameTimes(nowMs) {
  const first = Math.floor(nowMs / 300000) * 300000 - 300000;
  return Array.from({ length: 13 }, (_, i) => new Date(first + i * 600000));
}

/** Frame labels: `now` / `20:40 · forecast`. */
export function frameLabels(times, lang) {
  const f = new Intl.DateTimeFormat(locale(lang), { hour: '2-digit', minute: '2-digit' });
  return times.map((d, i) => (i === 0 ? t('visual.radarNow', null, lang) : t('visual.radarForecast', { t: f.format(d) }, lang)));
}

/** DWD WMS GetMap URL (EPSG:3857). */
export const dwdUrl = (bbox, w, h, time) => 'https://maps.dwd.de/geoserver/dwd/wms?service=WMS&version=1.3.0&request=GetMap&layers=dwd:Niederschlagsradar&crs=EPSG:3857&bbox='
  + bbox + '&width=' + w + '&height=' + h + '&format=image/png&transparent=true&time=' + time.toISOString().replace('.000', '');

/* same map in the same 5-minute step: reuse finished frames (no 13 DWD requests + recolouring); free older blobs */
let cache = null;
const revoke = rc => rc.images.forEach(e => e && URL.revokeObjectURL(e.src));

/**
 * Load, recolour and animate the radar frames into `.radar` of the map box; resolves once the current frame shows.
 * @param {HTMLElement} box map box with `.radar` and `.time-label`
 * @param {string} bbox EPSG:3857 bbox (map.js bbox3857)
 */
export async function runRadar(box, bbox, W, H, lang) {
  const target = box.querySelector('.radar'), timeEl = box.querySelector('.time-label');
  const times = frameTimes(Date.now()), NOW = 0, labels = frameLabels(times, lang);
  /* half resolution is enough (1 km radar grid) and spares slow CPUs */
  const w2 = Math.round(W / 2), h2 = Math.round(H / 2);
  const load = d => new Promise(ok => { const i = new Image(); i.crossOrigin = 'anonymous'; i.onload = () => ok(i); i.onerror = () => ok(null); i.src = dwdUrl(bbox, w2, h2, d); });
  const recolour = img => {
    const c = document.createElement('canvas'); c.width = w2; c.height = h2; const g = c.getContext('2d'); g.drawImage(img, 0, 0, w2, h2);
    const d = g.getImageData(0, 0, w2, h2); recolor(d.data); g.putImageData(d, 0, 0);
    return new Promise(ok => c.toBlob(b => { const e = new Image(); e.onload = () => ok(e); e.onerror = () => ok(null); e.src = URL.createObjectURL(b); }, 'image/png'));
  };
  const key = bbox + '|' + times[0].getTime();
  if (cache && cache.key !== key) { revoke(cache); cache = null; }
  const kept = cache && cache.done ? cache.images : null;
  if (!kept) cache = { key, images: [], done: false };   /* an unfinished one belongs to its (aborted) run */
  const rc = cache;
  const frames = times.map((d, i) => ({ label: labels[i], el: null }));
  const insert = (f, e) => { if (!e) return; e.style.width = W + 'px'; e.style.height = H + 'px'; f.el = e; target.appendChild(e); };
  /* load all at once, recolour one after the other; the current frame first (then the map is ready) */
  const loading = kept ? kept.map(e => Promise.resolve(e)) : times.map(load);
  const finished = async i => (kept ? kept[i] : (rc.images[i] = await recolour(await loading[i]).catch(() => null)));
  const first = await Promise.race([loading[NOW], new Promise(r => setTimeout(() => r(null), 8000))]);
  if (first) insert(frames[NOW], await finished(NOW));
  const show = k => { frames.forEach((f, i) => f.el && f.el.classList.toggle('an', i === k)); timeEl.textContent = frames[k].label; };
  show(NOW);
  (async () => {
    for (let i = 0; i < frames.length; i++) { if (i === NOW || !target.isConnected) continue; if (await loading[i]) insert(frames[i], await finished(i)); }
    if (!kept) {
      if (target.isConnected) rc.done = true;
      else { revoke(rc); if (cache === rc) cache = null; }   /* aborted: nobody shows or reuses these frames */
    }
    /* 0.6 s per frame, 1.2 s after the last one before restarting */
    const ready = frames.map((f, i) => (f.el ? i : -1)).filter(i => i >= 0);
    if (ready.length < 2) return;
    let n = Math.max(0, ready.indexOf(NOW));
    const step = () => { if (!target.isConnected) return; n = (n + 1) % ready.length; show(ready[n]); setTimeout(step, n === ready.length - 1 ? 1200 : 600); };
    setTimeout(step, 600);
  })();
}
