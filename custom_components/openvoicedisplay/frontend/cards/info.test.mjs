/* info.js pure logic. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { plain, fontSize, shrink, questionText, signature } from './info.js';
import { t, missingKeys } from './i18n.js';

test('plain strips Markdown leftovers', () => {
  assert.equal(plain('**Ja.**'), 'Ja.');
  assert.equal(plain('## Titel\nText mit `code` und __fett__'), 'Titel\nText mit code und fett'); // german-ok
  assert.equal(plain('  # eins\n### zwei  '), '# eins\nzwei');   /* only marks at the very line start go (as in the original) german-ok */
  assert.equal(plain(null), '');
  assert.equal(plain(undefined), '');
});

test('fontSize steps by word count', () => {
  assert.equal(fontSize(0), 70);
  assert.equal(fontSize(10), 70);
  assert.equal(fontSize(11), 55);
  assert.equal(fontSize(25), 55);
  assert.equal(fontSize(26), 43);
  assert.equal(fontSize(50), 43);
  assert.equal(fontSize(51), 35);
  assert.equal(fontSize(5000), 35);
});

test('shrink goes down by 4 and stops at 30', () => {
  assert.equal(shrink(70), 66);
  assert.equal(shrink(33), 30);
  assert.equal(shrink(30), 30);
});

test('questionText: data first, then STT, ignoring unknown/unavailable/empty', () => {
  assert.equal(questionText({ question: '  Wie spät?  ' }, { state: 'old' }), 'Wie spät?'); // german-ok
  assert.equal(questionText({ question: '   ' }, { state: ' Wetter morgen ' }), 'Wetter morgen'); // german-ok
  assert.equal(questionText({}, { state: 'unknown' }), '');
  assert.equal(questionText({}, { state: 'unavailable' }), '');
  assert.equal(questionText({}, { state: '' }), '');
  assert.equal(questionText({}, undefined), '');
  assert.equal(questionText({ question: 5 }, undefined), '');
  assert.equal(questionText(undefined, undefined), '');
});

test('signature differs per field', () => {
  assert.notEqual(signature('a', false, 'm'), signature('a', true, 'm'));
  assert.notEqual(signature('a', false, 'm'), signature('b', false, 'm'));
  assert.equal(signature('a', false, 'm'), signature('a', false, 'm'));
});

test('quote marks per language; i18n complete', () => {
  assert.equal(t('info.quote', { q: 'Hallo' }, 'de'), '„Hallo“');
  assert.equal(t('info.quote', { q: 'Hello' }, 'en'), '“Hello”');
  assert.deepEqual(missingKeys('info.'), []);
});
