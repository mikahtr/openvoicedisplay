/* visual/patterns.js. German expectations are frozen outputs. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { localizeDates, formatNumber, withUnit, factTiles, numericColumns, photoCredit, photoCreditHtml, photoHtml, photoFiles, pickPhoto, plainText,
  renderPattern, PATTERNS, PHOTO_PATTERNS, placeLabels } from './patterns.js';
import { missingKeys } from '../i18n.js';
import './map.js';
import './radar.js';

test('withUnit: German like the original', () => {
  const cases = [
    [126000, 'US-Dollar', '126 Tsd. $'],
    [1234567, '', '1,23 Mio.'],
    [3500000000, 'Euro', '3,5 Mrd. €'],
    [8.1, 'Milliarden Menschen', '8,1 Mrd. Menschen'],
    [21.5, 'Grad Celsius', '21,5°'],
    [42, 'Prozent', '42 %'],
    [9999, 'm', '9.999 m'],
    [12500, 'km', '12,5 Tsd. km'],
    ['n/a', 'x<y', 'n/a x&lt;y'],
    [-15000, 'Tausend', '-15.000 Tsd.'],
    [2.345, '', '2,3'],
    [5000000, 'Mio. Einwohner', '5.000.000 Mio. Einwohner'],
  ];
  for (const [v, u, want] of cases) assert.equal(withUnit(v, u, 'de'), want, v + ' ' + u);
});

test('withUnit: English short forms; German unit words are not read in English', () => {
  assert.equal(withUnit(126000, 'US-Dollar', 'en'), '126 k $');
  assert.equal(withUnit(1234567, 'people', 'en'), '1.23 M people');
  assert.equal(withUnit(8.1, 'billion people', 'en'), '8.1 bn people');
  assert.equal(withUnit(8.1, 'Milliarden Menschen', 'en'), '8.1 Milliarden Menschen'); // german-ok
  assert.equal(withUnit(8.1, 'billion people', 'de'), '8,1 billion people');
  assert.equal(withUnit(21.5, 'degrees Celsius', 'en'), '21.5°');
  assert.equal(withUnit(12500, 'km', 'en'), '12.5 k km');
});

test('formatNumber: locale decimals, text escaped', () => {
  assert.equal(formatNumber(1234.56, null, 'de'), '1.234,6');
  assert.equal(formatNumber(1234.56, 0, 'en'), '1,235');
  assert.equal(formatNumber('<b>', null, 'de'), '&lt;b&gt;');
});

test('factTiles: pairs by length, odd count puts the longest full width at the end', () => {
  const html = factTiles([{ label: 'Höhe', value: '330 m' }, { label: 'Gebaut', value: '1889 für die Weltausstellung' }, { label: 'Ort', value: 'Paris' }], 2); // german-ok
  const order = [...html.matchAll(/<div class="f( breit)?"><div class="k">([^<]*)/g)].map(m => m[2] + (m[1] ? '*' : ''));
  assert.deepEqual(order, ['Höhe', 'Ort', 'Gebaut*']); // german-ok
  assert.equal(factTiles(Array.from({ length: 9 }, (_, i) => ({ label: 'k' + i, value: 'v' })), 2).match(/class="f[ "]/g).length, 6);
  assert.equal(factTiles([null, { label: '', value: '' }], 2), '<div class="fk"></div>');
});

test('numericColumns: all non-empty values numeric', () => {
  assert.deepEqual(numericColumns([['Bayern', '25', '2:1'], ['BVB', '', '1:1'], ['S04', '19', 'x']], 3), [false, true, false]);
  assert.deepEqual(numericColumns([], 2), [false, false]);
  assert.deepEqual(numericColumns([['a', ''], ['b', null]], 2), [false, false]);
});

test('photo credit: own source, Commons author + licence, fallback', () => {
  assert.equal(photoCredit({ source: 'spiegel.de' }, 'de'), 'Foto: spiegel.de');
  assert.equal(photoCredit({ artist: 'Jane Doe', license: 'CC BY-SA 4.0' }, 'de'), 'Foto: Jane Doe, CC BY-SA 4.0');
  assert.equal(photoCredit({ license: 'Public domain' }, 'en'), 'Photo: Public domain');
  assert.equal(photoCredit({}, 'de'), 'Foto: Wikimedia Commons');
  const h = photoHtml({ src: 'x.jpg', w: 2000, h: 1000, artist: 'A <b>', license: 'CC0' }, 420, 470, 'de');
  assert.match(h, /width:420px;height:280px/);   /* ratio clamped to 1.5 */
  assert.match(h, /<div class="cr">Foto: A &lt;b&gt;, CC0<\/div>/);
});

test('photo credit links the licence and the source page, https only', () => {
  const p = { artist: 'Jane <b>', license: 'CC BY-SA 4.0', licenseUrl: 'https://creativecommons.org/licenses/by-sa/4.0', sourceUrl: 'https://commons.wikimedia.org/wiki/File:X.jpg' };
  assert.equal(photoCreditHtml(p, 'en'), 'Photo: Jane &lt;b&gt;, <a href="https://creativecommons.org/licenses/by-sa/4.0" target="_blank" rel="noopener noreferrer">CC BY-SA 4.0</a>, '
    + '<a href="https://commons.wikimedia.org/wiki/File:X.jpg" target="_blank" rel="noopener noreferrer">Source</a>');
  assert.equal(photoCreditHtml({ ...p, licenseUrl: 'javascript:alert(1)', sourceUrl: undefined }, 'en'), 'Photo: Jane &lt;b&gt;, CC BY-SA 4.0');
  assert.equal(photoCreditHtml({ source: 'spiegel.de' }, 'en'), 'Photo: spiegel.de');
});

test('photo candidates: no graphics/maps, best ratio with priority bonus', () => {
  assert.deepEqual(photoFiles(['Eiffel.jpg', 'Wappen Paris.png', 'Flag.svg', 'Lagekarte X.png', 'Tour Eiffel.JPG']), ['Eiffel.jpg', 'Tour Eiffel.JPG']);
  const a = { w: 900, h: 1000 }, b = { w: 1600, h: 900 }, c = { w: 860, h: 1000 };
  assert.equal(pickPhoto([b, a]), a);
  assert.equal(pickPhoto([a, c]), a);   /* nearly equal ratio: earlier (Wikidata) wins */
  assert.equal(pickPhoto([]), null);
  assert.equal(plainText('<a href="//x">Jane&amp;John</a>  <span>Doe</span>'), 'Jane&John Doe');
});

test('renderPattern: every catalog pattern renders, unknown → header only', () => {
  for (const type of ['profile', 'map', 'calculation', 'figure', 'ranking', 'trend', 'share', 'comparison', 'steps', 'table', 'timeline',
    'countdown', 'term', 'quote', 'suggestion']) assert.ok(PATTERNS[type], type);
  assert.equal(renderPattern({ title: 'T', subtitle: 'U', pattern: { type: 'nope' } }, { lang: 'de' }),
    '<div class="kopf"><div class="t">T</div><div class="u">U</div></div>');
});

test('patterns read the English fields', () => {
  const c = { lang: 'de', hass: { config: { time_zone: 'Europe/Berlin' } }, now: new Date('2026-10-10T20:30:00+02:00') };
  const r = (pattern, a = {}) => renderPattern({ title: 'T', ...a, pattern }, c);
  assert.match(r({ type: 'calculation', expression: '15 % von 240', result: '36', unit: '€', steps: ['240 × 0,15'] }), /15 % von 240.*= 36<small>€<\/small>.*240 × 0,15/); // german-ok
  assert.match(r({ type: 'figure', value: '83,5', unit: 'Mio.', context: ['mehr als X'] }), /83,5<small>Mio\.<\/small>.*mehr als X/); // german-ok
  assert.match(r({ type: 'ranking', entries: [{ text: 'A', value: 10, label: '10 m' }, { text: 'B', value: 5 }] }), /width:100\.0%.*10 m.*width:50\.0%.*>5</);
  assert.match(r({ type: 'ranking', unit: 'm', entries: [{ text: 'A', value: 8849, label: '8.849 m' }, { text: 'B', value: 8516 }] }), />8\.516 m</); // a value without label gets the unit
  assert.match(r({ type: 'trend', unit: 'Prozent', points: [{ x: '2020', y: 1 }, { x: '2021', y: 2 }] }), />1 %<.*>2020<.*>2 %</);
  assert.match(r({ type: 'share', entries: [{ text: 'A', value: 60 }, { text: 'B', value: 40.25 }] }), /A<\/span><b class="num">60 %.*40,3 %/);
  assert.match(r({ type: 'comparison', columns: ['', 'X', 'Y'], rows: [{ label: 'Preis', values: ['1', '2'] }] }), /repeat\(2, 1fr\).*>X<.*Preis.*>1<.*>2</);
  assert.match(r({ type: 'steps', steps: ['a', 'b'] }), /grid-template-columns:1fr">.*<b>1<\/b><span>a/);
  assert.match(r({ type: 'table', header: ['Team', 'Pkt'], rows: [['A', '3'], ['B', '']] }), /<th class="r">Pkt.*<td class="r num">3.*–<\/span>/);
  assert.match(r({ type: 'timeline', events: [{ when: '1889', text: 'gebaut' }] }), /1889<\/span>.*gebaut/);
  assert.match(r({ type: 'countdown', date: '2026-12-24', occasion: 'Heiligabend' }), /75<small>Tage<\/small>.*Heiligabend.*Donnerstag, 24\. Dezember 2026.*noch 11 Wochen/); // german-ok
  assert.match(r({ type: 'countdown', date: '2026-10-11', occasion: 'X' }), /1<small>Tag<\/small>.*noch 1 Woche</); // german-ok
  assert.match(r({ type: 'term', term: 'Resilienz', explanation: 'E', synonyms: ['W'] }), /Resilienz.*Ähnlich.*<span>W/); // german-ok
  assert.match(r({ type: 'quote', text: 'Q', author: 'A' }), /Q<\/div><div class="v">— A/);
  assert.match(r({ type: 'suggestion', suggestion: 'S', reason: 'R', extras: ['E'] }), /class="a">S.*class="b">R.*<span>E/);
  assert.match(r({ type: 'profile', facts: [{ label: 'L', value: 'V' }] }, { subtitle: 'U' }), /class="sb"><div class="rest"><div class="kopf">.*L<\/div><div class="v">V/);
  assert.match(r({ type: 'map', places: [] }), /<div class="karte"><\/div>/);
});

test('photo: only the photo patterns show it; profile/term/suggestion in their own layout, the others left of header + content', () => {
  assert.deepEqual(PHOTO_PATTERNS, ['profile', 'term', 'suggestion', 'figure', 'timeline', 'steps', 'quote']);
  const photo = { src: 'p.jpg', w: 800, h: 600, source: 'Wikimedia Commons' };
  const data = { figure: { value: '330', unit: 'm' }, timeline: { events: [{ when: '1889', text: 'X' }] }, steps: { steps: ['a'] }, quote: { text: 'Q' },
    profile: { facts: [] }, term: { term: 'T' }, suggestion: { suggestion: 'S' }, ranking: { entries: [] }, calculation: { result: '1' }, countdown: { date: '2026-12-24' },
    map: { places: [] }, trend: { points: [] }, share: { entries: [] }, table: { rows: [] }, comparison: { rows: [] } };
  const c = { lang: 'de', hass: { config: { time_zone: 'Europe/Berlin' } }, now: new Date('2026-10-10T20:30:00+02:00') };
  for (const [type, m] of Object.entries(data)) {
    const a = { title: 'T', pattern: { type, ...m } }, withPhoto = renderPattern(a, { ...c, photo }), without = renderPattern(a, c);
    assert.doesNotMatch(without, /class="foto"/, type);
    if (!PHOTO_PATTERNS.includes(type)) { assert.equal(withPhoto, without, type); continue; }
    assert.equal((withPhoto.match(/<img src="p\.jpg"/g) || []).length, 1, type);
    assert.match(withPhoto, /Foto: Wikimedia Commons/, type);
    if (['figure', 'timeline', 'steps', 'quote'].includes(type)) {
      assert.equal(withPhoto, '<div class="sb">' + photoHtml(photo, 380, 440, 'de') + '<div class="rest">' + without + '</div></div>', type);
    }
  }
});

test('i18n: every visual key in de and en', () => {
  assert.deepEqual(missingKeys('visual.'), []);
});

test('localizeDates: ISO dates become the locale date; invalid ones and other text stay', () => {
  assert.equal(localizeDates('1879-03-14', 'de'), '14. März 1879'); // german-ok
  assert.equal(localizeDates('1879-03-14 – 1955-04-18', 'en'), 'March 14, 1879 – April 18, 1955');
  assert.equal(localizeDates('1879-02-30 und 2026-10', 'de'), '1879-02-30 und 2026-10'); // german-ok
});

test('renderPattern: profile facts show dates localized, countdown keeps its machine date', () => {
  const a = { title: 'Einstein', pattern: { type: 'profile', facts: [{ label: 'Geboren', value: '1879-03-14' }] } };
  assert.match(renderPattern(a, { lang: 'de' }), /14\. März 1879/); // german-ok
  assert.match(renderPattern(a, { lang: 'en' }), /March 14, 1879/);
  const cd = { title: 'x', pattern: { type: 'countdown', date: '2030-01-01', occasion: 'Neujahr' } }; // german-ok
  assert.match(renderPattern(cd, { lang: 'de', now: new Date('2029-12-25T10:00:00Z') }), /Dienstag, 1\. Januar 2030/); // german-ok
});

test('placeLabels: labels clear of the line and of each other, extremes kept', () => {
  const ys = [270, 120, 240, 100, 110, 250, 200, 270, 180, 170];
  const pts = ys.map((y, i) => ({ x: 56 + i * 106, y })), widths = ys.map(() => 60);
  const area = { W: 1068, yMin: 26, yMax: 316 };
  const out = placeLabels(pts, widths, area);
  const boxes = out.map((o, i) => o && { i, l: o.anchor === 'middle' ? o.x - 30 : o.anchor === 'end' ? o.x - 60 : o.x, t: o.y - 22, b: o.y + 7 }).filter(Boolean).map(b => ({ ...b, r: b.l + 60 }));
  assert.ok(out[0] && out[9] && out[3] && out[7], 'first, last, min and max are kept');
  for (const b of boxes) {
    assert.ok(b.l >= 0 && b.r <= area.W && b.t >= area.yMin && b.b <= area.yMax, 'inside the chart area');
    for (let i = 0; i < pts.length - 1; i++) for (let j = 0; j <= 50; j++) {
      const x = pts[i].x + (pts[i + 1].x - pts[i].x) * j / 50, y = pts[i].y + (pts[i + 1].y - pts[i].y) * j / 50;
      assert.ok(!(x > b.l && x < b.r && y > b.t && y < b.b), 'label ' + b.i + ' touches the line');
    }
  }
  for (const a of boxes) for (const b of boxes) if (a.i < b.i) assert.ok(a.r <= b.l || b.r <= a.l || a.b <= b.t || b.b <= a.t, 'labels ' + a.i + '/' + b.i + ' collide');
});
