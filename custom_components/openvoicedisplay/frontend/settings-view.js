// SPDX-License-Identifier: AGPL-3.0-only
/* The settings view of the panel: opens an options flow, keeps it while the user walks through it, and hands every step
   to renderSettings(). The address (`#settings/<entry>/<menu choices>`) follows the flow, so back, forward and reload work. */
import { t, language, hour12 } from './cards/i18n.js';
import { renderSettings } from './settings-page.js';
import { parseHash, buildHash, trailAfter, trailToStep, menuIds, localizer, loadTranslations, openFlow, openConfigFlow, discoveredDevices, withInput, savedBy } from './settings-flow.js';

const NEW_DEVICE = 'new'; // the choice of the add menu that starts a flow for a device nobody discovered

export class SettingsView {
  /* env = { hass(), host, background, source() ({ version, url } or null), exit(), navigate(path), backKey?() (text key of the way out) } */
  constructor(env) {
    this._env = env;
    this._flow = null;
    this._cache = new Map();
  }

  /* The language of the user's profile, as Home Assistant's own settings (the texts of the options come in it too). */
  _lang() {
    const hass = this._env.hass();
    return language({ language: hass.language }, hass);
  }

  /* Show the route { entry, path } (entry null = the household entry's menu with the list of devices). */
  async show(route, saved = false) {
    const { hass, host, background } = this._env;
    const lang = this._lang();
    this._gen = (this._gen || 0) + 1;
    const gen = this._gen;
    const base = { lang, background, states: hass().states, saved, source: this._env.source() };
    renderSettings(host, { ...base, title: t('settings.title', null, lang) }, {});
    try {
      await this._end();
      const entries = await hass().connection.sendMessagePromise({ type: `${this._domain || 'openvoicedisplay'}/settings/entries` });
      this._domain = entries.domain;
      this._adding = !!route.add;
      if (route.add) { await this._add(entries, gen); return; }
      const entry = route.entry || (entries.main && entries.main.entry_id);
      if (!entry) throw new Error('no entry');
      const opened = await openFlow((method, path, data) => hass().callApi(method, path, data), entry, route.path);
      if (gen !== this._gen) { await opened.flow.close(); return; }
      this._flow = opened.flow;
      this._entry = entry;
      this._trail = opened.trail;
      this._menus = opened.menus;
      this._step = opened.result.step_id;
      this._entries = entries;
      this._resources = await this._translations(entries.domain, hass().language);
      this._draw(opened.result, saved);
    } catch (err) {
      console.error(err);
      renderSettings(host, { ...base, title: t('settings.title', null, lang), message: t('settings.failed', null, lang), back: this._back(lang, true) }, {});
    }
  }

  /* Leave the settings: a view that is still loading is dropped, an open flow ended. */
  async close() {
    this._gen = (this._gen || 0) + 1;
    await this._end();
  }

  async _end() {
    const flow = this._flow;
    this._flow = null;
    if (flow) await flow.close();
  }

  async _translations(domain, language_) {
    const key = `${domain}/${language_}`;
    if (!this._cache.has(key)) this._cache.set(key, await loadTranslations(this._env.hass().connection, domain, language_));
    return this._cache.get(key);
  }

  _remember(result) {
    if (result.type === 'menu') this._menus = { ...this._menus, [result.step_id]: menuIds(result) };
  }

  /* Add a device with the integration's own config flow, inside the panel: devices HA discovered first (one menu), else
     the flow for a device of one's own choice. */
  async _add(entries, gen) {
    const { hass } = this._env;
    this._entry = null;
    this._trail = [];
    this._entries = entries;
    this._resources = await this._translations(entries.domain, hass().language);
    const found = await discoveredDevices(hass().connection, entries.domain);
    if (gen !== this._gen) return;
    if (!found.length) { await this._startAdd(null, gen); return; }
    const options = Object.fromEntries(found.map(device => [device.id, device.name]));
    options[NEW_DEVICE] = t('setup.devices.other', null, this._lang());
    this._step = 'add';
    this._draw({ type: 'menu', step_id: 'add', menu_options: options });
  }

  async _startAdd(flowId, gen = this._gen) {
    const { hass } = this._env;
    const opened = await openConfigFlow((method, path, data) => hass().callApi(method, path, data), this._entries.domain, flowId);
    if (gen !== this._gen) { await opened.flow.close(); return; }
    this._flow = opened.flow;
    this._step = opened.result.step_id;
    this._finished(opened.result) || this._draw(opened.result);
  }

  /* A finished device flow leaves for the page it came from; true when it did. */
  _finished(result) {
    if (!this._adding || result.type !== 'create_entry') return false;
    this._flow = null;
    this._env.exit();
    return true;
  }

  _path() { return this._trail.map(item => item.choice); }

  _go(path) {
    history.pushState(null, '', buildHash(this._entry, path));
    return this.show(parseHash(location.hash));
  }

  _back(lang, root) {
    if (this._adding) return { label: t(this._env.backKey ? this._env.backKey() : 'settings.back_setup', null, lang), go: () => this._env.exit() };
    const path = root || !this._trail ? null : this._path();
    if (path && path.length) return { label: t('settings.back', null, lang), go: () => this._go(path.slice(0, -1)) };
    if (path && this._entry !== this._entries.main?.entry_id) return { label: t('settings.back', null, lang), go: () => this._env.navigate('#settings') };
    return { label: t(this._env.backKey ? this._env.backKey() : 'settings.back_setup', null, lang), go: () => this._env.exit() };
  }

  _draw(result, saved = false, message = null) {
    this._result = result;
    const { hass, host, background } = this._env;
    const lang = this._lang();
    const loc = localizer(this._resources, this._entries.domain, result.description_placeholders, this._adding ? 'config' : 'options');
    const isRoot = !this._path().length && this._entry === this._entries.main?.entry_id;
    const how = {
      choose: id => this._choose(id),
      submit: input => this._submit(input),
      open: entry => this._env.navigate(buildHash(entry)),
      go: path => this._env.navigate(path),
    };
    renderSettings(host, {
      lang, background, loc, result, saved, message, source: this._env.source(), states: hass().states, hour12: hour12(hass()),
      title: t(this._adding ? 'setup.devices.add_title' : 'settings.title', null, lang),
      submit: this._adding ? t('setup.action.add', null, lang) : undefined,
      back: this._back(lang, false),
      devices: isRoot ? this._entries.devices : [],
    }, how);
  }

  async _choose(id) {
    if (this._adding && !this._flow) {
      try { await this._startAdd(id === NEW_DEVICE ? null : id); } catch (err) { this._failed(err); }
      return;
    }
    try {
      const result = await this._flow.choose(id);
      this._trail.push({ menu: this._step, choice: id });
      this._remember(result);
      this._step = result.step_id;
      history.pushState(null, '', buildHash(this._entry, this._path()));
      this._draw(result);
    } catch (err) {
      this._failed(err);
    }
  }

  async _submit(input) {
    try {
      const result = await this._flow.submit(input);
      if (this._finished(result)) return;
      if (result.type === 'create_entry') { history.replaceState(null, '', buildHash(this._entry)); await this.show({ entry: this._entry, path: [] }, true); return; }
      this._remember(result);
      const saved = savedBy(this._trail, result);
      const redirected = result.step_id !== this._step; // a page that needs another one leads on to it
      this._step = result.step_id;
      this._trail = redirected ? trailToStep(trailAfter(this._trail, result), this._menus, result) : trailAfter(this._trail, result);
      history.replaceState(null, '', buildHash(this._entry, this._path()));
      this._draw(result, saved);
    } catch (err) {
      const errors = err && err.status_code === 400 && err.body && err.body.errors;
      if (errors) this._draw({ ...withInput(this._result, input), errors }); // HA refused the values: shown at the fields
      else this._failed(err);
    }
  }

  _failed(err) {
    console.error(err);
    this._draw(this._result, false, t('settings.failed', null, this._lang()));
  }
}
