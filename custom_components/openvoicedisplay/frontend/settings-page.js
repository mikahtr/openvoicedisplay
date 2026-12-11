// SPDX-License-Identifier: AGPL-3.0-only
/* Settings view of the panel: draws one step of an options flow (menu, form, result) in the look of the setup page.
   The step and its texts come from settings-flow.js; one control per selector type in CONTROLS, one renderer for
   menus and one for forms, no per-page code. Styles of the setup page (.setup …) are reused. */
import { t } from './cards/i18n.js';
import { FONT, loadFont } from './cards/base.js';
import { el, sourceFooter } from './setup-page.js';
import {
  fieldsOf, rowSchema, initialValue, userInput, entityChoices, selectChoices, rgbToHex, hexToRgb, inline, searchHits, menuStates,
} from './settings-flow.js';

export const SETTINGS_STYLE = `
.setup.settings { color-scheme: dark; }
.setup .back { align-self: flex-start; padding-left: 0; font-weight: 500; }
.setup .menu { width: 100%; box-sizing: border-box; font: inherit; color: inherit; text-align: left; background: none; border: 0;
               border-bottom: 1px solid rgba(255,255,255,.15); border-radius: 0; cursor: pointer; flex-wrap: nowrap; }
.setup .menu:last-child { border-bottom: 0; }
.setup .menu:hover .title { color: rgba(235,235,245,.8); }
.setup .menu svg { align-self: center; width: 22px; height: 22px; stroke: rgba(235,235,245,.5); }
.setup .field { flex-direction: column; align-items: stretch; flex-wrap: nowrap; gap: 8px; padding: 20px 0; }
.setup .field > label, .setup .switchrow .text > label { font-size: 17px; font-weight: 600; }
.setup .time { display: flex; align-items: center; gap: 8px; }
.setup .time .control { width: auto; min-width: 84px; }
.setup input[type=number]::-webkit-inner-spin-button, .setup input[type=number]::-webkit-outer-spin-button { -webkit-appearance: none; margin: 0; }
.setup input[type=number] { -moz-appearance: textfield; appearance: textfield; }
.setup .field .help { font-size: 15px; line-height: 1.45; color: rgba(235,235,245,.6); }
.setup .field .err, .setup .banner { font-size: 15px; line-height: 1.45; color: #ff9f0a; }
.setup .banner { padding: 0 8px; }
.setup .field.invalid .control { border-color: #ff9f0a; }
.setup .control { font: inherit; font-size: 17px; color: #fff; box-sizing: border-box; width: 100%; min-height: 48px; padding: 12px 14px;
                  background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.15); border-radius: 12px; }
.setup textarea.control { min-height: 96px; resize: vertical; }
.setup .control:focus-visible, .setup .switch input:focus-visible + span { outline: 2px solid rgba(255,255,255,.6); outline-offset: 1px; }
.setup .unit { display: flex; align-items: center; gap: 10px; }
.setup .unit span { color: rgba(235,235,245,.6); font-size: 16px; }
.setup input[type=color].control { padding: 4px; width: 72px; }
.setup input[type=range] { width: 100%; min-height: 32px; accent-color: #fff; }
.setup .switchrow { flex-direction: row; align-items: center; justify-content: space-between; gap: 16px; }
.setup .switchrow .text { flex: 1; }
.setup .switch { position: relative; flex: none; width: 51px; height: 31px; }
.setup .switch input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
.setup .switch span { position: absolute; inset: 0; border-radius: 999px; background: rgba(120,120,128,.4); transition: background .2s; pointer-events: none; }
.setup .switch span::after { content: ''; position: absolute; top: 2px; left: 2px; width: 27px; height: 27px; border-radius: 50%; background: #fff;
                             box-shadow: 0 2px 4px rgba(0,0,0,.3); transition: transform .2s; }
.setup .switch input:checked + span { background: #34c759; }
.setup .switch input:checked + span::after { transform: translateX(20px); }
.setup .checks { display: flex; flex-direction: column; gap: 4px; }
.setup .checks label { display: flex; align-items: center; gap: 12px; min-height: 40px; font-size: 17px; }
.setup .picker { position: relative; display: flex; flex-direction: column; gap: 10px; }
.setup .picker-btn { display: flex; align-items: center; justify-content: space-between; gap: 12px; text-align: left; cursor: pointer; }
.setup .picker-btn.empty { color: rgba(235,235,245,.5); }
.setup .picker-btn svg { width: 20px; height: 20px; flex: none; fill: none; stroke: rgba(235,235,245,.6); stroke-width: 1.8;
                         stroke-linecap: round; stroke-linejoin: round; transform: rotate(90deg); }
.setup .picker-pop { position: absolute; z-index: 5; top: 56px; left: 0; right: 0; display: flex; flex-direction: column; gap: 8px; padding: 8px;
                     background: rgb(32,32,34); border: 1px solid rgba(255,255,255,.2); border-radius: 14px; box-shadow: 0 8px 28px rgba(0,0,0,.5); }
.setup .picker-pop[hidden] { display: none; }
.setup .picker-list { max-height: 260px; overflow: auto; display: flex; flex-direction: column; }
.setup .picker-item { font: inherit; font-size: 16px; color: #fff; text-align: left; background: none; border: 0; border-radius: 10px; cursor: pointer;
                      min-height: 44px; padding: 8px 12px; display: flex; flex-direction: column; justify-content: center; }
.setup .picker-item:hover { background: rgba(255,255,255,.08); }
.setup .picker-item small { color: rgba(235,235,245,.5); font-size: 13px; }
.setup .clamp { max-height: calc(var(--lh, 1.45) * 2em); overflow: hidden; }
.setup .field .help { line-height: 1.45; }
.setup .intro .help-text { --lh: 1.5; font-size: 19px; line-height: 1.5; }
.setup .act.more { align-self: flex-start; min-height: 32px; padding: 4px 0; font-size: 15px; font-weight: 500; color: rgba(235,235,245,.8); }
.setup .chips { display: flex; flex-wrap: wrap; gap: 8px; }
.setup .chip { display: inline-flex; align-items: center; gap: 6px; padding: 6px 6px 6px 14px; border-radius: 999px; font-size: 15px;
               background: rgba(255,255,255,.1); }
.setup .chip button { font: inherit; color: inherit; background: none; border: 0; cursor: pointer; padding: 0 8px; font-size: 18px; }
.setup details { border-top: 1px solid rgba(255,255,255,.15); }
.setup details:first-child { border-top: 0; }
.setup summary { list-style: none; display: flex; align-items: center; justify-content: space-between; gap: 12px; cursor: pointer; padding: 22px 0; }
.setup summary::-webkit-details-marker { display: none; }
.setup summary svg { width: 22px; height: 22px; stroke: rgba(235,235,245,.5); transition: transform .2s; fill: none; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.setup details[open] > summary svg { transform: rotate(90deg); }
.setup details .inner { padding-bottom: 8px; }
.setup .rowitem { margin: 0 0 12px; border: 1px solid rgba(255,255,255,.15); border-radius: 16px; padding: 0 18px; }
.setup .rowitem summary { padding: 14px 0; }
.setup .rowitem .field { padding: 12px 0; border-bottom: 0; }
.setup .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; padding: 0 8px; }
.setup .saved { color: rgba(235,235,245,.85); padding: 0 8px; font-size: 17px; }
.setup .hint { font-size: 14px; color: #ff9f0a; }
.setup .devices-title { font-size: 15px; font-weight: 600; color: rgba(235,235,245,.6); padding: 0 8px; }
`;

const SVG_NS = 'http://www.w3.org/2000/svg';
const CHEVRON = '<path d="M9 5.5l6.5 6.5L9 18.5"></path>';

function chevron() {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke-width', '1.8');
  svg.innerHTML = CHEVRON;
  return svg;
}

/* Description text with its small markup as DOM; links on this site go through `go`. */
export function markup(text, go) {
  const box = el('div');
  for (const paragraph of inline(text)) {
    const p = el('p');
    for (const token of paragraph) {
      if (token.br) { p.append(el('br')); continue; }
      let node;
      if (token.href) {
        node = el('a', '', token.text);
        node.href = token.href;
        if (token.href.startsWith('/')) node.addEventListener('click', event => { event.preventDefault(); go(token.href); });
        else { node.target = '_blank'; node.rel = 'noopener'; }
      } else if (token.bold) node = el('b', '', token.text);
      else if (token.code) node = el('code', '', token.text);
      else node = document.createTextNode(token.text);
      p.append(node);
    }
    box.append(p);
  }
  return box;
}

/* --- controls ----------------------------------------------------------------------------------
   A control is (field, value, ctx) → { node, read() }. ctx = { states, lang, loc, step, go }. */

const control = (tag, type) => {
  const node = el(tag, 'control');
  if (type) node.type = type;
  return node;
};

const boolean = (field, value) => {
  const input = el('input');
  input.type = 'checkbox';
  input.setAttribute('role', 'switch');
  input.checked = !!value;
  const node = el('label', 'switch');
  node.append(input, el('span'));
  return { node, read: () => input.checked, inline: true };
};

function select(field, value, ctx) {
  const { config } = field;
  const choices = selectChoices(config, ctx.loc, ctx.states);
  if (config.multiple) {
    const chosen = new Set([].concat(value ?? []));
    const node = el('div', 'checks');
    const boxes = choices.map(choice => {
      const input = el('input');
      input.type = 'checkbox';
      input.checked = chosen.has(choice.value);
      const label = el('label');
      label.append(input, el('span', '', choice.label));
      node.append(label);
      return { input, value: choice.value };
    });
    return { node, read: () => boxes.filter(box => box.input.checked).map(box => box.value) };
  }
  if (config.custom_value) {
    const input = control('input', 'text');
    const list = el('datalist');
    list.id = `list-${field.name}-${Math.random().toString(36).slice(2, 8)}`;
    input.setAttribute('list', list.id);
    for (const choice of choices) {
      const option = el('option', '', choice.label);
      option.value = choice.value;
      list.append(option);
    }
    input.value = value ?? '';
    const node = el('div');
    node.append(input, list);
    return { node, read: () => input.value };
  }
  const node = control('select');
  // an empty choice always has a name: the flow's own, else "Automatic" for a field with a default, "No change" without;
  // none when the default is one of the choices (choosing it is the same)
  const hasDefault = field.default !== undefined && choices.some(choice => choice.value === field.default);
  if (!hasDefault && !choices.some(choice => choice.value === '') && (!field.required || !choices.some(choice => choice.value === value))) {
    const name = t(field.default !== undefined ? 'settings.automatic' : 'settings.no_change', null, ctx.lang);
    node.append(Object.assign(el('option', '', name), { value: '' }));
  }
  for (const choice of choices) node.append(Object.assign(el('option', '', choice.label), { value: choice.value }));
  node.value = value ?? '';
  return { node, read: () => node.value };
}

function number(field, value) {
  const { config } = field;
  const input = control('input', config.mode === 'slider' ? 'range' : 'number');
  if (config.min !== undefined) input.min = config.min;
  if (config.max !== undefined) input.max = config.max;
  input.step = config.step ?? 1;
  if (value !== undefined && value !== null) input.value = value;
  const read = () => (input.value === '' ? undefined : Number(input.value));
  if (!config.unit_of_measurement) return { node: input, read };
  const node = el('div', 'unit');
  node.append(input, el('span', '', config.unit_of_measurement));
  return { node, read };
}

const TEXT_TYPES = ['text', 'password', 'url', 'email', 'tel', 'search'];

function text(field, value) {
  const { config } = field;
  if (config.multiline || config.multiple) {
    const node = control('textarea');
    node.value = [].concat(value ?? []).join('\n');
    return { node, read: () => (config.multiple ? node.value.split('\n').map(s => s.trim()).filter(Boolean) : node.value) };
  }
  const node = control('input', TEXT_TYPES.includes(config.type) ? config.type : 'text');
  node.autocomplete = 'off';
  node.value = value ?? '';
  return { node, read: () => node.value };
}

const MAX_LISTED = 100;

/* Entity picker: a field with a chevron that shows the chosen entity's name; it opens a searchable list. One value, or
   several as chips (the field then adds to them). */
function entity(field, value, ctx) {
  const { config } = field;
  const choices = entityChoices(ctx.states, config);
  const nameOf = id => (choices.find(choice => choice.id === id) || { name: id }).name;
  const lang = ctx.lang;
  const chosen = config.multiple ? [...[].concat(value ?? [])] : [];
  let current = config.multiple ? null : value || '';
  const node = el('div', 'picker');
  const chips = el('div', 'chips');
  const button = el('button', 'control picker-btn');
  button.type = 'button';
  const label = el('span');
  button.append(label, chevron());
  const pop = el('div', 'picker-pop');
  pop.hidden = true;
  const search = el('input', 'control');
  search.type = 'search';
  search.placeholder = t('settings.search', null, lang);
  const list = el('div', 'picker-list');
  pop.append(search, list);

  const draw = () => {
    if (config.multiple) {
      chips.replaceChildren(...chosen.map((id, index) => {
        const chip = el('span', 'chip', nameOf(id));
        const remove = el('button', '', '×');
        remove.type = 'button';
        remove.setAttribute('aria-label', t('settings.remove', null, lang));
        remove.addEventListener('click', () => { chosen.splice(index, 1); draw(); });
        chip.append(remove);
        return chip;
      }));
      label.textContent = t('settings.choose', null, lang);
    } else {
      label.textContent = current ? nameOf(current) : t('settings.choose', null, lang);
    }
    button.classList.toggle('empty', !config.multiple && !current);
  };
  const close = () => { pop.hidden = true; };
  const pick = id => {
    if (config.multiple) { if (id && !chosen.includes(id)) chosen.push(id); } else current = id;
    close();
    draw();
  };
  const fill = () => {
    const query = search.value.trim().toLowerCase();
    const shown = choices.filter(c => !chosen.includes(c.id) && (c.name + ' ' + c.id).toLowerCase().includes(query));
    const rows = shown.slice(0, MAX_LISTED).map(c => {
      const row = el('button', 'picker-item');
      row.type = 'button';
      row.append(el('span', '', c.name), el('small', '', c.id));
      row.addEventListener('click', () => pick(c.id));
      return row;
    });
    if (!config.multiple && !field.required) {
      const none = el('button', 'picker-item', t('settings.none', null, lang));
      none.type = 'button';
      none.addEventListener('click', () => pick(''));
      rows.unshift(none);
    }
    list.replaceChildren(...rows);
  };
  button.addEventListener('click', () => {
    pop.hidden = !pop.hidden;
    if (!pop.hidden) { search.value = ''; fill(); if (search.focus) search.focus(); }
  });
  search.addEventListener('input', fill);
  // a click outside closes the list
  if (document.addEventListener) {
    document.addEventListener('pointerdown', event => { if (!pop.hidden && !(event.composedPath && event.composedPath().includes(node))) close(); });
  }
  draw();
  node.append(...(config.multiple ? [chips] : []), button, pop);
  return { node, read: () => (config.multiple ? [...chosen] : current), focus: button };
}

/* A time as hour and minute choices in the user's clock (24 h, or 12 h with AM/PM), not the browser's; the value is the
   "HH:MM:SS" the flow expects. */
function time(field, value, ctx) {
  const twelve = ctx.hour12 === undefined
    ? !!new Intl.DateTimeFormat(ctx.lang, { hour: 'numeric' }).resolvedOptions().hour12
    : ctx.hour12;
  const pad = n => String(n).padStart(2, '0');
  const [h, m] = String(value || '').split(':').map(Number);
  const choice = (list, current) => {
    const node = control('select');
    node.append(Object.assign(el('option', '', '–'), { value: '' }));
    for (const [v, label] of list) node.append(Object.assign(el('option', '', label), { value: String(v) }));
    node.value = current === undefined || Number.isNaN(current) ? '' : String(current);
    return node;
  };
  const hours = twelve ? Array.from({ length: 12 }, (_, i) => [i + 1, String(i + 1)]) : Array.from({ length: 24 }, (_, i) => [i, pad(i)]);
  const hour = choice(hours, Number.isNaN(h) || h === undefined ? undefined : twelve ? h % 12 || 12 : h);
  const minute = choice(Array.from({ length: 60 }, (_, i) => [i, pad(i)]), m);
  const node = el('div', 'time');
  node.append(hour, el('span', '', ':'), minute);
  let pm = null;
  if (twelve) {
    pm = control('select');
    for (const [v, label] of [['am', 'AM'], ['pm', 'PM']]) pm.append(Object.assign(el('option', '', label), { value: v }));
    pm.value = h >= 12 ? 'pm' : 'am';
    node.append(pm);
  }
  return {
    node,
    focus: hour,
    read: () => {
      if (hour.value === '') return undefined;
      const clock = twelve ? (Number(hour.value) % 12) + (pm.value === 'pm' ? 12 : 0) : Number(hour.value);
      return `${pad(clock)}:${pad(Number(minute.value || 0))}:00`;
    },
  };
}

function language(field, value, ctx) {
  const names = new Intl.DisplayNames([ctx.lang], { type: 'language' });
  const node = control('select');
  node.append(Object.assign(el('option', '', ''), { value: '' }));
  for (const code of field.config.languages || []) node.append(Object.assign(el('option', '', names.of(code) || code), { value: code }));
  node.value = value ?? '';
  return { node, read: () => node.value };
}

function color(field, value) {
  const node = control('input', 'color');
  node.value = rgbToHex(value);
  let touched = false;
  node.addEventListener('input', () => { touched = true; });
  return { node, read: () => (touched || value ? hexToRgb(node.value) : undefined) };
}

/* The value as JSON in a plain field (with a hint when the selector is not known); text that is not JSON stays text. */
function json(value, hint) {
  const input = control('textarea');
  input.value = value === undefined ? '' : JSON.stringify(value);
  const node = el('div');
  node.append(input);
  if (hint) node.append(el('span', 'hint', hint));
  return {
    node,
    read: () => {
      if (!input.value.trim()) return undefined;
      try { return JSON.parse(input.value); } catch (err) { return input.value; }
    },
  };
}

const unknown = (field, value, ctx) => json(value, t('settings.unknown', { type: field.config.name || field.type }, ctx.lang));

/* Lists of rows (object selector with fields) or one group; an object without fields is raw JSON. */
function object(field, value, ctx) {
  const { config } = field;
  if (!config.fields) return json(value);
  const schema = fieldsOf(rowSchema(config.fields));
  const sub = (name, what) => ctx.loc.rowField(config.translation_key, name, what);
  const group = (data, parts) => {
    const reads = schema.map(inner => {
      const made = build(inner, initialValue(inner, data), ctx, { name: sub(inner.name, 'name'), help: sub(inner.name, 'description') });
      parts.append(made.field);
      return [inner.name, made.read];
    });
    return () => userInput(schema, Object.fromEntries(reads.map(([name, read]) => [name, read()])));
  };
  if (!config.multiple) {
    const node = el('div');
    return { node, read: group(value || {}, node) };
  }
  const node = el('div');
  const rows = [];
  const add = (data, open) => {
    const details = el('details', 'rowitem');
    details.open = open;
    const title = el('span', 'title');
    const sum = el('summary');
    sum.append(title, chevron());
    const inner = el('div', 'inner');
    const read = group(data, inner);
    const remove = el('button', 'act', t('settings.remove', null, ctx.lang));
    remove.type = 'button';
    const item = { details, read };
    remove.addEventListener('click', () => { rows.splice(rows.indexOf(item), 1); details.remove(); });
    inner.append(remove);
    details.append(sum, inner);
    const heading = () => {
      const row = read();
      const label = row[config.label_field];
      const named = [].concat(label ?? []).map(id => (ctx.states && ctx.states[id] && ctx.states[id].attributes.friendly_name) || id);
      title.textContent = named.join(', ') || t('settings.new_row', null, ctx.lang);
    };
    details.addEventListener('input', heading);
    details.addEventListener('change', heading);
    heading();
    rows.push(item);
    node.insertBefore(details, addButton);
  };
  const addButton = el('button', 'act btn', t('settings.add', null, ctx.lang));
  addButton.type = 'button';
  addButton.addEventListener('click', () => add({}, true));
  node.append(addButton);
  for (const row of [].concat(value ?? [])) add(row, false);
  return { node, read: () => rows.map(row => row.read()) };
}

export const CONTROLS = {
  boolean, select, number, text, entity, time, language, color_rgb: color, object, unknown,
};

/* --- fields ------------------------------------------------------------------------------------ */

/* The help text of a field: its small markup (links) as DOM. */
function helpNode(text, ctx) {
  const node = markup(text, ctx.go);
  node.className = 'help';
  return node;
}

/* A field with its label, control, help and error. `texts` overrides name/help (row fields). */
function build(field, value, ctx, texts) {
  const made = (CONTROLS[field.type] || unknown)(field, value, ctx);
  const name = texts ? texts.name : ctx.loc.label(ctx.step, ctx.section, field.name);
  const help = texts ? texts.help : ctx.loc.help(ctx.step, ctx.section, field.name);
  const error = ctx.errors && ctx.errors[field.name];
  const row = el('div', `row field${made.inline ? ' switchrow' : ''}${error ? ' invalid' : ''}`);
  const id = `f-${field.name}-${Math.random().toString(36).slice(2, 8)}`;
  const target = made.focus || (made.node.matches && made.node.matches('input, select, textarea') ? made.node : made.node.querySelector('input, select, textarea'));
  if (target) target.id = id;
  const label = el('label', '', name);
  label.htmlFor = id;
  if (made.inline) {
    const text = el('div', 'text');
    text.append(label);
    if (help) text.append(helpNode(help, ctx));
    row.append(text, made.node);
  } else {
    row.append(label, made.node);
    if (help) row.append(helpNode(help, ctx));
  }
  if (error) row.append(el('span', 'err', ctx.loc.error(error)));
  return { field: row, read: made.read };
}

/* The fields of a form into `into`; returns read() → values by field name (sections nested). */
function buildFields(fields, ctx, into, from) {
  const reads = [];
  for (const field of fields) {
    if (field.section) {
      const details = el('details');
      details.open = field.expanded || hasError(field, ctx.errors);
      const sum = el('summary');
      const head = el('div', 'text');
      head.append(el('span', 'title', ctx.loc.sectionTitle(ctx.step, field.name)));
      const note = ctx.loc.sectionText(ctx.step, field.name);
      if (note) head.append(el('span', 'line', note));
      sum.append(head, chevron());
      const inner = el('div', 'inner');
      const read = buildFields(field.fields, { ...ctx, section: field.name }, inner, initialValue(field, from));
      details.append(sum, inner);
      into.append(details);
      reads.push([field.name, read]);
    } else {
      const made = build(field, initialValue(field, from), ctx);
      into.append(made.field);
      reads.push([field.name, made.read]);
    }
  }
  return () => Object.fromEntries(reads.map(([name, read]) => [name, read()]));
}

const hasError = (field, errors) => !!errors && field.fields.some(inner => errors[inner.name]);

/* --- pages ------------------------------------------------------------------------------------- */

function backLink(label, onClick) {
  const link = el('button', 'act back', `‹ ${label}`);
  link.type = 'button';
  link.addEventListener('click', onClick);
  return link;
}

function menuRows(view, how) {
  const { result, loc } = view;
  const options = result.menu_options;
  const ids = Array.isArray(options) ? options : Object.keys(options);
  const list = el('section');
  const hits = searchHits(result.description_placeholders);
  const states = menuStates(result.description_placeholders);
  /* a list of ids is translated; named options (search hits) are in the flow's language unless the panel can build them */
  const labelOf = id => (Array.isArray(options) ? loc.menuLabel(result.step_id, id)
    : (hits[id] && loc.hit(id, hits[id])) || loc.menuOption(result.step_id, id) || options[id]);
  for (const id of ids) {
    const row = el('button', 'row menu');
    row.type = 'button';
    const text = el('div', 'text');
    text.append(el('span', 'title', labelOf(id)));
    const help = [loc.menuText(result.step_id, id), id in states ? t(states[id] ? 'settings.on' : 'settings.off', null, view.lang) : '']
      .filter(Boolean).join(' · ');
    if (help) text.append(el('span', 'line', help));
    row.append(text, chevron());
    row.addEventListener('click', () => how.choose(id));
    list.append(row);
  }
  return list;
}

function deviceRows(view, how) {
  const list = el('section');
  for (const device of view.devices) {
    const row = el('button', 'row menu');
    row.type = 'button';
    const text = el('div', 'text');
    text.append(el('span', 'title', device.title));
    row.append(text, chevron());
    row.addEventListener('click', () => how.open(device.entry_id));
    list.append(row);
  }
  return list;
}

function heading(view, how, page) {
  const { result, loc, lang } = view;
  const intro = el('div', 'intro');
  if (view.back) intro.append(backLink(view.back.label, view.back.go));
  const title = (result && loc.title(result.step_id)) || view.title;
  intro.append(el('h1', '', title));
  /* the first step's description only points to this view; it is the view */
  const note = result && result.step_id !== 'init' && loc.description(result.step_id);
  if (note) {
    const p = markup(note, how.go);
    p.className = 'help-text';
    intro.append(p);
  }
  if (view.saved) intro.append(el('p', 'saved', t('settings.saved', null, lang)));
  page.append(intro);
}

function formPage(view, how, page) {
  const { result, loc, lang } = view;
  const schema = fieldsOf(result.data_schema);
  const errors = result.errors || {};
  if (errors.base) page.append(el('p', 'banner', loc.error(errors.base)));
  const box = el('section');
  const ctx = { states: view.states, lang, loc, step: result.step_id, errors, go: how.go, hour12: view.hour12 };
  const read = buildFields(schema, ctx, box, null);
  const actions = el('div', 'actions');
  const save = el('button', 'act btn primary', view.submit || loc.submit(result.step_id) || t('settings.save', null, lang));
  save.type = 'button';
  save.addEventListener('click', () => how.submit(userInput(schema, read())));
  /* Enter in a one-line field sends the form; no key typed here reaches Home Assistant's own shortcuts (e opens its entity search) */
  box.addEventListener('keydown', event => {
    event.stopPropagation();
    if (event.key === 'Enter' && event.target.tagName === 'INPUT' && !['checkbox', 'search'].includes(event.target.type)) {
      event.preventDefault();
      save.click();
    }
  });
  actions.append(save);
  page.append(...(schema.length ? [box] : []), actions);
}

function shell(view) {
  loadFont();
  const page = el('div', 'setup settings');
  page.style.setProperty('--ovd-font', `"${FONT}", Inter, sans-serif`);
  page.style.setProperty('--ovd-bg', `url("${view.background}")`);
  const body = el('div');
  page.append(body);
  return { page, body };
}

/* One step into `host`. view = { lang, background, loc, states, result, title, submit?, back: {label, go}, saved, devices, source } and
   how = { choose(id), submit(input), open(entryId), go(path) }. Without a result (loading, failure) only the heading and
   `view.message` show. */
export function renderSettings(host, view, how) {
  const { page, body } = shell(view);
  const { result, lang } = view;
  heading(view, how, body);
  if (view.message) body.append(el('p', 'banner', view.message));
  if (result && result.type === 'menu') body.append(menuRows(view, how));
  else if (result && result.type === 'form') formPage(view, how, body);
  else if (result && result.type === 'abort') body.append(el('p', 'banner', view.loc.abort(result.reason)));
  else if (result && result.type !== 'create_entry') body.append(el('p', 'banner', t('settings.unsupported', null, lang)));
  if (view.devices && view.devices.length) {
    body.append(el('span', 'devices-title', t('settings.devices', null, lang)), deviceRows(view, how));
  }
  const footer = sourceFooter(view.source, lang);
  if (footer) body.append(footer);
  host.replaceChildren(page);
  clampLong(host, lang);
  // the shipped font changes the line breaks once it is loaded
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => clampLong(host, lang));
}

/* Descriptions longer than two lines fold, with a toggle (measured once they are laid out). */
function clampLong(host, lang) {
  for (const node of host.querySelectorAll('.help, .help-text')) {
    if (node._measured) continue;
    node.classList.add('clamp');
    if (!(node.scrollHeight > node.clientHeight + 6)) { node.classList.remove('clamp'); continue; }
    node._measured = true;
    const toggle = el('button', 'act more', t('settings.more', null, lang));
    toggle.type = 'button';
    toggle.addEventListener('click', () => {
      toggle.textContent = t(node.classList.toggle('clamp') ? 'settings.more' : 'settings.less', null, lang);
    });
    node.after(toggle);
  }
}
