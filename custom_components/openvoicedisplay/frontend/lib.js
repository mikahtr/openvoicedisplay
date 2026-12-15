// SPDX-License-Identifier: AGPL-3.0-only
/* Pure helpers of the openvoicedisplay panel (tested with node --test). */

const PLACEHOLDER = /\{\{\s*(\w+)\s*\}\}/g;
const isUrlKey = key => key === 'url' || key.endsWith('_url');

/* {{key}} filled from data. A URL field (`url`, `*_url`) filled from data keeps only an absolute
   http(s) URL: a `javascript:` URL in the iframe card would run with the origin of Home Assistant. */
export function fill(value, data, urlField = false) {
  if (typeof value === 'string') {
    const filled = value.replace(PLACEHOLDER, (_, k) => data[k] ?? '');
    return urlField && filled !== value && filled && !/^https?:\/\/[^\s/]/i.test(filled) ? '' : filled;
  }
  if (Array.isArray(value)) return value.map(v => fill(v, data, urlField));
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, fill(v, data, urlField || isUrlKey(k))]));
  }
  return value;
}

const COOKIE_SECONDS = 400 * 86400; // the longest a browser keeps one; renewed on every load

/* Random id kept in localStorage, with a cookie as the copy that survives a logout (Home Assistant empties localStorage
   then): an administrator pairs the display and signs it in as another user afterwards. VACA's own device uuid is not used: HA users can read it from the entity registry, and this id is the display's credential. */
export function browserId(storage, domain, doc = document) {
  const key = `${domain}_browser_id`;
  const cookie = doc.cookie.split('; ').find(part => part.startsWith(`${key}=`));
  let id = storage.getItem(key) || (cookie && cookie.slice(key.length + 1));
  if (!id) {
    const bytes = crypto.getRandomValues(new Uint8Array(16)); // 128 bits: the id works as the credential
    id = 'ovd-' + Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
  }
  storage.setItem(key, id);
  doc.cookie = `${key}=${id}; path=/${domain}; max-age=${COOKIE_SECONDS}; samesite=strict`;
  return id;
}

/* Device this browser should pair with without asking: `?device=<name or id>` of the URL (kiosk
   apps), else the choice remembered from the picker. */
export function pairingTarget(search, storage, domain) {
  return new URLSearchParams(search).get('device') || storage.getItem(`${domain}_device`) || null;
}

/* Pair with the device of pairingTarget(), never forcing. → true when paired (and remembered),
   'taken' when the device is already shown by another browser, false when there is no target or
   the server refused otherwise (the picker is shown then). */
export async function autoPair(conn, domain, storage, id, search) {
  const device = pairingTarget(search, storage, domain);
  if (!device) return false;
  try {
    await conn.sendMessagePromise({ type: `${domain}/pair`, browser_id: id, device });
  } catch (err) {
    return err && err.code === 'device_taken' ? 'taken' : false;
  }
  storage.setItem(`${domain}_device`, device);
  return true;
}

/* Picker choice: pair (taking the device over from another browser) and remember. Rejects when the server refuses. */
export async function pickDevice(conn, domain, storage, id, entryId) {
  await conn.sendMessagePromise({ type: `${domain}/pair`, browser_id: id, device: entryId, force: true });
  storage.setItem(`${domain}_device`, entryId);
}

/* At most one call per `ms`; calls in between collapse into one trailing call. */
export function throttle(fn, ms) {
  let last = 0;
  let pending = null;
  return () => {
    const now = Date.now();
    if (now - last >= ms && !pending) {
      last = now;
      fn();
      return;
    }
    if (!pending) {
      pending = setTimeout(() => { pending = null; last = Date.now(); fn(); }, Math.max(0, ms - (now - last)));
    }
  };
}

/* The panel is served under "/<domain>_static/<version>/<domain>-panel.js" (display/panel.py). */
const STATIC = /\/([a-z0-9_]+)_static\/([^/]+)\/.*$/;

/* → "<domain>": websocket types, services and the element name follow the Python DOMAIN. */
export function domainFromUrl(url) {
  const match = STATIC.exec(new URL(url).pathname);
  return match ? match[1] : '';
}

/* The domain this code is served under: the one place the frontend gets the integration name from.
   Outside a served URL (node tests, rig) it falls back to "openvoicedisplay". */
export const DOMAIN = domainFromUrl(import.meta.url) || 'openvoicedisplay';

/* → "<version>" (the code actually running). */
export function versionFromUrl(url) {
  const match = STATIC.exec(new URL(url).pathname);
  return match ? match[2] : '';
}

/* Cards shipped in ./cards/ (Python: const.BUILTIN_CARDS). */
export const BUILTIN_CARDS = ['clock', 'alarm', 'info', 'weather', 'calendar', 'music', 'visual'];

/* Card type "builtin:<name>" → { name, module, tag } (module URL below `assets`, element
   "<domain>-<name>-card"), { name, error } for an unknown name, null for any other type. */
export function builtinCard(type, domain, assets) {
  if (typeof type !== 'string' || !type.startsWith('builtin:')) return null;
  const name = type.slice('builtin:'.length);
  if (!BUILTIN_CARDS.includes(name)) return { name, error: `Unknown built-in card "${type}"` };
  const path = name === 'visual' ? 'visual/visual.js' : `${name}.js`;
  return { name, module: new URL(path, assets).href, tag: `${domain}-${name}-card` };
}

/* The panel config changed in a way the created cards cannot follow (they read their view config,
   background and language once); sources etc. are read live. */
export function cardsStale(old, config) {
  const key = c => JSON.stringify(c ? [c.views, c.background, c.language, c.locale, c.time_format] : null);
  return key(old) !== key(config);
}

/* Service data with the display's device_id added when the service has that field
   (hass.services carries the fields of services.yaml) and the caller did not set it. */
export function serviceData(services, domain, service, data, deviceId) {
  const fields = services && services[domain] && services[domain][service] && services[domain][service].fields;
  if (fields && 'device_id' in fields && !('device_id' in data)) return { device_id: deviceId, ...data };
  return { ...data };
}

/* Subscribe and stay subscribed: retry while HA has not registered the command yet (restart),
   subscribe again after every reconnect. Returns stop(); stop.resubscribe() forces a new one. */
export function keepSubscribed(conn, msg, onMessage, retryMs = 3000) {
  let unsub = null;
  let stopped = false;
  let timer = null;
  let generation = 0;

  async function attempt() {
    const gen = ++generation;
    clearTimeout(timer);
    if (unsub) {
      const old = unsub;
      unsub = null;
      try { old(); } catch (err) { /* socket may be gone */ }
    }
    try {
      const fresh = await conn.subscribeMessage(onMessage, msg);
      if (stopped || gen !== generation) { fresh(); return; }
      unsub = fresh;
    } catch (err) {
      if (!stopped && gen === generation) timer = setTimeout(attempt, retryMs);
    }
  }

  const onReady = () => { unsub = null; attempt(); }; // old subscription died with the socket
  conn.addEventListener('ready', onReady);
  attempt();
  const stop = () => {
    stopped = true;
    clearTimeout(timer);
    conn.removeEventListener('ready', onReady);
    if (unsub) unsub();
    unsub = null;
  };
  stop.resubscribe = attempt;
  return stop;
}
