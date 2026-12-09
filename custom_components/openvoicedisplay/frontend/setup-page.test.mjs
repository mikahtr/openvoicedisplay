import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { faceFor, rowView, introKey, friendly } from './setup-page.js';
import { t } from './cards/i18n.js';

const line = (text, values = {}) => ({ text: `setup.${text}`, values });
const link = (text, href) => ({ id: 'link', text: `setup.action.${text}`, href });

/* what the integration sends (display/setup_page.py), one row per state */
const ROWS = {
  missingChoose: {
    key: 'agent', state: 'missing', lines: [line('agent.unset')],
    action: { id: 'choose', text: 'setup.action.choose_agent', choices: [{ id: 'conversation.a', name: 'A' }] },
  },
  missingLink: { key: 'agent', state: 'missing', lines: [line('agent.none')], action: link('add', '/config/integrations/dashboard') },
  apiMissing: { key: 'agent', state: 'missing', lines: [line('agent.api_missing', { name: 'GPT' })], action: link('open', '/x') },
  done: { key: 'agent', state: 'done', lines: [line('agent.done', { name: 'GPT' })], action: null },
  speech: { key: 'speech', state: 'missing', lines: [line('speech.stt_missing'), line('speech.tts_missing')], action: { id: 'recommended', text: 'setup.action.recommended' } },
  noEngine: { key: 'speech', state: 'missing', lines: [line('speech.no_engine')], action: link('open', '/y') },
  devices: {
    key: 'devices', state: 'done',
    lines: [line('devices.ready', { name: 'Tablet · Kitchen' }), line('devices.offline', { name: 'Hall' }), line('devices.discovered', { name: 'Voice PE' })],
    action: link('add', '/z'),
  },
  noDevice: { key: 'devices', state: 'missing', lines: [line('devices.none')], action: link('add', '/z') },
  extras: {
    key: 'extras', state: 'optional', lines: [line('extras.weather', { weather: 'Forecast' }), line('extras.calendars', { calendars: 2 })],
    action: { id: 'choose', text: 'setup.action.change', choices: [{ id: 'weather', text: 'setup.extras.weather_page', href: '#settings/e/modules/weather' }] },
  },
  language: {
    key: 'speech', state: 'missing', lines: [line('speech.stt_language', { set_language: 'en', language: 'de' }), line('speech.no_engine', { language: 'de' })],
    action: { id: 'recommended', text: 'setup.action.recommended' },
  },
  voice: {
    key: 'voice_agent', state: 'missing', lines: [line('voice_agent.other', { name: 'GPT', current: 'Home Assistant' })],
    action: { id: 'voice_agent', text: 'setup.action.voice_agent', values: { name: 'GPT' } },
  },
  features: { key: 'features', state: 'optional', lines: [line('features.on', { names: 'Memory' }), line('features.off', { names: 'Music' })], action: link('features', '#settings/e/modules') },
  needs: { key: 'needs', state: 'missing', lines: [line('needs.line', { feature: 'Memory', text: 'No AI task.' })], action: link('fix', '#settings/e/assistant') },
};

test('face: paired shows the display, an administrator the setup page, anyone else the notice', () => {
  assert.equal(faceFor(true, true), 'display');
  assert.equal(faceFor(true, false), 'display');
  assert.equal(faceFor(false, true), 'setup');
  assert.equal(faceFor(false, false), 'notice');
});

test('every state renders in de and en without a bare key', () => {
  for (const [name, row] of Object.entries(ROWS)) {
    const de = rowView(row, 'de');
    const en = rowView(row, 'en');
    for (const view of [de, en]) {
      assert.equal(view.state, row.state, name);
      for (const text of [view.title, ...view.lines, ...(view.action ? [view.action.label] : [])]) {
        assert.ok(text && !text.startsWith('setup.'), `${name}: ${text}`);
      }
      assert.equal(view.action === null, row.action === null, name);
    }
    if (row.key !== 'needs') assert.notEqual(de.lines[0], en.lines[0], name); // its line is the feature and the setting's own text
  }
});

test('values are filled into the lines and the action keeps its target and choices', () => {
  const devices = rowView(ROWS.devices, 'en');
  assert.deepEqual(devices.lines, ['Tablet · Kitchen · ready', 'Hall · not reachable', 'Found another device: Voice PE']);
  assert.equal(devices.action.href, '/z');
  assert.deepEqual(rowView(ROWS.extras, 'de').lines, ['Wetter aus Home Assistant: Forecast. Optional.', 'Kalender aus Home Assistant: 2. Optional.']); // german-ok
  const choose = rowView(ROWS.missingChoose, 'en').action;
  assert.deepEqual([choose.id, choose.label, choose.href, choose.choices], ['choose', 'Choose AI', null, [{ id: 'conversation.a', name: 'A', href: null }]]);
});

test('a choice is named by its text key and keeps its address', () => {
  const [weather] = rowView(ROWS.extras, 'de').action.choices;
  assert.deepEqual(weather, { id: 'weather', name: 'Wetter', href: '#settings/e/modules/weather' }); // german-ok
});

test('language codes are shown as language names, in the language of the page', () => {
  assert.deepEqual(rowView(ROWS.language, 'de').lines[0], 'Die Spracherkennung ist auf Englisch eingestellt, nicht auf Deutsch.'); // german-ok
  assert.equal(rowView(ROWS.language, 'en').lines[1].includes('support German'), true);
  assert.deepEqual(friendly({ language: '!', name: 'de' }, 'en'), { language: '!', name: 'de' });
  assert.equal(friendly(undefined, 'en'), undefined);
});

test('the action label of the voice row names the AI', () => {
  assert.equal(rowView(ROWS.voice, 'de').action.label, 'GPT für Sprache nutzen'); // german-ok
  assert.equal(rowView(ROWS.voice, 'en').action.label, 'Use GPT for voice');
});

test('the intro asks for steps while a row is missing, optional rows do not count', () => {
  assert.equal(introKey([ROWS.done, ROWS.speech]), 'setup.intro_missing');
  assert.equal(introKey([ROWS.done, ROWS.extras]), 'setup.intro_done');
  assert.ok(!t('setup.intro_done', null, 'en').startsWith('setup.'));
});

test('the page code hard-codes no domain', () => {
  const source = readFileSync(new URL('./setup-page.js', import.meta.url), 'utf8');
  assert.doesNotMatch(source, /openvoicedisplay/i);
});
