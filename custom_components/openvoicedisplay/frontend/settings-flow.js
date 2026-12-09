// SPDX-License-Identifier: AGPL-3.0-only
/* Logic of the settings view of the panel: it drives Home Assistant's options flow through HA's flow API and
   turns each step into data the renderer (settings-page.js) draws. No DOM here.
   Flow step: { type: 'menu'|'form'|'create_entry'|'abort'|…, step_id, menu_options, data_schema, errors,
   description_placeholders, … } as HA serializes it. */

const FLOW = 'config/config_entries/options/flow';
const CONFIG_FLOW = 'config/config_entries/flow';
export const ADD_DEVICE = 'add-device'; // the address (`#add-device`) that adds a device with the integration's own config flow

/* --- route ------------------------------------------------------------------------------------ */

/* '#settings/<entry id>/<menu choice>/…' → { entry, path } (entry null = the overview), '#add-device' → { add: true, entry: null,
   path: [] }, else null */
export function parseHash(hash) {
  const [head, entry, ...path] = String(hash || '').replace(/^#/, '').split('/').map(decodeURIComponent);
  if (head === ADD_DEVICE) return { add: true, entry: null, path: [] };
  return head === 'settings' ? { entry: entry || null, path: path.filter(Boolean) } : null;
}

export const buildHash = (entry, path = []) =>
  '#' + ['settings', ...(entry ? [entry, ...path] : [])].map(encodeURIComponent).join('/');

/* The menu choices that lead to the step a flow answered with. `trail` = [{ menu, choice }] of the choices made.
   A saved page answers with the menu it came from: everything from that menu's own choice on is dropped. */
export function trailAfter(trail, result) {
  if (result.type !== 'menu') return trail;
  const at = trail.findIndex(item => item.menu === result.step_id);
  return at < 0 ? trail : trail.slice(0, at);
}

/* A form the flow redirected to (a page that needs another one): the menu choices that lead to it. `menus` = the options
   of every menu seen, by step id, the root first; unchanged when no seen menu offers the step. */
export function trailToStep(trail, menus, result) {
  if (result.type !== 'form') return trail;
  const ids = Object.keys(menus);
  const parent = ids.find(id => menus[id].includes(result.step_id));
  if (!parent) return trail;
  const at = trail.findIndex(item => item.choice === parent);
  if (parent !== ids[0] && at < 0) return trail;
  return [...(parent === ids[0] ? [] : trail.slice(0, at + 1)), { menu: parent, choice: result.step_id }];
}

export const menuIds = result => (Array.isArray(result.menu_options) ? result.menu_options : Object.keys(result.menu_options || {}));

/* --- texts ------------------------------------------------------------------------------------ */

const fillTemplate = (text, values) =>
  text.replace(/\{(\w+)\}/g, (match, key) => (values && values[key] != null ? String(values[key]) : match));

export const humanize = name => {
  const words = String(name).replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
};

/* Texts of one integration's flow from HA's translations (flat keys `component.<domain>.options.step…` for an options flow,
   `…config.step…` for a config flow (`kind`), `component.<domain>.selector…`), as the dialog of HA would show them. Anything
   missing falls back to the field name or the raw code, never to an empty label. */
export function localizer(resources, domain, placeholders, kind = 'options') {
  const get = path => (resources || {})[`component.${domain}.${path}`];
  const text = (...paths) => {
    const found = paths.map(get).find(value => typeof value === 'string');
    return found === undefined ? undefined : fillTemplate(found, placeholders);
  };
  const step = (id, where) => `${kind}.step.${id}.${where}`;
  const inSection = (id, section, where) => (section ? step(id, `sections.${section}.${where}`) : step(id, where));
  return {
    title: id => text(step(id, 'title')),
    description: id => text(step(id, 'description')),
    submit: id => text(step(id, 'submit')),
    sectionTitle: (id, section) => text(step(id, `sections.${section}.name`)) || humanize(section),
    sectionText: (id, section) => text(step(id, `sections.${section}.description`)),
    label: (id, section, name) => text(inSection(id, section, `data.${name}`), step(id, `data.${name}`)) || humanize(name),
    help: (id, section, name) => text(inSection(id, section, `data_description.${name}`), step(id, `data_description.${name}`)),
    menuOption: (id, option) => text(step(id, `menu_options.${option}`)),
    menuLabel: (id, option) => text(step(id, `menu_options.${option}`)) || humanize(option),
    /* A search hit { menu, fields: [[section, key]] } on `page` as "Menu › Page: Field, Field"; undefined without the page's title. */
    hit: (page, info) => {
      const title = text(step(page, 'title'));
      if (!title) return undefined;
      const menu = info.menu !== 'init' && text(step(info.menu, 'title'));
      const fields = (info.fields || []).map(([section, key]) => (key ? text(inSection(page, section, `data.${key}`)) || humanize(key) : null)).filter(Boolean);
      return [menu, title].filter(Boolean).join(' › ') + (fields.length ? `: ${fields.join(', ')}` : '');
    },
    menuText: (id, option) => text(step(id, `menu_option_descriptions.${option}`)),
    error: code => text(`${kind}.error.${code}`) || code,
    abort: reason => text(`${kind}.abort.${reason}`) || reason,
    option: (key, value, fallback) => (key && get(`selector.${key}.options.${value}`)) || fallback || String(value),
    rowField: (key, name, what) => (key && get(`selector.${key}.fields.${name}.${what}`)) || (what === 'name' ? humanize(name) : undefined),
  };
}

/* Small markup of the descriptions: `[text](url)`, `**bold**`, `` `code` ``, blank line = new paragraph, line break.
   → paragraphs of tokens { text, bold?, code?, href?, br? }; only http(s) and site-relative links are kept. */
export function inline(text) {
  const pattern = /\[([^\]]+)\]\(([^)\s]+)\)|\*\*([^*]+)\*\*|`([^`]+)`/g;
  const safe = href => /^(https?:\/\/|\/)/.test(href);
  return String(text).split(/\n\s*\n/).map(paragraph => paragraph.split('\n').flatMap((line, index) => {
    const tokens = index ? [{ br: true }] : [];
    let last = 0;
    for (const m of line.matchAll(pattern)) {
      if (m.index > last) tokens.push({ text: line.slice(last, m.index) });
      if (m[1] !== undefined) tokens.push(safe(m[2]) ? { text: m[1], href: m[2] } : { text: m[1] });
      else if (m[3] !== undefined) tokens.push({ text: m[3], bold: true });
      else tokens.push({ text: m[4], code: true });
      last = m.index + m[0].length;
    }
    if (last < line.length) tokens.push({ text: line.slice(last) });
    return tokens;
  }));
}

/* Whether the menu a form answered with means "saved": it is one the user came from (a search answers with a menu of its own). */
export const savedBy = (trail, result) => result.type === 'menu' && trail.some(item => item.menu === result.step_id);

/* The on/off state of the menu rows an options flow adds to the description placeholders of a menu (JSON), or {}. */
export function menuStates(placeholders) {
  try { return JSON.parse((placeholders || {}).states) || {}; } catch (err) { return {}; }
}

/* The search hits an options flow adds to the description placeholders of its result menu (JSON), or {}. */
export function searchHits(placeholders) {
  try { return JSON.parse((placeholders || {}).hits) || {}; } catch (err) { return {}; }
}

/* --- fields ----------------------------------------------------------------------------------- */

/* A serialized selector `{ text: {…} }` → { type, config }. */
function selectorOf(sel) {
  const [type, config] = Object.entries(sel)[0];
  return { type, config: config || {} };
}

/* Fields HA's serializer produces without a selector (plain voluptuous types) as the selector they behave like. */
function plain(field) {
  const options = field.options || [];
  switch (field.type) {
    case 'string': return { type: 'text', config: {} };
    case 'boolean': return { type: 'boolean', config: {} };
    case 'integer': return { type: 'number', config: { mode: 'box', step: 1 } };
    case 'float': return { type: 'number', config: { mode: 'box', step: 'any' } };
    case 'select': return { type: 'select', config: { options: options.map(([value, label]) => ({ value, label })) } };
    case 'multi_select': {
      const pairs = Array.isArray(options) ? options.map(o => [o, o]) : Object.entries(options);
      return { type: 'select', config: { multiple: true, options: pairs.map(([value, label]) => ({ value, label })) } };
    }
    default: return { type: 'unknown', config: { name: field.type } };
  }
}

/* data_schema (or an object selector's fields) → [{ name, required, default, suggested, type, config } |
   { name, section: true, expanded, fields, suggested }] */
export function fieldsOf(schema) {
  return (schema || []).map(item => {
    const base = { name: item.name, required: !!item.required, default: item.default, suggested: (item.description || {}).suggested_value };
    if (item.type === 'expandable') return { ...base, section: true, expanded: !!item.expanded, fields: fieldsOf(item.schema) };
    return { ...base, ...(item.selector ? selectorOf(item.selector) : plain(item)) };
  });
}

/* An object selector's `fields` map `{ name: { selector, required } }` as a schema list. */
export const rowSchema = fields =>
  Object.entries(fields || {}).map(([name, spec]) => ({ name, required: !!spec.required, selector: spec.selector }));

const initial = (field, from) => {
  if (from && from[field.name] !== undefined) return from[field.name];
  if (field.suggested !== undefined) return field.suggested;
  if (field.default !== undefined) return field.default;
  return field.type === 'boolean' ? false : undefined;
};

/* What a field shows first: the value the flow suggests, else its default (as HA's own form does). */
export function initialValue(field, from) {
  if (!field.section) return initial(field, from);
  const own = from && from[field.name] ? from[field.name] : field.suggested;
  return Object.fromEntries(field.fields.map(inner => [inner.name, initial(inner, own)]));
}

/* The step again with what was typed as the suggested values (a form HA refused: the user keeps the input). */
export function withInput(result, input) {
  const put = (schema, from) => schema.map(item => {
    if (item.type === 'expandable') return { ...item, schema: put(item.schema, (from || {})[item.name]) };
    if (!from || from[item.name] === undefined) return item;
    return { ...item, description: { ...item.description, suggested_value: from[item.name] } };
  });
  return { ...result, data_schema: put(result.data_schema || [], input) };
}

const empty = value => value === undefined || value === null || value === '' || (Number.isNaN(value));

/* The user input to send: cleared fields are left out (the flow's schema fills defaults); sections are objects. */
export function userInput(fields, values) {
  const out = {};
  for (const field of fields) {
    const value = values[field.name];
    if (field.section) out[field.name] = userInput(field.fields, value || {});
    else if (!empty(value)) out[field.name] = value;
  }
  return out;
}

/* Entities of `states` a selector config offers: its domains, device classes and include/exclude lists. */
export function entityChoices(states, config) {
  const list = value => (value === undefined ? [] : [].concat(value));
  const domains = list(config.domain);
  const classes = list(config.device_class);
  const include = list(config.include_entities);
  const exclude = list(config.exclude_entities);
  return Object.keys(states || {}).filter(id => {
    if (include.length && !include.includes(id)) return false;
    if (exclude.includes(id)) return false;
    if (domains.length && !domains.includes(id.split('.')[0])) return false;
    return !classes.length || classes.includes((states[id].attributes || {}).device_class);
  }).sort().map(id => ({ id, name: ((states[id].attributes || {}).friendly_name) || id }));
}

/* Options of a select selector as [{ value, label }]: the label of the option, else the translated one, else the friendly name of
   the entity the value is, else the value itself. */
export function selectChoices(config, loc, states) {
  const named = value => ((((states || {})[value] || {}).attributes || {}).friendly_name);
  const label = (value, given) => (given && given !== value ? given : loc.option(config.translation_key, value, named(value)));
  return (config.options || []).map(option => (typeof option === 'string'
    ? { value: option, label: label(option) }
    : { value: option.value, label: label(option.value, option.label) }));
}

export const rgbToHex = rgb => '#' + (rgb || [0, 0, 0]).map(n => Math.max(0, Math.min(255, Math.round(n))).toString(16).padStart(2, '0')).join('');
export const hexToRgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));

/* --- flow ------------------------------------------------------------------------------------- */

/* HA's translations for one integration and language: the flow texts and the selector texts. */
export async function loadTranslations(conn, domain, language) {
  const [options, config, selector] = await Promise.all(['options', 'config', 'selector'].map(category => conn.sendMessagePromise({
    type: 'frontend/get_translations', language, category, integration: [domain],
  })));
  return { ...options.resources, ...config.resources, ...selector.resources };
}

/* One flow of HA: the options flow of an entry (default) or, with `base` = CONFIG_FLOW, a config flow of an integration.
   start() returns the first step; every call returns the flow's next step. */
export class Flow {
  constructor(callApi, base = FLOW) {
    this._api = callApi;
    this._base = base;
    this._id = null;
  }

  /* `handler`: the entry id (options flow) or the domain (config flow). */
  async start(handler) {
    return this._take(await this._api('POST', this._base, { handler }));
  }

  /* Continue a flow that is already in progress (a discovered device): its current step. */
  async resume(flowId) {
    return this._take(await this._api('GET', `${this._base}/${flowId}`));
  }

  choose(next) {
    return this._send({ next_step_id: next });
  }

  submit(input) {
    return this._send(input);
  }

  async _send(body) {
    return this._take(await this._api('POST', `${this._base}/${this._id}`, body));
  }

  _take(result) {
    this._id = result.type === 'form' || result.type === 'menu' ? result.flow_id : null;
    return result;
  }

  /* End a flow that is left open (best effort: HA drops it anyway). */
  async close() {
    const id = this._id;
    this._id = null;
    if (id) await this._api('DELETE', `${this._base}/${id}`).catch(() => {});
  }
}

/* A config flow of the integration for a device: a new one, or the discovered one `flowId`. */
export async function openConfigFlow(callApi, domain, flowId = null) {
  const flow = new Flow(callApi, CONFIG_FLOW);
  const result = flowId ? await flow.resume(flowId) : await flow.start(domain);
  return { flow, result };
}

/* The devices Home Assistant discovered and nobody added yet: [{ id (flow id), name }] of the integration's flows in progress. */
export async function discoveredDevices(conn, domain) {
  const flows = await conn.sendMessagePromise({ type: 'config_entries/flow/progress' });
  return flows
    .filter(flow => flow.handler === domain && (flow.context || {}).source === 'integration_discovery')
    .map(flow => ({ id: flow.flow_id, name: ((flow.context.title_placeholders) || {}).name }))
    .filter(device => device.name);
}

/* A new flow for `entryId` that follows the menu choices of `path`; stops quietly at the step where a choice no longer fits. */
export async function openFlow(callApi, entryId, path) {
  const flow = new Flow(callApi);
  let result = await flow.start(entryId);
  const trail = [];
  const menus = {};
  for (const choice of path) {
    const options = result.type === 'menu' ? menuIds(result) : [];
    if (result.type === 'menu') menus[result.step_id] = options;
    if (!options.includes(choice)) break;
    trail.push({ menu: result.step_id, choice });
    result = await flow.choose(choice);
  }
  if (result.type === 'menu') menus[result.step_id] = menuIds(result);
  return { flow, result, trail, menus };
}
