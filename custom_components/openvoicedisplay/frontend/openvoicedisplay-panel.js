// SPDX-License-Identifier: AGPL-3.0-only
/* openvoicedisplay panel: full-screen view host for one display. */
import {
  fill, browserId, throttle, autoPair, pairingTarget, pickDevice, DOMAIN, versionFromUrl, keepSubscribed, builtinCard, serviceData, cardsStale,
} from './lib.js';
import { t, language } from './cards/i18n.js';
import { faceFor, renderSetup, renderNotice, SETUP_STYLE } from './setup-page.js';
import { SETTINGS_STYLE } from './settings-page.js';
import { SettingsView } from './settings-view.js';
import { parseHash } from './settings-flow.js';

const VERSION = versionFromUrl(import.meta.url);
/* shipped cards (builtin:<name>) live next to the panel, under the same versioned path */
const ASSETS = new URL('./cards/', import.meta.url).href;

/* Listening overlay: dimmed, blurred screen with a white pill (icon + text) that pops in.
   Icons: Material Design Icons (Apache-2.0) comment-processing-outline and dots-horizontal. */
const OVERLAY = {
  listening: {
    text: 'panel.listening',
    icon: 'M9 22a1 1 0 0 1-1-1v-3H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-6.1l-3.7 3.71c-.2.19-.45.29-.7.29zm1-6v3.08L13.08 16H20V4H4v12zm7-5h-2V9h2zm-4 0h-2V9h2zm-4 0H7V9h2z',
  },
  processing: {
    text: 'panel.processing',
    icon: 'M16 12a2 2 0 0 1 2-2a2 2 0 0 1 2 2a2 2 0 0 1-2 2a2 2 0 0 1-2-2m-6 0a2 2 0 0 1 2-2a2 2 0 0 1 2 2a2 2 0 0 1-2 2a2 2 0 0 1-2-2m-6 0a2 2 0 0 1 2-2a2 2 0 0 1 2 2a2 2 0 0 1-2 2a2 2 0 0 1-2-2',
  },
};
const TOUCH_MS = 4000;
/* right after an HA restart the device may not be loaded yet; the server tells us when it is */
const ID_DELAY_MS = 15000;
const BACKGROUND = ASSETS + 'assets/background.jpg';
/* the integration page: where HA shows an integration's options */
const SETTINGS = `/config/integrations/integration/${DOMAIN}`;
const navigate = path => {
  history.pushState(null, '', path);
  window.dispatchEvent(new CustomEvent('location-changed'));
};
const STYLE = `
/* HA gives a custom panel a container of auto height, so the height is the window's; the width is
   the container's, which leaves out the sidebar */
:host { position: relative; height: 100vh; height: 100dvh; background: #000; overflow: hidden; display: block; }
.view { position: absolute; inset: 0; }
.view > * { width: 100%; height: 100%; display: block; }
.error { display: grid; place-items: center; color: #fff; background: #300;
         font: 400 3vw/1.4 Roboto, sans-serif; text-align: center; padding: 2vw; box-sizing: border-box; }
.id { position: absolute; inset: 0; display: grid; place-items: center; color: #fff;
      font: 300 4vw/1.4 Roboto, sans-serif; text-align: center; }
.pick { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center;
        justify-content: center; gap: 2vh; color: #fff; font: 300 4vh Roboto, sans-serif; overflow: auto; }
.pick button { font: 400 3.5vh Roboto, sans-serif; color: #fff; background: rgba(255, 255, 255, .12);
               border: 1px solid rgba(255, 255, 255, .3); border-radius: 2vh; padding: 1.5vh 4vw; min-width: 30vw; }
${SETUP_STYLE}
${SETTINGS_STYLE}
.overlay { position: absolute; inset: 0; display: none; align-items: center; justify-content: center;
           background: rgba(0, 0, 0, .7); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
           pointer-events: none; z-index: 10; }
.overlay.on { display: flex; }
.pill { box-sizing: content-box; width: 45vw; padding: 2vh 3vw; border-radius: 40vw; background: #fff;
        display: flex; align-items: center; justify-content: center; color: #000;
        font: 600 5vh Roboto, sans-serif; }
.pill.pop { animation: pop .4s ease-in-out forwards; }
.pill svg { width: 15vh; height: 15vh; margin-right: 1.5vw; fill: rgb(3, 168, 244); flex: none; }
@keyframes pop { 0%, 75% { transform: scale(.5); opacity: 0; } 100% { transform: scale(1); opacity: 1; } }
`;

/* window.loadCardHelpers only exists after HA's Lovelace panel code was loaded once; a custom
   panel opened directly (start URL of a display) has to trigger that load itself. */
async function cardHelpers() {
  if (!window.loadCardHelpers) {
    await customElements.whenDefined('partial-panel-resolver');
    const resolver = document.createElement('partial-panel-resolver');
    const routes = resolver._getRoutes([{ component_name: 'lovelace', url_path: `${DOMAIN}-cards` }]);
    await routes.routes[`${DOMAIN}-cards`].load();
  }
  return window.loadCardHelpers();
}

class OpenVoiceDisplayPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' }).innerHTML =
      `<style>${STYLE}</style><div class="view"></div>` +
      '<div class="overlay"><div class="pill"><svg viewBox="0 0 24 24"><path></path></svg><span></span></div></div>';
    this._cards = new Map();
    this._handlers = new Map();
    this._data = {};
    this._touch = throttle(() => this._hass.connection
      .sendMessagePromise({ type: `${DOMAIN}/touch`, browser_id: this._browserId })
      .catch(() => {}), TOUCH_MS);
    for (const type of ['pointerdown', 'touchstart', 'touchmove', 'wheel']) {
      this.addEventListener(type, () => { if (this._registered) this._touch(); }, { capture: true, passive: true });
    }
  }

  /* HA hands the panel its registration; the config carries the version and the source page (display/panel.py). */
  set panel(panel) {
    const { version, source_url: url } = (panel && panel.config) || {};
    this._source = url ? { version, url } : null;
  }

  set hass(hass) {
    this._hass = hass;
    for (const card of this._cards.values()) card.hass = hass;
    const current = this.shadowRoot.querySelector('.view').firstElementChild;
    if (current && !this._cards.has(current._ovdKey)) current.hass = hass;
    if (!this._subscribed && hass && hass.connection) this._subscribe();
  }

  /* --- connection ------------------------------------------------------------------------- */

  /* VERSION is the code that runs; after an update the server answers with "reload". */
  _subscribe() {
    this._subscribed = true;
    this._browserId = browserId(localStorage, DOMAIN);
    this._sub = keepSubscribed(this._hass.connection, {
      type: `${DOMAIN}/subscribe`, browser_id: this._browserId, version: VERSION,
    }, msg => this._message(msg));
  }

  connectedCallback() {
    this._onRoute = () => { if (this._route) this._route(); };
    window.addEventListener('popstate', this._onRoute);
    window.addEventListener('location-changed', this._onRoute); // HA's own links (device page) to `#settings…`
  }

  disconnectedCallback() {
    window.removeEventListener('popstate', this._onRoute);
    window.removeEventListener('location-changed', this._onRoute);
    clearTimeout(this._idTimer);
    if (this._sub) this._sub();
    this._sub = null;
    this._subscribed = false;
  }

  _message(msg) {
    switch (msg.type) {
      case 'unregistered': return this._unpaired(msg.browser_id);
      case 'registered': return this._register(msg);
      case 'navigate': return this._go(msg.view);
      case 'data': this._data[msg.view] = msg.data; return this._emit('data', msg);
      case 'mode': window[DOMAIN].mode = msg.mode; return this._emit('mode', msg);
      case 'overlay': return this._overlay(msg.state);
      case 'reload': return this._reload();
      case 'resubscribe': return this._sub && this._sub.resubscribe();
      default: return undefined;
    }
  }

  /* Not paired: `?device=` or the remembered choice pairs without a click. Otherwise the setup page
     (administrator) or a notice. A browser that is probably a display (remembered device, VACA) waits a
     grace period first: right after an HA restart its device is not loaded yet. A setup page that is
     already open is drawn again at once (a device was added). */
  async _unpaired(id) {
    clearTimeout(this._idTimer);
    this._registered = false;
    const paired = await autoPair(this._hass.connection, DOMAIN, localStorage, id, location.search);
    if (paired === true) return;
    this._taken = paired === 'taken'; // the remembered device is shown elsewhere: the notice says so, an administrator can still pick
    const display = pairingTarget(location.search, localStorage, DOMAIN) || window.ViewAssistApp;
    this._idTimer = setTimeout(() => this._showUnpaired(id), display && !this._faceShown ? ID_DELAY_MS : 0);
  }

  async _showUnpaired(id) {
    const lang = language(this._config, this._hass);
    const send = (type, data) => this._hass.connection.sendMessagePromise({ type: `${DOMAIN}/${type}`, ...(type.startsWith('setup') ? { language: lang } : {}), ...data });
    const host = this.shadowRoot.querySelector('.view');
    let rows = null;
    try {
      rows = await send('setup');
    } catch (err) { /* not an administrator */ }
    if (this._registered) return; // paired meanwhile
    if (faceFor(false, rows !== null) === 'notice') { renderNotice(host, id, lang, BACKGROUND, this._taken ? 'setup.taken' : 'setup.notice'); return; }
    const pairable = await send('pairable');
    const draw = fresh => { if (!this._registered) renderSetup(host, { rows: fresh, lang, pairable, background: BACKGROUND, settingsPath: '#settings', source: this._source }, how); };
    const how = {
      go: path => this._open(path),
      choose: async entityId => { rows = await send('setup/agent', { entity_id: entityId }); draw(rows); },
      recommended: async () => { rows = await send('setup/speech'); draw(rows); },
      voiceAgent: async () => { rows = await send('setup/voice_agent'); draw(rows); },
      display: () => this._pick(id, pairable),
    };
    const settings = this._settingsView();
    const shown = this._faceShown;
    this._faceShown = true;
    /* the address decides: `#settings…` is the settings view, anything else the setup page */
    let left = false; // the settings were open: what they changed (a device added) is read again
    this._route = () => {
      if (this._registered) return;
      const route = parseHash(location.hash);
      if (route) { left = true; settings.show(route); return; }
      settings.close();
      draw(rows);
      if (left) send('setup').then(fresh => { rows = fresh; draw(rows); }, () => {});
      left = false;
    };
    if (!(shown && parseHash(location.hash))) this._route();
  }

  /* One settings view for the life of the panel: saving reloads the entry, which asks for the face again. */
  _settingsView() {
    return this._settings || (this._settings = new SettingsView({
      hass: () => this._hass,
      host: this.shadowRoot.querySelector('.view'),
      background: BACKGROUND,
      source: () => this._source,
      backKey: () => (this._registered ? 'settings.back_display' : 'settings.back_setup'),
      exit: () => this._open(location.pathname + location.search),
      navigate: path => this._open(path),
    }));
  }

  /* On a paired browser `#settings…` opens the settings for an administrator (the link of HA's device page); leaving them
     shows the display again. Anyone else keeps the display. */
  async _routeDisplay() {
    const route = parseHash(location.hash);
    const settings = this._settingsView();
    if (!route) {
      if (!this._settingsOpen) return;
      this._settingsOpen = false;
      settings.close();
      this._go(this._target);
      return;
    }
    this._settingsOpen = true;
    const admin = await this._hass.connection.sendMessagePromise({ type: `${DOMAIN}/settings/entries` }).then(() => true, () => false);
    if (!admin) { this._settingsOpen = false; this._go(this._target); return; }
    settings.show(route);
  }

  /* An address inside the panel (`#settings…`, or the panel's own path to leave the settings), OpenVoiceDisplay's integration page
     (the settings are in the panel now), or any other path of HA. */
  _open(path) {
    const target = path === SETTINGS ? '#settings' : path;
    if (!target.startsWith('#') && target !== location.pathname + location.search) { navigate(target); return; }
    history.pushState(null, '', target.startsWith('#') ? location.pathname + location.search + target : target);
    this._route();
  }

  _pick(id, devices) {
    const lang = language(this._config, this._hass);
    const host = this.shadowRoot.querySelector('.view');
    host.innerHTML = '<div class="pick"><div></div></div>';
    host.querySelector('.pick div').textContent = t('panel.pickDevice', null, lang);
    for (const device of devices) {
      const button = document.createElement('button');
      button.textContent = device.name;
      button.addEventListener('click', () => pickDevice(this._hass.connection, DOMAIN, localStorage, id, device.entry_id)
        .catch(() => this._showId(id)));
      host.firstChild.append(button);
    }
  }

  /* Also runs after every reconnect: the existing window[DOMAIN] object is updated in place
     so cards holding a reference keep seeing live values. */
  _register(msg) {
    clearTimeout(this._idTimer);
    this._registered = true;
    this._faceShown = false;
    // a display shows only the panel: hide HA's sidebar for this browser (HA's own setting)
    if (this._hass.dockedSidebar !== 'always_hidden') {
      this.dispatchEvent(new CustomEvent('hass-dock-sidebar',
        { detail: { dock: 'always_hidden' }, bubbles: true, composed: true }));
    }
    // options changed (resubscribe): rebuild the cards with their new config
    if (cardsStale(this._config, msg.config)) this._cards.clear();
    this._config = msg.config;
    this._data = { ...msg.state.data };
    const panel = this;
    window[DOMAIN] = Object.assign(window[DOMAIN] || {}, {
      deviceId: msg.device_id,
      domain: DOMAIN,
      assets: ASSETS,
      config: msg.config,
      mode: msg.state.mode,
      view: msg.state.view,
      overlay: msg.state.overlay || 'idle',
      data: view => panel._data[view] || {},
      on(type, fn) {
        const set = panel._handlers.get(type) || new Set();
        set.add(fn);
        panel._handlers.set(type, set);
        return () => set.delete(fn);
      },
      navigate: view => panel._hass.callService(DOMAIN, 'navigate', { device_id: msg.device_id, view }),
      setMode: mode => panel._hass.callService(DOMAIN, 'set_mode', { device_id: msg.device_id, mode }),
      /* <domain>.<service>, device_id filled in when the service takes one */
      call: (service, data = {}) => panel._hass.callService(DOMAIN, service,
        serviceData(panel._hass.services, DOMAIN, service, data, msg.device_id)),
      /* place of a name for the map pattern: { lat, lon, bb } or null (integration-side cache) */
      geocode: (query, language) => panel._hass.connection.sendMessagePromise(
        { type: `${DOMAIN}/geocode`, browser_id: panel._browserId, query, ...(language ? { language } : {}) }),
      /* short forms of chip titles that do not fit: { title: { title, side } } (setting chip_titles, integration cache) */
      shortTitles: (titles, language) => panel._hass.connection.sendMessagePromise(
        { type: `${DOMAIN}/short_titles`, browser_id: panel._browserId, titles: titles.slice(0, 8), ...(language ? { language } : {}) }),
    });
    this._overlay(window[DOMAIN].overlay);
    this._emit('mode', { mode: msg.state.mode });
    for (const [view, data] of Object.entries(this._data)) this._emit('data', { view, data });
    this._go(msg.state.view);
    this._route = () => this._routeDisplay();
    if (!this._settingsOpen) this._routeDisplay();
  }

  _emit(type, msg) {
    for (const fn of this._handlers.get(type) || []) {
      try { fn(msg); } catch (err) { console.error(err); }
    }
  }

  /* --- views ------------------------------------------------------------------------------ */

  async _go(name) {
    this._target = name;
    const view = this._config && this._config.views.find(v => v.name === name);
    if (!view) return;
    window[DOMAIN].view = name;
    const card = await this._card(view);
    if (this._target !== name || this._settingsOpen) return; // a newer navigation won, or the settings are open
    const host = this.shadowRoot.querySelector('.view');
    if (host.firstElementChild !== card) host.replaceChildren(card);
    this._emit('navigate', { view: name });
  }

  /* Own cards (shipped builtin:<name>, or custom element + module) are created once per view and
     read their data via window[DOMAIN]; Lovelace cards are rebuilt when their {{…}}-filled config
     changes. A shipped card gets its view's card keys unfilled plus `_view` (its data view name). */
  async _card(view) {
    const builtin = builtinCard(view.card.type, DOMAIN, ASSETS);
    const own = builtin || (view.card.type.startsWith('custom:') && view.module);
    const config = builtin ? { ...view.card, _view: view.name } : fill(view.card, this._data[view.name] || {});
    const key = view.name + (own ? '' : JSON.stringify(config));
    if (this._cards.has(key)) return this._cards.get(key);
    if (view.module) await import(view.module); // own card, or a helper such as card-mod
    let el;
    if (builtin) {
      el = await this._builtin(builtin, config);
    } else if (own) {
      const tag = view.card.type.slice('custom:'.length);
      await customElements.whenDefined(tag);
      el = document.createElement(tag);
      el.setConfig(config);
    } else {
      const helpers = await cardHelpers();
      el = helpers.createCardElement(config);
    }
    el._ovdKey = key;
    el.hass = this._hass;
    if (own) this._cards.set(key, el);
    return el;
  }

  async _builtin(card, config) {
    try {
      if (card.error) throw new Error(card.error);
      await import(card.module);
      await customElements.whenDefined(card.tag);
      const el = document.createElement(card.tag);
      el.setConfig(config);
      return el;
    } catch (err) {
      console.error(err);
      const el = document.createElement('div');
      el.className = 'error';
      el.textContent = `${card.name}: ${err.message}`;
      return el;
    }
  }

  _showId(id) {
    const lang = language(this._config, this._hass);
    const host = this.shadowRoot.querySelector('.view');
    host.innerHTML = '<div class="id"></div>';
    host.firstChild.innerHTML = `${DOMAIN}<br>${t('panel.displayId', null, lang)}: <b></b><br>` +
      `<small>${t('panel.enterBrowserId', { domain: DOMAIN }, lang)}</small>`;
    host.querySelector('b').textContent = id;
  }

  /* --- overlay, reload --------------------------------------------------------------------- */

  _overlay(state) {
    if (window[DOMAIN]) window[DOMAIN].overlay = state;
    const box = this.shadowRoot.querySelector('.overlay');
    const pill = box.firstChild;
    const look = OVERLAY[state];
    if (!look) {
      box.classList.remove('on');
      this._overlayState = null;
      return;
    }
    if (this._overlayState === state) return; // repeated "listening" must not flicker
    this._overlayState = state;
    pill.querySelector('path').setAttribute('d', look.icon);
    pill.querySelector('span').textContent = t(look.text, null, language(this._config, this._hass));
    box.classList.add('on');
    pill.classList.remove('pop');
    void pill.offsetWidth; // restart the pop-in animation
    pill.classList.add('pop');
  }

  /* VACA's WebView ignores location.reload(); its refresh button reloads the start URL. */
  _reload() {
    const refresh = this._config && this._config.refresh;
    if (refresh) this._hass.callService('button', 'press', { entity_id: refresh });
    else location.reload();
  }
}

if (!customElements.get(`${DOMAIN}-panel`)) customElements.define(`${DOMAIN}-panel`, OpenVoiceDisplayPanel);
