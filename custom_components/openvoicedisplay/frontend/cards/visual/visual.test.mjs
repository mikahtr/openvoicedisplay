/* visual/visual.js: service glue that runs without a DOM (wiki language, geocoding via window.openvoicedisplay). */
import { test } from 'node:test';
import assert from 'node:assert/strict';

globalThis.HTMLElement ??= class {};
const { wikiLanguage, geocoder, photoSrc } = await import('./visual.js');

test('wikiLanguage: option → card language, only a valid code, else en', () => {
  assert.equal(wikiLanguage({ wiki_language: 'DE' }, 'de'), 'de');
  assert.equal(wikiLanguage({}, 'pt-BR'), 'pt');
  assert.equal(wikiLanguage({}, 'de'), 'de');
  assert.equal(wikiLanguage({ wiki_language: 'evil.com/x?' }, 'de'), 'en');
  assert.equal(wikiLanguage({ wiki_language: 'a' }, 'de'), 'en');
  assert.equal(wikiLanguage({ wiki_language: 'simple' }, 'de'), 'en');
});

test('geocoder goes through window.openvoicedisplay.geocode; failures and junk → null', async () => {
  const asked = [];
  globalThis.window = { openvoicedisplay: { geocode: async (q, lang) => {
    asked.push([q, lang]);
    return { Paris: { lat: 48.8566, lon: 2.3522 }, Junk: { lat: 'x' } }[q] ?? Promise.reject(new Error('down'));
  } } };
  const geo = geocoder('en');
  assert.deepEqual(await geo('Paris'), { lat: 48.8566, lon: 2.3522 });
  assert.equal(await geo('Junk'), null);
  assert.equal(await geo('Nowhere'), null);
  assert.deepEqual(asked, [['Paris', 'en'], ['Junk', 'en'], ['Nowhere', 'en']]);
  globalThis.window = {};
  assert.equal(await geocoder('en')('Rome'), null);   /* panel not registered */
});

test('photoSrc: the card uses the image entity\'s entity_picture, re-read on every call (token rotation)', () => {
  const hass = { states: { 'image.d_photo': { state: '2026-11-05T10:00:00+00:00', attributes: { entity_picture: '/api/image_proxy/image.d_photo?token=a1' } } } };
  const a = { image: 'image.d_photo' };
  assert.equal(photoSrc(a, hass), '/api/image_proxy/image.d_photo?token=a1&v=2026-11-05T10%3A00%3A00%2B00%3A00');
  hass.states['image.d_photo'] = { state: '2026-11-05T10:00:00+00:00', attributes: { entity_picture: '/api/image_proxy/image.d_photo?token=b2' } };
  assert.match(photoSrc(a, hass), /token=b2&v=/);
  assert.equal(photoSrc({ image: 'image.gone' }, hass), '');
  assert.equal(photoSrc({}, hass), '');
});
