/* visual/radar.js: DWD colour mapping, frame times/labels, WMS URL. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { radarColor, recolor, frameTimes, frameLabels, dwdUrl, runRadar, DWD_LEVELS, OUR_LEVELS } from './radar.js';

test('radarColor: nearest DWD level, unknown colours transparent', () => {
  DWD_LEVELS.forEach((c, i) => assert.deepEqual(radarColor(...c), OUR_LEVELS[i]));
  assert.deepEqual(radarColor(255, 255, 20), OUR_LEVELS[6]);   /* close to yellow */
  assert.deepEqual(radarColor(128, 128, 128), [0, 0, 0, 0]);   /* grey (e.g. borders in the WMS image) */
});

test('recolor: faint pixels cleared, rain pixels mapped', () => {
  const p = recolor([51, 255, 255, 255, 51, 255, 255, 30]);
  assert.deepEqual(p, [...OUR_LEVELS[0], 51, 255, 255, 0]);
});

test('frames: last finished 5-minute step, then 12 × 10 minutes; labels', () => {
  const times = frameTimes(Date.parse('2026-10-10T18:33:20Z'));
  assert.equal(times.length, 13);
  assert.equal(times[0].toISOString(), '2026-10-10T18:25:00.000Z');
  assert.equal(times[12].toISOString(), '2026-10-10T20:25:00.000Z');
  const de = frameLabels(times, 'de');
  assert.equal(de[0], 'jetzt'); // german-ok
  assert.match(de[1], /^\d\d:\d5 · Vorhersage$/);
  assert.equal(frameLabels(times, 'en')[0], 'now');
  assert.equal(dwdUrl('1,2,3,4', 533, 269, times[0]),
    'https://maps.dwd.de/geoserver/dwd/wms?service=WMS&version=1.3.0&request=GetMap&layers=dwd:Niederschlagsradar&crs=EPSG:3857&bbox=1,2,3,4&width=533&height=269&format=image/png&transparent=true&time=2026-10-10T18:25:00Z');
});

/* fake browser for runRadar: images load at once, canvases recolour, blob URLs are counted */
function fakeBrowser(t) {
  const blobs = { made: new Set(), revoked: new Set() };
  let n = 0;
  globalThis.Image = class {
    constructor() { this.style = {}; this.classList = { toggle() {} }; this.naturalWidth = 1; }
    set src(v) { this._src = v; queueMicrotask(() => this.onload && this.onload()); }
    get src() { return this._src; }
  };
  globalThis.document = { createElement: () => ({
    getContext: () => ({ drawImage() {}, getImageData: () => ({ data: [] }), putImageData() {} }),
    toBlob: cb => queueMicrotask(() => cb({})),
  }) };
  t.mock.method(URL, 'createObjectURL', () => { const u = 'blob:' + (++n); blobs.made.add(u); return u; });
  t.mock.method(URL, 'revokeObjectURL', u => blobs.revoked.add(u));
  t.mock.timers.enable({ apis: ['setTimeout'] });
  return blobs;
}
const ticks = async () => { for (let i = 0; i < 200; i++) await new Promise(r => setImmediate(r)); };

test('runRadar: an aborted run (card gone) frees its blob URLs; a finished one keeps them for reuse', async t => {
  const blobs = fakeBrowser(t);
  let appended = 0;
  const target = { isConnected: true, appendChild() { if (++appended === 3) target.isConnected = false; } };
  const box = { querySelector: s => (s === '.radar' ? target : {}) };
  await runRadar(box, '0,0,1,1', 100, 100, 'en');
  await ticks();
  assert.ok(blobs.made.size >= 3);
  assert.deepEqual([...blobs.made].filter(u => !blobs.revoked.has(u)), []);

  /* a complete run in a new 5-minute step: nothing revoked, the next run of the same step reuses all frames */
  t.mock.timers.reset(); blobs.made.clear(); blobs.revoked.clear();
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const full = { isConnected: true, appendChild() {} };
  await runRadar({ querySelector: s => (s === '.radar' ? full : {}) }, '0,0,2,2', 100, 100, 'en');
  await ticks();
  assert.equal(blobs.made.size, 13);
  assert.equal(blobs.revoked.size, 0);
  await runRadar({ querySelector: s => (s === '.radar' ? full : {}) }, '0,0,2,2', 100, 100, 'en');
  await ticks();
  assert.equal(blobs.made.size, 13);
  full.isConnected = false;
});
