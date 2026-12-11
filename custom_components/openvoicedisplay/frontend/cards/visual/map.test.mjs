/* visual/map.js: tile math, options, vector → SVG rendering, label placement, assembly with fake services. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mercator, fitView, tileGrid, vectorZoom, tileUrl, bbox3857, homeLocation, radarProvider, baseLayer, attribution, ringsPath,
  readTiles, mapSvg, placeLabels, allowedClasses, roadClass, roadWidth, buildMap, COLORS, MAP_W, MAP_H } from './map.js';

const HOME = { name: 'Home', lat: 50.11, lon: 8.682 };   /* neutral: Frankfurt am Main */

test('mercator and tile grid', () => {
  assert.deepEqual(mercator(0, 0, 0), [128, 128]);
  const [x, y] = mercator(50.11, 8.682, 8);
  assert.equal(Math.floor(x / 256), 134); assert.equal(Math.floor(y / 256), 86);   /* OSM tile 8/134/86 */
  /* across the antimeridian at z 1: tx -1 wraps to 1 */
  assert.deepEqual(tileGrid(-100, 0, 200, 100, 1).map(g => [g.tx, g.wx, g.ty]), [[-1, 1, 0], [0, 0, 0]]);
  /* coarser tiles: z 3 view in z 2 tiles */
  assert.deepEqual(tileGrid(400, 400, 300, 300, 3, 2).map(g => [g.tx, g.ty]), [[0, 0], [0, 1], [1, 0], [1, 1]]);
  assert.deepEqual([vectorZoom(0), vectorZoom(8), vectorZoom(20)], [0, 7, 14]);
  assert.equal(tileUrl('https://t/{z}/{x}/{y}.pbf', 3, 4, 5), 'https://t/3/4/5.pbf');
  assert.equal(bbox3857(0, 0, 256, 256, 0), '-20037508,-20037508,20037508,20037508');
});

test('fitView: radar, extent zoom, several places fit with label room', () => {
  assert.equal(fitView([], { radar: true }, HOME).z, 8);
  assert.equal(fitView([HOME], { extent: 'city' }, HOME).z, 11);
  assert.equal(fitView([HOME], { extent: 'world' }, HOME).z, 2);
  assert.equal(fitView([HOME], {}, HOME).z, 8);
  const v = fitView([{ lat: 52.52, lon: 13.40 }, { lat: 48.14, lon: 11.58 }], {}, HOME);   /* Berlin – Munich */
  assert.equal(v.z, 6);
  const [bx] = mercator(52.52, 13.40, 6), [mx] = mercator(48.14, 11.58, 6);
  assert.equal(v.cx, (bx + mx) / 2 + 110);
});

test('home location: option, else HA location, never a hard-coded place', () => {
  const hass = { config: { latitude: 48.1, longitude: 11.6, location_name: 'Zuhause' } };
  assert.deepEqual(homeLocation({}, hass), { name: 'Zuhause', lat: 48.1, lon: 11.6 });
  assert.deepEqual(homeLocation({ home: HOME }, hass), HOME);
  assert.equal(homeLocation({}, { config: {} }), null);
  assert.equal(homeLocation({}, undefined), null);
});

test('radar provider: DWD only where it covers', () => {
  assert.equal(radarProvider({}, HOME), 'dwd');
  assert.equal(radarProvider({}, { lat: 51.5, lon: -0.12 }), 'none');   /* London */
  assert.equal(radarProvider({}, null), 'none');
  assert.equal(radarProvider({ radar: 'none' }, HOME), 'none');
  assert.equal(radarProvider({ radar: 'dwd' }, { lat: 0, lon: 0 }), 'dwd');
});

test('base layer and attribution', () => {
  assert.deepEqual(baseLayer({}), { kind: 'vector' });
  assert.deepEqual(baseLayer({ tiles: { provider: 'esri' } }), { kind: 'vector' });   /* no key → no Esri */
  const esri = baseLayer({ tiles: { provider: 'esri', key: 'a b' } });
  assert.equal(esri.url, 'https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}?token=a%20b');
  assert.match(esri.attribution, /Powered by Esri/);
  const own = baseLayer({ tiles: { url: 'https://x/{z}/{y}/{x}', attribution: 'Esri, Maxar' } });
  assert.deepEqual(own, { kind: 'raster', url: 'https://x/{z}/{y}/{x}', attribution: 'Esri, Maxar' });
  assert.equal(attribution({ kind: 'vector' }, false, 'de'), 'Karte: © OpenStreetMap-Mitwirkende, OpenMapTiles, OpenFreeMap');
  assert.equal(attribution({ kind: 'vector' }, true, 'en'), 'Radar: Deutscher Wetterdienst (CC BY 4.0), modified · Map: © OpenStreetMap contributors, OpenMapTiles, OpenFreeMap');
  assert.equal(attribution(own, true, 'de'), 'Radar: Deutscher Wetterdienst (CC BY 4.0), bearbeitet · Bild: Esri, Maxar · Karte: © OpenStreetMap-Mitwirkende, OpenMapTiles, OpenFreeMap'); // german-ok
});

test('ringsPath: whole pixels, near points dropped, outside rings skipped', () => {
  const id = (x, y) => [x, y], P = pts => pts.map(([x, y]) => ({ x, y }));
  assert.equal(ringsPath([P([[0.4, 0.4], [0.9, 0.2], [10.2, 0], [10, 1], [20, 0]])], id, false, 100, 100), 'M0 0 10 0 20 0');
  assert.equal(ringsPath([P([[0, 0], [10, 0], [10, 10], [0, 0]])], id, true, 100, 100), 'M0 0 10 0 10 10 0 0Z');
  assert.equal(ringsPath([P([[200, 0], [300, 0]])], id, false, 100, 100), '');
  assert.equal(ringsPath([P([[0, 0], [1, 0]])], id, true, 100, 100), '');   /* degenerate polygon */
});

/* fake decoded vector tile (the vendored VectorTile API: layers[name].length/extent/feature(i)) */
const layer = feats => ({ extent: 4096, length: feats.length, feature: i => feats[i] });
const feat = (type, properties, rings) => ({ type, properties, loadGeometry: () => rings.map(r => r.map(([x, y]) => ({ x, y }))) });
const square = [[0, 0], [4096, 0], [4096, 4096], [0, 4096], [0, 0]];
function fakeTile() {
  return { layers: {
    water: layer([feat(3, { class: 'lake' }, [square])]),
    landcover: layer([feat(3, { class: 'wood' }, [square]), feat(3, { class: 'farmland' }, [square])]),
    park: layer([feat(3, {}, [square])]),
    transportation: layer([
      feat(2, { class: 'motorway' }, [[[0, 100], [4096, 100]]]),
      feat(2, { class: 'secondary' }, [[[0, 200], [4096, 200]]]),
      feat(2, { class: 'minor' }, [[[0, 300], [4096, 300]]]),
      feat(2, { class: 'primary', brunnel: 'tunnel' }, [[[0, 400], [4096, 400]]]),
      feat(2, { class: 'rail' }, [[[0, 500], [4096, 500]]]),
    ]),
    boundary: layer([feat(2, { admin_level: 2 }, [[[0, 0], [4096, 4096]]]), feat(2, { admin_level: 4 }, [[[0, 4096], [4096, 0]]]),
      feat(2, { admin_level: 2, maritime: 1 }, [[[0, 10], [4096, 10]]])]),
    place: layer([feat(1, { class: 'city', name: 'Köln', 'name:en': 'Cologne', rank: 3 }, [[[2048, 2048]]])]), // german-ok
  } };
}

test('readTiles: layers and road classes limited by zoom', () => {
  const view = z => ({ x0: 0, y0: 0, W: 512, H: 512, z, tz: z - 1 });
  const lo = readTiles([{ tile: fakeTile(), tx: 0, ty: 0 }], view(6), { base: true, lang: 'en' });
  assert.deepEqual(Object.keys(lo.buckets).sort(), ['road:motorway', 'water']);   /* no landcover < 8, park < 10, only motorway */
  assert.deepEqual(lo.borders.map(b => b.lvl), [2]);   /* admin level 4 from z 7, maritime never */
  assert.deepEqual(lo.places.map(p => [p.name, p.x, p.y]), [['Cologne', 256, 256]]);   /* tile of z−1 spans 512 px */
  const hi = readTiles([{ tile: fakeTile(), tx: 0, ty: 0 }], view(12), { base: true, lang: 'de' });
  assert.deepEqual(Object.keys(hi.buckets).sort(), ['park', 'road:motorway', 'road:secondary', 'water', 'wood']);   /* minor from 13, tunnels/rail never */
  assert.ok('road:minor' in readTiles([{ tile: fakeTile(), tx: 0, ty: 0 }], view(14), { base: true }).buckets);
  assert.equal(hi.places[0].name, 'Köln');   /* no name:de → name; german-ok */
  const raster = readTiles([{ tile: fakeTile(), tx: 0, ty: 0 }], view(8), { base: false });
  assert.deepEqual(raster.buckets, {});
  assert.equal(raster.borders.length, 2);
  assert.equal(roadClass('service'), null); assert.equal(roadClass('trunk'), 'trunk');
  assert.ok(roadWidth('motorway', 12) > roadWidth('motorway', 6));
});

test('mapSvg: one path per style, roads defined once and drawn twice, light colours vs. satellite borders, route', () => {
  const data = readTiles([{ tile: fakeTile(), tx: 0, ty: 0 }], { x0: 0, y0: 0, W: 512, H: 512, z: 13, tz: 12 }, { base: true });
  const light = mapSvg(data, 13, 512, 512, { light: true, route: '1,2 3,4' });
  assert.equal((light.match(/<path /g) || []).length, Object.keys(data.buckets).length + 2);   /* buckets incl. road defs + 2 border levels */
  assert.equal((light.match(/<use xlink:href="#ovd-road-/g) || []).length, 2 * 3 - 1);   /* 3 road classes, minor has no casing below z 14 */
  assert.ok(light.indexOf('#ovd-road-motorway" fill="none" stroke-linecap="round" stroke-linejoin="round" stroke="' + COLORS.motorwayCase) > 0);
  assert.ok(light.indexOf(COLORS.water) < light.indexOf(COLORS.wood) && light.indexOf(COLORS.wood) < light.indexOf(COLORS.motorway));
  assert.match(light, new RegExp('stroke="' + COLORS.border + '"'));
  assert.match(light, /<polyline points="1,2 3,4"/);
  const dark = mapSvg(data, 12, 512, 512, { light: false });
  assert.doesNotMatch(dark, new RegExp(COLORS.water));
  assert.match(dark, /stroke="rgba\(255,255,255,\.7\)" stroke-width="2"/);
});

const measure = text => text.length * 10;

test('placeLabels: marker pill right of the point, overlapping names dropped', () => {
  const html = placeLabels([{ name: 'Paris', note: 'Hauptstadt', x: 300, y: 200 }],
    [{ name: 'Paris', cls: 'city', x: 300, y: 200, rank: 1 }, { name: 'Versailles', cls: 'town', x: 310, y: 210, rank: 5 },
      { name: 'Lyon', cls: 'city', x: 700, y: 400, rank: 2 }, { name: 'Dorf', cls: 'village', x: 100, y: 100, rank: 9 }],
    { z: 8, W: MAP_W, H: MAP_H, measure });
  assert.match(html, /<div class="mk" style="left:325px;top:180px"><span>Paris<small>Hauptstadt<\/small><\/span><\/div>/);
  assert.match(html, /<div class="pt" style="left:291px;top:191px">/);
  assert.match(html, /<i><\/i>Lyon</);
  assert.doesNotMatch(html, /Versailles|Dorf|<i><\/i>Paris/);   /* overlap / class not shown at z 8 / our marker already named it */
  assert.deepEqual(allowedClasses(4), ['country']);
  assert.deepEqual(allowedClasses(11), ['city', 'town', 'village']);
});

test('placeLabels: marker at the right edge goes left; radar keeps the time pill free', () => {
  const html = placeLabels([{ name: 'Edge', x: 1000, y: 200 }], [], { z: 8, W: MAP_W, H: MAP_H, measure });
  assert.match(html, /class="mk" style="left:909px;top:180px"/);   /* 1000 − 11 − 14 − (26 + 40) */
  const r = placeLabels([], [{ name: 'Top', cls: 'city', x: 20, y: 20, rank: 1 }], { z: 8, W: MAP_W, H: MAP_H, radar: true, measure });
  assert.equal(r, '');
});

test('buildMap: geocoded places on the light vector map', async () => {
  const calls = [];
  const ctx = {
    home: HOME, base: { kind: 'vector' }, lang: 'de', measure,
    geocode: async name => ({ Paris: { lat: 48.8566, lon: 2.3522 } }[name] || null),
    vectorTile: async (z, x, y) => { calls.push([z, x, y]); return fakeTile(); },
  };
  const res = await buildMap({ places: [{ name: 'Paris', note: '' }, { name: 'Nowhere' }], extent: 'country' }, ctx);
  assert.equal(res.light, true); assert.equal(res.complete, true); assert.equal(res.radarBbox, null);
  assert.ok(calls.length > 0 && calls.every(c => c[0] === 4));
  assert.doesNotMatch(res.html, /<img/);
  assert.match(res.html, /<svg style="left:0;top:0" width="1066" height="538"><path d=/);
  assert.match(res.html, /<span>Paris<\/span>/);
  assert.match(res.html, /<div class="source">Karte: © OpenStreetMap-Mitwirkende, OpenMapTiles, OpenFreeMap<\/div>$/);
  assert.equal(await buildMap({ places: [{ name: 'Nowhere' }] }, ctx), null);   /* → text fallback in the card */
});

test('buildMap: radar around home on a raster base, failed tiles mark the result incomplete', async () => {
  const ctx = { home: HOME, base: { kind: 'raster', url: 'https://img/{z}/{y}/{x}', attribution: 'Esri' }, lang: 'en', measure,
    geocode: async () => null, vectorTile: async (z, x) => (x % 2 ? null : fakeTile()) };
  const res = await buildMap({ radar: true }, ctx);
  assert.equal(res.light, false); assert.equal(res.complete, false);
  assert.match(res.html, /<img class="k" src="https:\/\/img\/8\/85\/132"/);
  assert.match(res.html, /<div class="radar" style="left:0;top:0;width:1066px;height:538px"><\/div>/);
  assert.match(res.html, /<div class="leg">light <i><\/i> heavy · thunderstorm<\/div><div class="time-label num"><\/div>/);
  assert.match(res.html, /Radar: Deutscher Wetterdienst \(CC BY 4\.0\), modified · Imagery: Esri · Map:/);
  assert.match(res.radarBbox, /^\d+,\d+,\d+,\d+$/);
  assert.equal(await buildMap({ radar: true }, { ...ctx, home: null }), null);
});
