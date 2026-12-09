import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

/* A tiny DOM: enough tree, events and properties for the renderers. */
class Node {
  constructor(tag) { this.tagName = String(tag).toUpperCase(); this.children = []; this.listeners = {}; this.attrs = {}; this.style = { setProperty() {} }; this.value = ''; this.checked = false; this._text = ''; this.hidden = false; this.className = ''; const own = this; this.classList = { add: c => own._cls(c, true), remove: c => own._cls(c, false), toggle: (c, on) => own._cls(c, on), contains: c => own.className.split(' ').includes(c) }; }
  _cls(c, on) { const set = new Set(this.className.split(' ').filter(Boolean)); const want = on === undefined ? !set.has(c) : on; if (want) set.add(c); else set.delete(c); this.className = [...set].join(' '); return want; }
  after(n) { n.parent = this.parent; const i = this.parent.children.indexOf(this); this.parent.children.splice(i + 1, 0, n); }
  focus() {}
  get textContent() { return this._text + this.children.map(c => c.textContent).join(''); }
  set textContent(v) { this._text = String(v); this.children = []; }
  set innerHTML(v) { this._html = v; }
  append(...nodes) { for (const n of nodes) this.children.push(typeof n === 'string' ? Object.assign(new Node('#text'), { _text: n }) : n); }
  appendChild(n) { this.append(n); return n; }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  insertBefore(n, ref) { const i = this.children.indexOf(ref); this.children.splice(i < 0 ? this.children.length : i, 0, n); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(c => c !== this); }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  fire(type) { for (const fn of this.listeners[type] || []) fn({ preventDefault() {} }); }
  matches(sel) { return sel.split(',').map(s => s.trim()).some(s => (s.startsWith('.') ? this.className.split(' ').includes(s.slice(1)) : this.tagName === s.toUpperCase())); }
  after_(n) { return n; }
  all(sel) { return this.children.flatMap(c => (c.all ? [...(c.matches(sel) ? [c] : []), ...c.all(sel)] : [])); }
  querySelector(sel) { return this.all(sel)[0] || null; }
  querySelectorAll(sel) { return this.all(sel); }
}
const wire = node => { const push = node.append.bind(node); node.append = (...ns) => { push(...ns); for (const n of ns) if (n instanceof Node) n.parent = node; }; return node; };
globalThis.document = {
  createElement: tag => wire(new Node(tag)),
  createElementNS: (ns, tag) => wire(new Node(tag)),
  createTextNode: text => Object.assign(new Node('#text'), { _text: text }),
  getElementById: () => null,
  head: { appendChild() {} },
  addEventListener() {},
};
Object.defineProperty(Node.prototype, 'options', { get() { return this.children; } });
Node.prototype.insertBefore = function (n, ref) { n.parent = this; const i = this.children.indexOf(ref); this.children.splice(i < 0 ? this.children.length : i, 0, n); };
Node.prototype.replaceChildren = function (...ns) { this.children = []; this.append(...ns); for (const n of ns) n.parent = this; };
globalThis.Intl = Intl;

const { renderSettings } = await import('./settings-page.js');
const { sourceFooter, renderSetup } = await import('./setup-page.js');
const { localizer, fieldsOf } = await import('./settings-flow.js');

const SNAPSHOT = JSON.parse(readFileSync(new URL('../../../tests/fixtures/options_snapshot.json', import.meta.url), 'utf8'));
const KEY = {
  TextSelector: 'text', SelectSelector: 'select', NumberSelector: 'number', BooleanSelector: 'boolean', EntitySelector: 'entity',
  TimeSelector: 'time', LanguageSelector: 'language', RowsSelector: 'object', ObjectSelector: 'object', ColorRGBSelector: 'color_rgb',
};

/* a snapshot selector as HA serializes it */
function serialized(selector) {
  if (!selector.type) return selector; // some rows fields are already in HA's form
  const config = { ...selector.config };
  if (config.fields) config.fields = Object.fromEntries(Object.entries(config.fields).map(([name, f]) => [name, { required: f.required, selector: serialized(f.selector) }]));
  assert.ok(KEY[selector.type], `unmapped selector type ${selector.type}`);
  return { [KEY[selector.type]]: config };
}

function schemaOf(fields) {
  return fields.filter(f => f.marker !== 'str').map(f => (f.section
    ? { type: 'expandable', name: f.key, expanded: !f.section.options.collapsed, schema: schemaOf(f.section.fields) }
    : { name: f.key, required: f.marker === 'Required', ...(f.default !== undefined ? { default: f.default } : {}), ...(f.description || {}) && { description: f.description }, selector: serialized(f.selector) }));
}

const pages = Object.entries(SNAPSHOT).flatMap(([group, set]) => Object.entries(set).filter(([, p]) => p && p.type === 'form' && p.step_id)
  .map(([, p]) => ({ group, ...p })));

const base = { lang: 'en', background: 'x.jpg', states: { 'light.a': { attributes: { friendly_name: 'Lamp' } }, 'calendar.c': { attributes: {} }, 'weather.w': { attributes: {} } } };
const draw = (result, extra = {}, how = {}) => {
  const host = document.createElement('div');
  renderSettings(host, { ...base, loc: localizer({}, 'openvoicedisplay', result.description_placeholders), result, ...extra }, how);
  return host;
};

test('every page of the options snapshot renders with a control per field and no unknown-selector hint', () => {
  const seen = new Set();
  assert.ok(pages.length > 20);
  for (const page of pages) {
    const schema = schemaOf(page.fields);
    for (const f of fieldsOf(schema)) for (const g of f.section ? f.fields : [f]) seen.add(g.type);
    const host = draw({ type: 'form', step_id: page.step_id, flow_id: 'f', data_schema: schema, errors: {} });
    const wanted = schema.reduce((n, f) => n + (f.type === 'expandable' ? f.schema.length : 1), 0);
    const inRow = n => { for (let p = n.parent; p; p = p.parent) if (p.className.includes('rowitem')) return true; return false; };
    assert.equal(host.all('.field').filter(n => !inRow(n)).length, wanted, `${page.group}/${page.step_id}`);
    assert.equal(host.all('.hint').length, 0, host.all('.hint').map(h => h.textContent).join('|') + ' ' + `${page.group}/${page.step_id}`);
    assert.equal(host.all('.primary').length, 1);
  }
  for (const type of ['text', 'select', 'number', 'boolean', 'entity', 'time', 'language', 'object']) assert.ok(seen.has(type), type);
});

const submitOf = (result, edit) => {
  let sent = null;
  const host = draw(result, {}, { submit: input => { sent = input; } });
  edit && edit(host);
  host.all('.primary')[0].fire('click');
  return sent;
};

test('values go back as typed: numbers as numbers, switches, selects, lines, entities, time, sections', () => {
  const schema = [
    { name: 'name', selector: { text: {} }, description: { suggested_value: 'Alex' } },
    { name: 'rain', selector: { number: { min: 0, max: 100, unit_of_measurement: '%' } }, default: 30 },
    { name: 'on', selector: { boolean: {} }, default: true },
    { name: 'fmt', selector: { select: { options: ['auto', '12'], translation_key: 'fmt' } }, default: 'auto' },
    { name: 'multi', selector: { select: { options: ['a', 'b'], multiple: true } }, default: ['a'] },
    { name: 'lines', selector: { text: { multiple: true } }, default: ['x', 'y'] },
    { name: 'light', selector: { entity: { domain: ['light'], multiple: false } }, default: 'light.a' },
    { name: 'lights', selector: { entity: { domain: ['light'], multiple: true } }, default: ['light.a'] },
    { name: 'lang', selector: { language: { languages: ['de', 'en'] } }, default: 'de' },
    { name: 'color', selector: { color_rgb: {} }, default: [255, 0, 0] },
    { type: 'expandable', name: 'night', expanded: false, schema: [{ name: 'start', selector: { time: {} }, default: '22:00' }] },
  ];
  const result = { type: 'form', step_id: 's', flow_id: 'f', data_schema: schema };
  assert.deepEqual(submitOf(result), {
    name: 'Alex', rain: 30, on: true, fmt: 'auto', multi: ['a'], lines: ['x', 'y'], light: 'light.a', lights: ['light.a'], lang: 'de',
    color: [255, 0, 0], night: { start: '22:00:00' },
  });
  const edited = submitOf(result, host => {
    const [name, rain] = host.all('input').filter(n => ['text', 'number'].includes(n.type));
    name.value = '';
    rain.value = '55';
    host.all('input').find(n => n.attrs.role === 'switch').checked = false;
    host.all('textarea')[0].value = 'one\n\n two ';
  });
  assert.equal(edited.name, undefined);
  assert.equal(edited.rain, 55);
  assert.equal(edited.on, false);
  assert.deepEqual(edited.lines, ['one', 'two']);
});

test('rows: a list of rows keeps its values, adds and removes', () => {
  const rows = { entity: { required: true, selector: { entity: { domain: ['calendar'] } } }, hidden: { required: false, selector: { boolean: {} } } };
  const result = {
    type: 'form', step_id: 's', flow_id: 'f',
    data_schema: [{ name: 'cal', default: [{ entity: 'calendar.c', hidden: true }], selector: { object: { multiple: true, fields: rows, label_field: 'entity', translation_key: 'calendar_rows' } } }],
  };
  assert.deepEqual(submitOf(result), { cal: [{ entity: 'calendar.c', hidden: true }] });
  assert.deepEqual(submitOf(result, host => host.all('.rowitem')[0].all('button').find(b => b.className.includes('act')).fire('click')), { cal: [] });
  assert.equal(submitOf(result, host => host.all('button').find(b => b.className.split(' ').includes('btn') && !b.className.includes('primary')).fire('click')).cal.length, 2);
});

test('an unknown selector falls back to its value as JSON with a hint and does not crash', () => {
  const result = { type: 'form', step_id: 's', flow_id: 'f', data_schema: [{ name: 'x', selector: { template: {} }, default: { a: 1 } }, { name: 'y', type: 'positive_time_period_dict' }] };
  const host = draw(result);
  assert.equal(host.all('.hint').length, 2);
  assert.ok(host.all('.hint')[0].textContent.includes('template'));
  assert.equal(host.all('textarea')[0].value, '{"a":1}');
  assert.deepEqual(submitOf(result), { x: { a: 1 } });
  assert.deepEqual(submitOf(result, h => { h.all('textarea')[0].value = 'not json'; }), { x: 'not json' });
});

test('errors: field errors next to the field, base error above, translated with fallback to the code', () => {
  const result = {
    type: 'form', step_id: 's', flow_id: 'f', errors: { url: 'invalid_url', base: 'odd_code' },
    data_schema: [{ name: 'url', selector: { text: { type: 'url' } } }, { name: 'ok', selector: { text: {} } }],
  };
  const host = draw(result, { loc: localizer({ 'component.openvoicedisplay.options.error.invalid_url': 'Not an address.' }, 'openvoicedisplay') });
  assert.deepEqual(host.all('.err').map(n => n.textContent), ['Not an address.']);
  assert.deepEqual(host.all('.banner').map(n => n.textContent), ['odd_code']);
  assert.ok(host.all('.field')[0].className.includes('invalid'));
  assert.ok(!host.all('.field')[1].className.includes('invalid'));
});

test('a section with an error in it starts open, others as the flow says', () => {
  const result = {
    type: 'form', step_id: 's', flow_id: 'f', errors: { b: 'invalid_number' },
    data_schema: [
      { type: 'expandable', name: 'one', expanded: false, schema: [{ name: 'a', selector: { text: {} } }] },
      { type: 'expandable', name: 'two', expanded: false, schema: [{ name: 'b', selector: { text: {} } }] },
      { type: 'expandable', name: 'three', expanded: true, schema: [{ name: 'c', selector: { text: {} } }] },
    ],
  };
  assert.deepEqual(draw(result).all('details').map(d => d.open), [false, true, true]);
});

test('menu: rows with title and description, dict options keep their labels, a click chooses; saved note and devices', () => {
  const chosen = [];
  const result = { type: 'menu', step_id: 'init', flow_id: 'f', menu_options: ['general', 'modules'] };
  const loc = localizer({
    'component.openvoicedisplay.options.step.init.title': 'OpenVoiceDisplay settings',
    'component.openvoicedisplay.options.step.init.menu_options.general': 'General',
    'component.openvoicedisplay.options.step.init.menu_option_descriptions.general': 'Name and city.',
  }, 'openvoicedisplay');
  const opened = [];
  const host = draw(result, { loc, saved: true, devices: [{ entry_id: 'D1', title: 'Kitchen' }] }, { choose: id => chosen.push(id), open: id => opened.push(id) });
  assert.equal(host.all('h1')[0].textContent, 'OpenVoiceDisplay settings');
  const rows = host.all('.menu');
  assert.deepEqual(rows.map(r => r.all('.title')[0].textContent), ['General', 'Modules', 'Kitchen']);
  assert.equal(rows[0].all('.line')[0].textContent, 'Name and city.');
  assert.equal(host.all('.saved')[0].textContent, 'Saved.');
  rows[1].fire('click');
  rows[2].fire('click');
  assert.deepEqual([chosen, opened], [['modules'], ['D1']]);
  const search = draw({ type: 'menu', step_id: 'search_results', menu_options: { general: 'Found: General' } });
  assert.equal(search.all('.title').find(n => n.textContent.startsWith('Found')).textContent, 'Found: General');
});

test('source line (AGPL section 13): version and link on the settings menu and the setup page, none without the config', () => {
  const source = { version: '1.2.3', url: 'https://github.com/x/y/tree/v1.2.3' };
  const menu = { type: 'menu', step_id: 'init', flow_id: 'f', menu_options: ['general'] };
  for (const [lang, link] of [['en', 'Source code (AGPL-3.0)'], ['de', 'Quellcode (AGPL-3.0)']]) {
    const host = draw(menu, { lang, source });
    const line = host.all('.source')[0];
    assert.equal(line.textContent, `OpenVoiceDisplay 1.2.3 · ${link}`);
    assert.equal(line.all('a')[0].href, source.url);
  }
  assert.equal(draw(menu).all('.source').length, 0);
  const setup = document.createElement('div');
  renderSetup(setup, { rows: [], lang: 'en', pairable: [], background: 'x.jpg', settingsPath: '#settings', source }, {});
  assert.equal(setup.all('.source')[0].all('a')[0].href, source.url);
  assert.equal(sourceFooter(null, 'en'), null);
});

test('description placeholders and markup render; abort and unsupported steps show a sentence', () => {
  const result = { type: 'form', step_id: 'general', flow_id: 'f', data_schema: [], description_placeholders: { who: 'Alex' } };
  const loc = localizer({ 'component.openvoicedisplay.options.step.general.description': 'Hello **{who}**, see [docs](https://x.y).' }, 'openvoicedisplay', { who: 'Alex' });
  const host = draw(result, { loc });
  assert.ok(host.all('b').some(n => n.textContent === 'Alex'));
  assert.equal(host.all('a')[0].href, 'https://x.y');
  assert.equal(draw({ type: 'abort', reason: 'gone' }).all('.banner')[0].textContent, 'gone');
  assert.ok(draw({ type: 'external', step_id: 'x' }).all('.banner')[0].textContent.includes('Home Assistant'));
});

test('field help renders its links, and an entity option without a label shows its friendly name', () => {
  const schema = [
    { name: 'key', required: false, selector: { text: {} } },
    { name: 'backend', required: false, default: 'auto', selector: { select: { options: ['auto', { value: 'light.a', label: 'light.a' }], translation_key: 'sb' } } },
  ];
  const loc = localizer({
    'component.openvoicedisplay.options.step.s.data_description.key': 'Get one at [Tavily](https://app.tavily.com/sign-in), then `paste` it.',
    'component.openvoicedisplay.selector.sb.options.auto': 'Automatic',
  }, 'openvoicedisplay');
  const host = draw({ type: 'form', step_id: 's', flow_id: 'f', data_schema: schema }, { loc });
  const link = host.all('a')[0];
  assert.equal(link.href, 'https://app.tavily.com/sign-in');
  assert.equal(link.target, '_blank');
  assert.ok(host.all('.help')[0].all('code').some(n => n.textContent === 'paste'));
  const options = host.all('select')[0].options.map(o => o.textContent);
  assert.ok(options.includes('Automatic') && options.includes('Lamp'));
});

test('entity picker: shows the name or a placeholder, opens a searchable list, picks and clears', () => {
  const schema = [
    { name: 'light', selector: { entity: { domain: ['light'] } }, default: 'light.a' },
    { name: 'other', selector: { entity: { domain: ['calendar'] } } },
  ];
  const result = { type: 'form', step_id: 's', flow_id: 'f', data_schema: schema };
  const states = { 'light.a': { attributes: { friendly_name: 'Lamp' } }, 'light.b': { attributes: { friendly_name: 'Desk' } }, 'calendar.c': { attributes: {} } };
  let sent = null;
  const host = draw(result, { states }, { submit: input => { sent = input; } });
  const [first, second] = host.all('.picker-btn');
  assert.equal(first.textContent, 'Lamp'); // the name, not the id
  assert.equal(second.textContent, 'Choose…');
  assert.ok(second.className.includes('empty'));
  assert.equal(host.all('.picker-pop').every(p => p.hidden), true);
  first.fire('click');
  const items = host.all('.picker-item');
  assert.deepEqual(items.map(i => i.all('span')[0] && i.all('span')[0].textContent || i.textContent), ['None', 'Lamp', 'Desk']);
  items[2].fire('click');
  assert.equal(first.textContent, 'Desk');
  second.fire('click');
  host.all('.picker-item').find(i => i.textContent.includes('calendar.c')).fire('click');
  host.all('.primary')[0].fire('click');
  assert.deepEqual(sent, { light: 'light.b', other: 'calendar.c' });
  first.fire('click');
  host.all('.picker-item')[0].fire('click'); // None clears an optional field
  host.all('.primary')[0].fire('click');
  assert.equal(sent.light, undefined);
});

test('entity picker with several entities: chips with names, add and remove', () => {
  const result = { type: 'form', step_id: 's', flow_id: 'f', data_schema: [{ name: 'lights', selector: { entity: { domain: ['light'], multiple: true } }, default: ['light.a'] }] };
  const states = { 'light.a': { attributes: { friendly_name: 'Lamp' } }, 'light.b': { attributes: { friendly_name: 'Desk' } } };
  let sent = null;
  const host = draw(result, { states }, { submit: input => { sent = input; } });
  assert.deepEqual(host.all('.chip').map(c => c.textContent), ['Lamp×']);
  host.all('.picker-btn')[0].fire('click');
  assert.deepEqual(host.all('.picker-item').map(i => i.all('span')[0].textContent), ['Desk']); // chosen ones are not offered
  host.all('.picker-item')[0].fire('click');
  assert.deepEqual(host.all('.chip').map(c => c.textContent), ['Lamp×', 'Desk×']);
  host.all('.chip')[0].all('button')[0].fire('click');
  host.all('.primary')[0].fire('click');
  assert.deepEqual(sent, { lights: ['light.b'] });
});

test('the first step shows no description; other steps do', () => {
  const loc = localizer({
    'component.openvoicedisplay.options.step.init.description': 'Open the panel.',
    'component.openvoicedisplay.options.step.general.description': 'About general.',
  }, 'openvoicedisplay');
  assert.equal(draw({ type: 'menu', step_id: 'init', menu_options: [] }, { loc }).all('.help-text').length, 0);
  assert.equal(draw({ type: 'form', step_id: 'general', data_schema: [] }, { loc }).all('.help-text')[0].textContent, 'About general.');
});

test('search results: hits are labelled by the panel in the user language, the rest keeps the flow label', () => {
  const loc = localizer({
    'component.openvoicedisplay.options.step.general.title': 'Page title',
    'component.openvoicedisplay.options.step.general.data.chip_titles': 'Field label',
    'component.openvoicedisplay.options.step.search_results.menu_options.search': 'Search anew',
  }, 'openvoicedisplay');
  const result = {
    type: 'menu', step_id: 'search_results', flow_id: 'f',
    menu_options: { general: 'General: Long titles', other: 'Server label', search: 'New search' },
    description_placeholders: { hits: JSON.stringify({ general: { menu: 'init', fields: [['', 'chip_titles']] } }) },
  };
  const titles = draw(result, { loc }).all('.menu').map(r => r.all('.title')[0].textContent);
  assert.deepEqual(titles, ['Page title: Field label', 'Server label', 'Search anew']);
});

test('a select whose value is empty always shows a name: its own empty choice, "Automatic" with a default, else "No change"', () => {
  const names = schema => {
    const host = draw({ type: 'form', step_id: 's', flow_id: 'f', data_schema: schema });
    return host.all('select')[0].children.map(o => o.textContent);
  };
  assert.deepEqual(names([{ name: 'w', selector: { select: { options: ['a', 'b'] } } }]), ['No change', 'a', 'b']);
  assert.deepEqual(names([{ name: 'w', default: '', selector: { select: { options: ['a'] } } }]), ['Automatic', 'a']);
  // the flow's own empty choice is not doubled
  assert.deepEqual(names([{ name: 'w', default: '', selector: { select: { options: [{ value: '', label: 'Automatic (flow)' }, { value: 'a', label: 'A' }] } } }]), ['Automatic (flow)', 'A']);
  assert.equal(draw({ type: 'form', step_id: 's', flow_id: 'f', data_schema: [{ name: 'w', default: '', selector: { select: { options: [{ value: '', label: 'X' }] } } }] }).all('select')[0].value, '');
});

test('time: hours and minutes in the profile clock without seconds, stored as HH:MM:SS', () => {
  const schema = [{ name: 'at', selector: { time: {} }, default: '13:05:00' }];
  const form = hour12 => draw({ type: 'form', step_id: 's', flow_id: 'f', data_schema: schema }, { hour12 });
  const h24 = form(false);
  assert.deepEqual(h24.all('select').map(s => s.value), ['13', '5']);
  assert.equal(h24.all('select')[0].children.length, 25);
  const h12 = form(true);
  assert.deepEqual(h12.all('select').map(s => s.value), ['1', '5', 'pm']);
  assert.equal(h12.all('select')[0].children.length, 13);
  const sent = (host, edit) => { let out; const h = draw({ type: 'form', step_id: 's', flow_id: 'f', data_schema: schema }, { hour12: host }, { submit: i => { out = i; } }); return { h, out: () => { h.all('.primary')[0].fire('click'); return out; }, edit }; };
  const a = sent(false); assert.deepEqual(a.out(), { at: '13:05:00' });
  const b = sent(true); assert.deepEqual(b.out(), { at: '13:05:00' });
  const c = sent(true); c.h.all('select')[0].value = '12'; c.h.all('select')[2].value = 'am'; assert.deepEqual(c.out(), { at: '00:05:00' });
  const d = sent(true); d.h.all('select')[0].value = ''; assert.deepEqual(d.out(), {});
});
