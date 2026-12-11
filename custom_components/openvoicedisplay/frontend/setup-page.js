// SPDX-License-Identifier: AGPL-3.0-only
/* Setup page of the panel: what is set up, what is missing, one next step per row.
   The rows come from the integration (`<domain>/setup`, display/setup_page.py) as data and text keys;
   rowView() translates them, renderSetup() draws them. */
import { t } from './cards/i18n.js';
import { FONT, loadFont } from './cards/base.js';

/* Which face a panel shows: a paired browser its display, an administrator the setup page, anyone
   else a notice. */
export const faceFor = (registered, admin) => (registered ? 'display' : admin ? 'setup' : 'notice');

/* Values named `…language` hold a language code: shown as the language's name (de → Deutsch), the code itself when unknown. */
export function friendly(values, lang) {
  if (!values) return values;
  const names = new Intl.DisplayNames([lang], { type: 'language' });
  const name = code => { try { return names.of(code) || code; } catch (err) { return code; } };
  return Object.fromEntries(Object.entries(values).map(([key, value]) => [key, /language$/.test(key) && typeof value === 'string' ? name(value) : value]));
}

/* A row of the integration as text: { key, state, title, lines: [string], action: {id, label, href, choices: [{id, name, href}]} | null }.
   A choice is named by `name`, else by its text key. */
export function rowView(row, lang) {
  const { action } = row;
  return {
    key: row.key,
    state: row.state,
    title: t(`setup.title.${row.key}`, null, lang),
    lines: row.lines.map(line => t(line.text, friendly(line.values, lang), lang)),
    action: action && {
      id: action.id,
      label: t(action.text, friendly(action.values, lang), lang),
      href: action.href || null,
      choices: (action.choices || []).map(choice => ({ id: choice.id, name: choice.name || t(choice.text, null, lang), href: choice.href || null })),
    },
  };
}

export const introKey = rows => (rows.some(row => row.state === 'missing') ? 'setup.intro_missing' : 'setup.intro_done');

const RING = '<circle cx="12" cy="12" r="9"></circle>';
const ICONS = {
  missing: RING,
  done: `${RING}<path d="M8 12.5l2.6 2.5L16 9.5"></path>`,
  optional: RING,
};

export const SETUP_STYLE = `
.setup { position: absolute; inset: 0; overflow: auto; box-sizing: border-box; padding: 56px 24px 72px; color: #fff;
         font-family: var(--ovd-font, Inter, sans-serif); -webkit-font-smoothing: antialiased;
         background: linear-gradient(rgba(6,10,8,.55), rgba(6,10,8,.7)), center / cover no-repeat var(--ovd-bg), #0f2416; }
.setup > div { max-width: 880px; margin: 0 auto; display: flex; flex-direction: column; gap: 28px; }
.setup h1 { margin: 0; font-size: 40px; font-weight: 600; letter-spacing: -.5px; }
.setup p { margin: 0; }
.setup .intro { display: flex; flex-direction: column; gap: 10px; padding: 0 8px; }
.setup .intro p { font-size: 19px; line-height: 1.5; color: rgba(235,235,245,.72); max-width: 640px; }
.setup section { border-radius: 28px; background: rgba(18,18,20,.72); border: 1px solid rgba(255,255,255,.15);
                 box-shadow: 0 4px 18px rgba(0,0,0,.3); padding: 8px 32px; }
.setup .row { display: flex; flex-wrap: wrap; align-items: center; gap: 16px 24px; padding: 24px 0;
              border-bottom: 1px solid rgba(255,255,255,.15); }
.setup .row:last-child { border-bottom: 0; }
.setup .row svg { align-self: flex-start; width: 28px; height: 28px; flex: none; fill: none; stroke: rgba(235,235,245,.85); stroke-width: 1.8;
                  stroke-linecap: round; stroke-linejoin: round; }
.setup .missing svg { stroke: #ff9f0a; }
.setup .optional svg { stroke: rgba(235,235,245,.4); }
.setup .text { flex: 1 1 200px; display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.setup .title { font-size: 22px; line-height: 28px; font-weight: 600; }
.setup .line { font-size: 16px; line-height: 1.45; color: rgba(235,235,245,.66); }
.setup a { color: #fff; }
.setup .act { font: inherit; font-size: 17px; font-weight: 600; min-height: 48px; box-sizing: border-box; cursor: pointer;
              display: inline-flex; align-items: center; text-decoration: none; color: #fff; background: none; border: 0; padding: 12px 6px; }
.setup .act:hover { color: rgba(235,235,245,.8); }
.setup .btn { border-radius: 999px; padding: 12px 26px; border: 1px solid rgba(255,255,255,.35); }
.setup .btn.primary { background: #fff; color: #111; border-color: #fff; }
.setup .btn.primary:hover { background: rgba(255,255,255,.85); color: #111; }
.setup .choices { flex: 1 0 100%; display: flex; flex-wrap: wrap; gap: 10px; }
.setup .choices .act { border: 1px solid rgba(255,255,255,.35); border-radius: 999px; padding: 12px 22px; }
.setup .display { padding: 24px 32px; }
.setup .display .row { padding: 0; border: 0; }
.setup .display .title { font-size: 20px; line-height: 28px; }
.setup nav { display: flex; flex-direction: column; gap: 4px; padding: 0 8px; }
.setup nav span { font-size: 15px; font-weight: 600; color: rgba(235,235,245,.6); }
.setup nav .act { font-weight: 500; padding-left: 0; }
.setup .notice { margin-top: 12vh; padding: 32px; text-align: center; font-size: 19px; line-height: 1.5; }
.setup .notice small { display: block; margin-top: 16px; font-size: 14px; color: rgba(235,235,245,.6); }
.setup .source { padding: 0 8px; font-size: 14px; color: rgba(235,235,245,.6); }
.setup .source a { color: inherit; }
`;

/* The licence line of the pages (AGPL-3.0 section 13). source = { version, url } from the panel's config; none, no line. */
export function sourceFooter(source, lang) {
  if (!source || !source.url) return null;
  const line = el('p', 'source', t('about.version', { version: source.version }, lang));
  const link = el('a', '', t('about.source', null, lang));
  link.href = source.url;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  line.append(link);
  return line;
}

export function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function icon(state) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  svg.innerHTML = ICONS[state];
  return svg;
}

function action(label, href, className, onClick) {
  const node = el(href ? 'a' : 'button', `act ${className}`.trim(), label);
  if (href) node.href = href;
  node.addEventListener('click', event => {
    if (href) event.preventDefault();
    onClick();
  });
  return node;
}

/* One row. `how` = { go(path), choose(id), recommended(), voiceAgent() }; a choice with an address opens it instead of choosing. */
function rowNode(view, primary, how, lang) {
  const row = el('div', `row ${view.state}`);
  const text = el('div', 'text');
  text.append(el('span', 'title', view.title), ...view.lines.map(line => el('span', 'line', line)));
  row.append(icon(view.state), text);
  const act = view.action;
  if (!act) return row;
  const style = view.state === 'missing' ? `btn${primary ? ' primary' : ''}` : '';
  const fail = () => text.append(el('span', 'line', t('setup.failed', null, lang)));
  let choices = null;
  const run = {
    link: () => how.go(act.href),
    choose: () => {
      if (choices) { choices.remove(); choices = null; return; }
      choices = el('div', 'choices');
      for (const choice of act.choices) {
        choices.append(action(choice.name, null, '', () => (choice.href ? how.go(choice.href) : how.choose(choice.id).catch(fail))));
      }
      row.append(choices);
    },
    recommended: () => how.recommended().catch(fail),
    voice_agent: () => how.voiceAgent().catch(fail),
  }[act.id];
  row.append(action(act.label, act.href, style, run));
  return row;
}

/* The setup page into `host`. data = { rows, lang, pairable: [devices], background, settingsPath, source } and
   how = { go(path), choose(entityId), recommended(), voiceAgent(), display() }; choose, recommended and voiceAgent
   return promises that reject on failure and leave the redraw to the caller. */
export function renderSetup(host, data, how) {
  const { rows, lang } = data;
  loadFont();
  const page = el('div', 'setup');
  page.style.setProperty('--ovd-font', `"${FONT}", Inter, sans-serif`);
  page.style.setProperty('--ovd-bg', `url("${data.background}")`);
  const body = el('div');
  const intro = el('div', 'intro');
  intro.append(el('h1', '', t('setup.heading', null, lang)), el('p', '', t(introKey(rows), null, lang)));
  const list = el('section');
  let primary = true;
  for (const row of rows) {
    const view = rowView(row, lang);
    list.append(rowNode(view, primary && view.state === 'missing', how, lang));
    if (view.state === 'missing') primary = false;
  }
  const display = el('section', 'display');
  const hint = el('div', 'row');
  const text = el('div', 'text');
  /* with a device to pick, this very browser can become its display: the text says "below" */
  const hintKey = data.pairable.length ? 'setup.display.here' : 'setup.display.text';
  text.append(el('span', 'title', t('setup.display.title', null, lang)), el('span', 'line', t(hintKey, null, lang)));
  hint.append(text);
  if (data.pairable.length) hint.append(action(t('setup.display.use', null, lang), null, '', how.display));
  display.append(hint);
  const nav = el('nav');
  nav.append(el('span', '', t('setup.settings.title', null, lang)), action(t('setup.settings.open', null, lang), data.settingsPath, '', () => how.go(data.settingsPath)));
  body.append(intro, list, display, nav);
  const footer = sourceFooter(data.source, lang);
  if (footer) body.append(footer);
  page.append(body);
  host.replaceChildren(page);
}

/* One sentence for a browser whose user may not assign it, the display id small below it. */
export function renderNotice(host, id, lang, background, key = 'setup.notice') {
  loadFont();
  const page = el('div', 'setup');
  page.style.setProperty('--ovd-font', `"${FONT}", Inter, sans-serif`);
  page.style.setProperty('--ovd-bg', `url("${background}")`);
  const box = el('section', 'notice');
  const small = el('small', '', `${t('panel.displayId', null, lang)}: ${id}`);
  box.append(el('p', '', t(key, null, lang)), small);
  const body = el('div');
  body.append(box);
  page.append(body);
  host.replaceChildren(page);
}
