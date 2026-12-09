import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  parseHash, buildHash, trailAfter, trailToStep, localizer, inline, fieldsOf, initialValue, userInput, entityChoices, selectChoices,
  rgbToHex, hexToRgb, openFlow, Flow, rowSchema, withInput, savedBy, searchHits, openConfigFlow, discoveredDevices, loadTranslations,
} from './settings-flow.js';

test('route: hash to entry and menu choices and back', () => {
  assert.deepEqual(parseHash('#settings'), { entry: null, path: [] });
  assert.deepEqual(parseHash('#settings/E1/modules/memory'), { entry: 'E1', path: ['modules', 'memory'] });
  assert.equal(parseHash('#other'), null);
  assert.equal(parseHash(''), null);
  assert.equal(buildHash('E1', ['modules', 'a b']), '#settings/E1/modules/a%20b');
  assert.deepEqual(parseHash(buildHash('E1', ['a b'])), { entry: 'E1', path: ['a b'] });
  assert.equal(buildHash(null), '#settings');
});

test('trail: a saved page answers with its menu and drops its own choice', () => {
  const trail = [{ menu: 'init', choice: 'modules' }, { menu: 'modules', choice: 'memory' }];
  assert.deepEqual(trailAfter(trail, { type: 'menu', step_id: 'modules' }), [trail[0]]);
  assert.deepEqual(trailAfter(trail, { type: 'menu', step_id: 'init' }), []);
  assert.deepEqual(trailAfter(trail, { type: 'form', step_id: 'memory' }), trail);
  assert.deepEqual(trailAfter(trail, { type: 'menu', step_id: 'search_results' }), trail);
});

const RES = {
  'component.openvoicedisplay.options.step.general.title': 'General',
  'component.openvoicedisplay.options.step.general.description': 'Name {user_name} and {missing}.',
  'component.openvoicedisplay.options.step.general.data.user_name': 'Your name',
  'component.openvoicedisplay.options.step.general.data_description.user_name': 'Shown on the display.',
  'component.openvoicedisplay.options.step.device.sections.night.name': 'Night mode',
  'component.openvoicedisplay.options.step.device.sections.night.data.night_lux': 'Dark at up to',
  'component.openvoicedisplay.options.step.init.menu_options.general': 'General',
  'component.openvoicedisplay.options.error.invalid_url': 'Not an address.',
  'component.openvoicedisplay.selector.time_format.options.auto': 'Automatic',
  'component.openvoicedisplay.selector.rows.fields.entity.name': 'Calendar',
};

test('texts come from HA translations with placeholders and fall back to names and codes', () => {
  const loc = localizer(RES, 'openvoicedisplay', { user_name: 'Alex' });
  assert.equal(loc.title('general'), 'General');
  assert.equal(loc.description('general'), 'Name Alex and {missing}.');
  assert.equal(loc.label('general', null, 'user_name'), 'Your name');
  assert.equal(loc.help('general', null, 'user_name'), 'Shown on the display.');
  assert.equal(loc.label('device', 'night', 'night_lux'), 'Dark at up to');
  assert.equal(loc.sectionTitle('device', 'night'), 'Night mode');
  assert.equal(loc.menuLabel('init', 'general'), 'General');
  assert.equal(loc.error('invalid_url'), 'Not an address.');
  assert.equal(loc.option('time_format', 'auto'), 'Automatic');
  assert.equal(loc.rowField('rows', 'entity', 'name'), 'Calendar');
  // fallbacks
  assert.equal(loc.label('general', null, 'search_city'), 'Search city');
  assert.equal(loc.title('nothing'), undefined);
  assert.equal(loc.error('weird_code'), 'weird_code');
  assert.equal(loc.option('time_format', '12'), '12');
  assert.equal(loc.sectionTitle('device', 'other_part'), 'Other part');
  assert.equal(localizer(undefined, 'openvoicedisplay').label('s', null, 'x'), 'X');
});

test('markup keeps bold, code and safe links only and never produces HTML', () => {
  const [p] = inline('Open [the page](/config/x) or [web](https://a.b) or [bad](javascript:alert(1)) **now** `x<b>`');
  assert.deepEqual(p.filter(t => t.href).map(t => t.href), ['/config/x', 'https://a.b']);
  assert.ok(p.some(t => t.bold && t.text === 'now'));
  assert.ok(p.some(t => t.code && t.text === 'x<b>'));
  assert.ok(p.some(t => t.text === 'bad' && !t.href));
  assert.equal(inline('a\n\nb').length, 2);
  assert.deepEqual(inline('a\nb')[0].map(t => t.br || t.text), ['a', true, 'b']);
});

const SCHEMA = [
  { selector: { text: { multiline: false } }, name: 'user_name', required: false, optional: true, description: { suggested_value: 'Alex' } },
  { selector: { number: { min: 0, max: 100, unit_of_measurement: '%' } }, name: 'rain', required: false, default: 30 },
  { selector: { boolean: {} }, name: 'expert', default: false },
  { selector: { boolean: {} }, name: 'plain' },
  { type: 'expandable', name: 'night', expanded: false, schema: [
    { selector: { time: {} }, name: 'start', default: '22:00:00' },
    { selector: { text: {} }, name: 'view' },
  ] },
  { type: 'string', name: 'raw' },
  { type: 'select', name: 'pick', options: [['a', 'A'], ['b', 'B']] },
  { type: 'whatever', name: 'odd' },
];

test('fields: suggested value beats default, booleans start false, sections nest, plain types map to selectors', () => {
  const fields = fieldsOf(SCHEMA);
  assert.deepEqual(fields.map(f => f.type || 'section'), ['text', 'number', 'boolean', 'boolean', 'section', 'text', 'select', 'unknown']);
  const values = Object.fromEntries(fields.map(f => [f.name, initialValue(f, null)]));
  assert.deepEqual(values, {
    user_name: 'Alex', rain: 30, expert: false, plain: false, night: { start: '22:00:00', view: undefined },
    raw: undefined, pick: undefined, odd: undefined,
  });
  assert.equal(initialValue(fields[4], { night: { view: 'v' } }).view, 'v');
  assert.deepEqual(fields[6].config.options, [{ value: 'a', label: 'A' }, { value: 'b', label: 'B' }]);
});

test('user input leaves cleared fields out and keeps sections as objects', () => {
  const fields = fieldsOf(SCHEMA);
  const input = userInput(fields, { user_name: '', rain: 12, expert: true, plain: false, night: { start: '21:00:00', view: '' }, raw: undefined, odd: NaN });
  assert.deepEqual(input, { rain: 12, expert: true, plain: false, night: { start: '21:00:00' } });
});

test('entity choices follow domain, device class and include/exclude lists', () => {
  const states = {
    'light.a': { attributes: { friendly_name: 'Lamp' } },
    'light.b': { attributes: {} },
    'sensor.t': { attributes: { device_class: 'temperature' } },
    'sensor.h': { attributes: { device_class: 'humidity' } },
  };
  assert.deepEqual(entityChoices(states, { domain: 'light' }), [{ id: 'light.a', name: 'Lamp' }, { id: 'light.b', name: 'light.b' }]);
  assert.deepEqual(entityChoices(states, { domain: ['sensor'], device_class: 'humidity' }).map(c => c.id), ['sensor.h']);
  assert.deepEqual(entityChoices(states, { exclude_entities: ['light.a', 'sensor.t'] }).map(c => c.id), ['light.b', 'sensor.h']);
  assert.deepEqual(entityChoices(states, { include_entities: ['light.b'] }).map(c => c.id), ['light.b']);
  assert.deepEqual(entityChoices(undefined, {}), []);
});

test('select choices: strings are translated, objects keep their label', () => {
  const loc = localizer(RES, 'openvoicedisplay');
  assert.deepEqual(selectChoices({ options: ['auto', '12'], translation_key: 'time_format' }, loc), [{ value: 'auto', label: 'Automatic' }, { value: '12', label: '12' }]);
  assert.deepEqual(selectChoices({ options: [{ value: 'x', label: 'X' }] }, loc), [{ value: 'x', label: 'X' }]);
});

test('select choices: an entity without a label shows its friendly name, a given label wins', () => {
  const loc = localizer(RES, 'openvoicedisplay');
  const states = { 'stt.cloud': { attributes: { friendly_name: 'Cloud speech' } }, 'stt.plain': { attributes: {} } };
  const options = [{ value: 'auto' }, { value: 'stt.cloud', label: 'stt.cloud' }, { value: 'stt.plain', label: 'stt.plain' }, { value: 'x', label: 'Own' }];
  assert.deepEqual(selectChoices({ options, translation_key: 'time_format' }, loc, states).map(c => c.label), ['Automatic', 'Cloud speech', 'stt.plain', 'Own']);
  assert.deepEqual(selectChoices({ options: ['stt.cloud', 'stt.gone'] }, loc, states).map(c => c.label), ['Cloud speech', 'stt.gone']);
});

test('colour and row schema', () => {
  assert.equal(rgbToHex([255, 0, 16]), '#ff0010');
  assert.deepEqual(hexToRgb('#ff0010'), [255, 0, 16]);
  assert.deepEqual(rowSchema({ a: { selector: { text: {} }, required: true } }), [{ name: 'a', required: true, selector: { text: {} } }]);
});

function fakeApi(menus) {
  const calls = [];
  const api = async (method, path, body) => {
    calls.push([method, path, body]);
    if (method === 'DELETE') return {};
    if (path.endsWith('/flow')) return menus.init;
    return menus[body.next_step_id] || { type: 'form', flow_id: 'F2', step_id: body.next_step_id };
  };
  return { api, calls };
}

const MENUS = {
  init: { type: 'menu', flow_id: 'F1', step_id: 'init', menu_options: ['general', 'modules'] },
  modules: { type: 'menu', flow_id: 'F1', step_id: 'modules', menu_options: { memory: 'Memory' } },
};

test('a page that leads on to another one moves the address to it', () => {
  const menus = { init: ['search', 'assistant', 'modules'], modules: ['good_night', 'calendars'] };
  const trail = [{ menu: 'init', choice: 'modules' }, { menu: 'modules', choice: 'good_night' }];
  assert.deepEqual(trailToStep(trail, menus, { type: 'form', step_id: 'assistant' }), [{ menu: 'init', choice: 'assistant' }]);
  assert.deepEqual(trailToStep(trail, menus, { type: 'form', step_id: 'calendars' }), [{ menu: 'init', choice: 'modules' }, { menu: 'modules', choice: 'calendars' }]);
  assert.equal(trailToStep(trail, menus, { type: 'form', step_id: 'unknown' }), trail);
  assert.equal(trailToStep(trail, menus, { type: 'menu', step_id: 'assistant' }), trail);
});

test('flow: opens with the entry, replays the menu path, stops where a choice no longer fits', async () => {
  const { api, calls } = fakeApi(MENUS);
  const opened = await openFlow(api, 'E1', ['modules', 'memory']);
  assert.equal(opened.result.step_id, 'memory');
  assert.deepEqual(opened.trail, [{ menu: 'init', choice: 'modules' }, { menu: 'modules', choice: 'memory' }]);
  assert.deepEqual(calls[0], ['POST', 'config/config_entries/options/flow', { handler: 'E1' }]);
  assert.deepEqual(calls[1], ['POST', 'config/config_entries/options/flow/F1', { next_step_id: 'modules' }]);
  const stale = await openFlow(api, 'E1', ['gone', 'modules']);
  assert.equal(stale.result.step_id, 'init');
  assert.deepEqual(stale.trail, []);
});

test('route: #add-device is its own address', () => {
  assert.deepEqual(parseHash('#add-device'), { add: true, entry: null, path: [] });
});

test('a config flow uses the config flow API: a new one by domain, a discovered one is continued by its id', async () => {
  const calls = [];
  const api = async (...call) => { calls.push(call); return { type: 'form', flow_id: 'C1', step_id: 'satellite' }; };
  const fresh = await openConfigFlow(api, 'openvoicedisplay');
  assert.deepEqual(calls[0], ['POST', 'config/config_entries/flow', { handler: 'openvoicedisplay' }]);
  assert.equal(fresh.result.step_id, 'satellite');
  await fresh.flow.submit({ satellite: 'assist_satellite.x' });
  assert.deepEqual(calls.at(-1), ['POST', 'config/config_entries/flow/C1', { satellite: 'assist_satellite.x' }]);
  await openConfigFlow(api, 'openvoicedisplay', 'D7');
  assert.deepEqual(calls.at(-1), ['GET', 'config/config_entries/flow/D7']);
  await fresh.flow.close();
  assert.deepEqual(calls.at(-1).slice(0, 2), ['DELETE', 'config/config_entries/flow/C1']);
});

test('discovered devices: the integration\'s own discovery flows with a name, nothing else', async () => {
  const flows = [
    { handler: 'openvoicedisplay', flow_id: 'a', context: { source: 'integration_discovery', title_placeholders: { name: 'Voice PE' } } },
    { handler: 'openvoicedisplay', flow_id: 'b', context: { source: 'user' } },
    { handler: 'openvoicedisplay', flow_id: 'c', context: { source: 'integration_discovery' } },
    { handler: 'other', flow_id: 'd', context: { source: 'integration_discovery', title_placeholders: { name: 'Other' } } },
  ];
  const conn = { sendMessagePromise: async msg => { assert.equal(msg.type, 'config_entries/flow/progress'); return flows; } };
  assert.deepEqual(await discoveredDevices(conn, 'openvoicedisplay'), [{ id: 'a', name: 'Voice PE' }]);
});

test('texts of a config flow come from the config part of the translations', () => {
  const RES = {
    'component.openvoicedisplay.config.step.satellite.title': 'Add satellite',
    'component.openvoicedisplay.config.abort.already_configured': 'Already added.',
    'component.openvoicedisplay.options.step.satellite.title': 'wrong',
  };
  const loc = localizer(RES, 'openvoicedisplay', null, 'config');
  assert.equal(loc.title('satellite'), 'Add satellite');
  assert.equal(loc.abort('already_configured'), 'Already added.');
  assert.equal(localizer(RES, 'openvoicedisplay').title('satellite'), 'wrong');
});

test('translations of the flows: options, config and selectors in one table', async () => {
  const conn = { sendMessagePromise: async msg => ({ resources: { [`k.${msg.category}`]: 1 } }) };
  assert.deepEqual(await loadTranslations(conn, 'openvoicedisplay', 'de'), { 'k.options': 1, 'k.config': 1, 'k.selector': 1 });
});

test('flow: a form is submitted on its id, a finished flow is not closed, an open one is', async () => {
  const { api, calls } = fakeApi(MENUS);
  const flow = new Flow(api);
  await flow.start('E1');
  await flow.choose('general');
  await flow.submit({ a: 1 });
  assert.deepEqual(calls.at(-1), ['POST', 'config/config_entries/options/flow/F2', { a: 1 }]);
  await flow.close();
  assert.deepEqual(calls.at(-1), ['DELETE', 'config/config_entries/options/flow/F2', undefined]);
  const before = calls.length;
  await flow.close();
  assert.equal(calls.length, before);
});

test('a refused form comes back with the typed values as suggestions, sections included', () => {
  const result = { type: 'form', step_id: 'g', data_schema: SCHEMA };
  const again = withInput(result, { rain: 9999, user_name: 'Bo', night: { start: '01:00:00' } });
  const fields = fieldsOf(again.data_schema);
  assert.equal(initialValue(fields[1], null), 9999);
  assert.equal(initialValue(fields[0], null), 'Bo');
  assert.equal(initialValue(fields[4], null).start, '01:00:00');
  assert.equal(initialValue(fields[2], null), false); // untouched fields keep their default
  assert.equal(result.data_schema[1].description, undefined); // the original is not changed
});

test('saved means a menu the user came from; a search answers with a menu of its own', () => {
  const trail = [{ menu: 'init', choice: 'modules' }, { menu: 'modules', choice: 'memory' }];
  assert.equal(savedBy(trail, { type: 'menu', step_id: 'modules' }), true);
  assert.equal(savedBy([{ menu: 'init', choice: 'search' }], { type: 'menu', step_id: 'search_results' }), false);
  assert.equal(savedBy(trail, { type: 'form', step_id: 'memory' }), false);
});

test('search hits are labelled from the translations: menu, page and field titles in the user language', () => {
  const loc = localizer({
    'component.openvoicedisplay.options.step.modules.title': 'Modules',
    'component.openvoicedisplay.options.step.memory.title': 'Memory',
    'component.openvoicedisplay.options.step.memory.data.embed': 'Embeddings from',
    'component.openvoicedisplay.options.step.memory.sections.prompt_texts.data.prompt': 'Prompt',
    'component.openvoicedisplay.options.step.general.title': 'General',
  }, 'openvoicedisplay');
  assert.equal(loc.hit('memory', { menu: 'modules', fields: [['', 'embed'], ['prompt_texts', 'prompt']] }), 'Modules › Memory: Embeddings from, Prompt');
  assert.equal(loc.hit('general', { menu: 'init', fields: [['', 'other_field']] }), 'General: Other field');
  assert.equal(loc.hit('general', { menu: 'init', fields: [] }), 'General');
  assert.equal(loc.hit('unknown_page', { menu: 'init', fields: [] }), undefined);
  assert.deepEqual(searchHits({ hits: '{"a":{"menu":"init","fields":[]}}' }), { a: { menu: 'init', fields: [] } });
  assert.deepEqual(searchHits({ hits: 'not json' }), {});
  assert.deepEqual(searchHits(null), {});
});
