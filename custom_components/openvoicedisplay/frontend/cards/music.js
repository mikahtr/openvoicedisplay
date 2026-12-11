// SPDX-License-Identifier: AGPL-3.0-only
/* openvoicedisplay music card (view `music`): what is playing through Music Assistant, with controls and speaker groups.
   Speakers = attribute `speakers` of the speakers sensor (sources().speakers: media players released for the assistant).
   The shown player is the one the assistant's music tool picks: playing, then paused, then the queue of an Alexa-style player (it reports
   pause as idle with a title), then this display's own player (device option `music_player`).
   Pure helpers are exported and tested in music.test.mjs. */
import { DOMAIN } from '../lib.js';
import * as B from './base.js';

const { esc, t, language, tokens } = B;


/* ---------- pure logic ---------- */

/**
 * Player to show: first speaker with an active queue that is playing, else paused, else idle with a title (the leader
 * of its group); else the display's own player if it exists; else null.
 * @param {Object<string, {state: string, attributes: Object}>} states hass.states
 * @param {{id: string}[]} speakers
 * @param {string} [own] device option `music_player`
 * @returns {string|null}
 */
export function pickPlayer(states, speakers, own) {
  const st = id => states[id];
  const leader = id => ((st(id).attributes.group_members || [])[0]) || id;
  for (const test of [s => s.state === 'playing', s => s.state === 'paused', s => s.state === 'idle' && s.attributes.media_title]) {
    const found = (speakers || []).find(l => st(l.id) && st(l.id).attributes.active_queue && test(st(l.id)));
    if (found) return leader(found.id);
  }
  return own && st(own) ? own : null;
}

/** Group members of a player (itself when ungrouped); [] for an unknown player. */
export function groupOf(states, id) {
  const s = id && states[id];
  return s ? ((s.attributes.group_members || []).length ? s.attributes.group_members : [id]) : [];
}

/** Radio stream (Music Assistant media id `…://radio/…`). */
/**
 * Speakers in the area of the display first (area of the media player entity, else of its device), the rest in the
 * configured order.
 * @param {{id: string}[]} speakers
 * @param {{entities?: Object, devices?: Object}} hass
 * @param {string} [deviceId] device of the display (window[DOMAIN].deviceId)
 * @returns {{id: string}[]}
 */
export function speakerOrder(speakers, hass, deviceId) {
  const ents = (hass && hass.entities) || {}, devs = (hass && hass.devices) || {};
  const here = deviceId && devs[deviceId] && devs[deviceId].area_id;
  if (!here) return speakers.slice();
  const area = id => { const e = ents[id] || {}; return e.area_id || (devs[e.device_id] || {}).area_id; };
  return speakers.filter(l => area(l.id) === here).concat(speakers.filter(l => area(l.id) !== here));
}

/** True when the device has neither a speakers source nor an own player: the card then says it is not set up. */
export const notSetUp = (src, own) => !(src && src.speakers) && !own;

export const isRadio = contentId => /:\/\/radio\//.test(contentId || '');

/** Seconds as `m:ss`. */
export const mmss = s => { s = Math.max(0, Math.round(s || 0)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };


/**
 * Texts and flags of the player block.
 * @param {Object|undefined} state HA state of the shown player (undefined = none)
 * @param {string} where group label, e.g. `Kitchen + Living room`
 * @param {string} hint text under "No music"
 * @param {string} [lang]
 * @returns {{live: boolean, status: string, title: string, sub: string, showTime: boolean, showSkip: boolean}}
 */
export function describe(state, where, hint, lang) {
  const a = (state && state.attributes) || {};
  const playing = !!state && state.state === 'playing', has = !!a.media_title, radio = isRadio(a.media_content_id);
  const status = !has ? t('music.ready', { where }, lang)
    : t(playing ? (radio ? 'music.radio' : 'music.playing') : 'music.paused', { where }, lang);
  const title = !has ? t('music.none', null, lang) : radio ? (a.media_album_name || a.media_title) : a.media_title;
  const sub = !has ? hint
    : radio ? (a.media_album_name && a.media_title !== a.media_album_name ? t('music.now', { what: [a.media_artist, a.media_title].filter(Boolean).join(' – ') }, lang) : '')
      : [a.media_artist, a.media_album_name].filter(Boolean).join(' · ');
  return { live: radio && playing, status, title, sub, showTime: has && !radio && !!a.media_duration, showSkip: has && !radio };
}

/**
 * Playback position: `{pos, dur, pct}` in seconds / percent, or null without a duration. Playing extrapolates from
 * `media_position_updated_at`.
 * @param {Object} state HA state of the player
 * @param {number} [nowMs]
 */
export function progress(state, nowMs = Date.now()) {
  const a = state.attributes, dur = Number(a.media_duration) || 0;
  if (!dur) return null;
  let pos = Number(a.media_position) || 0;
  if (state.state === 'playing' && a.media_position_updated_at) pos += (nowMs - new Date(a.media_position_updated_at).getTime()) / 1000;
  pos = Math.min(pos, dur);
  return { pos, dur, pct: pos / dur * 100 };
}

/* ---------- card ---------- */

const CSS = B.STAGE_CSS + `
.stage { display: flex; align-items: center; justify-content: center;
  font-family: "${B.FONT}", Roboto, sans-serif; font-weight: 400; color: ${tokens.fg}; }
.pnl { width: 1176px; padding: 40px 44px 28px; display: grid; grid-template-columns: 400px minmax(0, 1fr); grid-template-rows: 400px auto; gap: 28px 48px;
  border-radius: ${tokens.radius}; background: ${tokens.glass}; border: 1px solid ${tokens.line}; box-shadow: ${tokens.shadow}; }
.pnl.off { display: block; }
.empty:empty { display: none; }
.cover { width: 400px; height: 400px; border-radius: 22px; overflow: hidden; display: grid; place-items: center; box-shadow: 0 16px 40px rgba(0,0,0,.4);
  background: linear-gradient(150deg, #3a3a3e 0%, #1c1c1e 100%) center / cover no-repeat; }
.cover svg { width: 130px; height: 130px; fill: rgba(255,255,255,.28); }
.cover.img svg { display: none; }
.info { min-width: 0; display: flex; flex-direction: column; justify-content: space-between; padding: 4px 0; }
.status { display: flex; gap: 12px; align-items: center; font-size: 22px; font-weight: 500; color: ${tokens.fg2}; min-width: 0; }
.status span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.live { flex: none; font-size: 18px; font-weight: 600; color: #fff; padding: 4px 12px; border-radius: 999px; background: rgba(255,69,58,.85); }
.title { font-size: 52px; font-weight: 600; line-height: 1.1; letter-spacing: -.02em; margin-top: 6px; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.sub { font-size: 30px; color: ${tokens.fg2}; margin-top: 6px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.track { position: relative; height: 8px; border-radius: 4px; background: rgba(118,118,128,.3); }
.track i { position: absolute; left: 0; top: 0; bottom: 0; width: 0; border-radius: 4px; background: ${tokens.fg}; }
.tt { display: flex; justify-content: space-between; font-size: 20px; font-weight: 500; color: ${tokens.fg2}; margin-top: 10px; font-variant-numeric: tabular-nums; }
.ctrl { display: grid; grid-template-columns: auto 1fr; align-items: center; gap: 40px; }
.transport { display: flex; align-items: center; gap: 12px; margin-left: -18px; }
.transport button { appearance: none; border: 0; background: none; color: ${tokens.fg}; width: 88px; height: 88px; border-radius: 50%; display: grid; place-items: center; padding: 0; transition: background-color .15s; }
.transport button:active { background: rgba(118,118,128,.18); }
.transport svg { width: 44px; height: 44px; fill: currentColor; }
.transport .pp svg { width: 64px; height: 64px; }
.transport .prev svg { transform: scaleX(-1); }
.transport .off { visibility: hidden; }
.vol { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 16px; color: ${tokens.fg2}; touch-action: none; }
.vol svg { width: 28px; height: 28px; fill: currentColor; }
.vol .track { margin: 20px 0; }
.vol .track::before { content: ""; position: absolute; inset: -24px 0; }
.speakers { grid-column: 1 / -1; display: flex; gap: 12px; padding-top: 24px; border-top: 1px solid ${tokens.line}; align-items: center; min-width: 0; }
.speakers .lbl { flex: none; }
/* one row; more speakers than room: swipe sideways (the row fades out at the right edge while there is more) */
.sp-row { display: flex; gap: 12px; min-width: 0; flex: 1; overflow-x: auto; overscroll-behavior-x: contain; scrollbar-width: none; touch-action: pan-x; scroll-snap-type: x proximity; }
.sp-row::-webkit-scrollbar { display: none; }
.sp-row.more { -webkit-mask-image: linear-gradient(90deg, #000 88%, transparent); mask-image: linear-gradient(90deg, #000 88%, transparent); }
.sp-row button { flex: none; scroll-snap-align: start; }
.speakers .lbl { font-size: 22px; font-weight: 500; color: ${tokens.fg2}; margin-right: 12px; }
.speakers button { font: inherit; font-size: 24px; font-weight: 500; color: ${tokens.fg}; height: 64px; padding: 0 26px 0 20px; border-radius: 32px; border: 0; background: rgba(118,118,128,.18); display: flex; align-items: center; gap: 10px; transition: background-color .15s, color .15s; }
.speakers button svg { width: 28px; height: 28px; }
.speakers button.on { background: ${tokens.fg}; color: #000; }
.speakers .vol-n { font-size: 20px; color: ${tokens.fg2}; font-variant-numeric: tabular-nums; }
.speakers button.on .vol-n { color: rgba(0,0,0,.55); }
`;

/* Icons: transport and volume drawn for this card; note from Material Icons (Apache-2.0, see NOTICE) */
const SVG = {
  next: '<svg viewBox="0 0 48 48"><path d="M4 12.6v22.8a1.6 1.6 0 0 0 2.4 1.4L24 25.4V35.4a1.6 1.6 0 0 0 2.4 1.4l18-11.4a1.6 1.6 0 0 0 0-2.8l-18-11.4A1.6 1.6 0 0 0 24 12.6v10L6.4 11.2A1.6 1.6 0 0 0 4 12.6Z"/></svg>',
  play: '<svg viewBox="0 0 48 48"><path d="M14 8.5v31a2 2 0 0 0 3 1.7l25-15.5a2 2 0 0 0 0-3.4L17 6.8a2 2 0 0 0-3 1.7Z"/></svg>',
  pause: '<svg viewBox="0 0 48 48"><rect x="11" y="8" width="9" height="32" rx="2.5"/><rect x="28" y="8" width="9" height="32" rx="2.5"/></svg>',
  quiet: '<svg viewBox="0 0 48 48"><path d="M8 18h7l10-8v28l-10-8H8a2 2 0 0 1-2-2V20a2 2 0 0 1 2-2Z"/></svg>',
  loud: '<svg viewBox="0 0 48 48"><path d="M6 18h7l10-8v28l-10-8H6a2 2 0 0 1-2-2V20a2 2 0 0 1 2-2Z"/><path fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round" d="M30 18a8 8 0 0 1 0 12M35 13a15 15 0 0 1 0 22M40 8a22 22 0 0 1 0 32"/></svg>',
  speaker: '<svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="3.6" stroke-linejoin="round"><rect x="12" y="5" width="24" height="38" rx="5"/><circle cx="24" cy="29" r="6"/><circle cx="24" cy="14" r="2.6" fill="currentColor" stroke="none"/></svg>',
  note: '<svg viewBox="0 0 24 24"><path d="M12 3v10.55A4 4 0 1 0 14 17V7h4V3z"/></svg>',
};

/** Volume 0…1 from a pointer x on a slider track, rounded to 2 decimals. */
export const volumeAt = (clientX, rect) => Math.round(Math.min(1, Math.max(0, (clientX - rect.left) / (rect.width || 1))) * 100) / 100;

class MusicCard extends B.StageCard {
  set hass(h) { this._hass = h; this._render(); }

  connectedCallback() {
    super.connectedCallback();
    if (!this.shadowRoot) this._build();
    B.connect(this, () => B.fitStage(this, this._st));
    B.fadeIn(this._st, true);
    this._iv = setInterval(() => this._progress(), 1000);
    this._render();
  }

  _build() {
    B.loadFont();
    const lang = language(this._cfg, this._hass);
    const r = this.attachShadow({ mode: 'open' });
    r.innerHTML = '<style>' + CSS + '.bg { position: absolute; inset: 0; background: ' + B.background(this._cfg) + '; }</style><div class="bg"></div><div class="stage"><div class="pnl"><div class="empty"></div>'
      + '<div class="cover">' + SVG.note + '</div><div class="info">'
      + '<div><div class="status"></div><div class="title"></div><div class="sub"></div></div>'
      + '<div class="time"><div class="track"><i></i></div><div class="tt"><span class="pos"></span><span class="dur"></span></div></div>'
      + '<div class="ctrl"><div class="transport"><button class="prev" aria-label="' + esc(t('music.prev', null, lang)) + '">' + SVG.next + '</button>'
      + '<button class="pp" aria-label="' + esc(t('music.playPause', null, lang)) + '"></button>'
      + '<button class="next" aria-label="' + esc(t('music.next', null, lang)) + '">' + SVG.next + '</button></div>'
      + '<div class="vol" role="slider" aria-label="' + esc(t('music.volume', null, lang)) + '" aria-valuemin="0" aria-valuemax="100">' + SVG.quiet + '<div class="track"><i></i></div>' + SVG.loud + '</div></div>'
      + '</div><div class="speakers"><span class="lbl">' + esc(t('music.speakers', null, lang)) + '</span><div class="sp-row"></div></div></div></div>';
    this._st = r.querySelector('.stage');
    this._e = n => r.querySelector(n);
    this._gesturesOff = B.gestures(r, this);
    const svc = (s, d) => this._id && B.callDomain(this._hass, 'media_player', s, Object.assign({ entity_id: this._id }, d || {}));
    this._e('.prev').addEventListener('click', () => svc('media_previous_track'));
    this._e('.next').addEventListener('click', () => svc('media_next_track'));
    this._e('.pp').addEventListener('click', () => svc(this._hass.states[this._id].state === 'playing' ? 'media_pause' : 'media_play'));
    this._slider();
    this._e('.speakers').addEventListener('click', e => {
      const b = e.target.closest('button[data-id]'); if (!b || !this._id) return;
      const id = b.dataset.id, g = this._group();
      if (!g.includes(id)) B.callDomain(this._hass, 'media_player', 'join', { entity_id: this._id, group_members: [id] });
      else if (id !== this._id) B.callDomain(this._hass, 'media_player', 'unjoin', { entity_id: id });
    });
  }

  /* volume slider: drag or tap; the fill follows the finger, the group gets the value on release */
  _slider() {
    const vol = this._e('.vol'), track = vol.querySelector('.track'), fill = track.querySelector('i');
    let drag = false;
    const at = e => volumeAt(e.clientX, track.getBoundingClientRect());
    const show = v => { fill.style.width = (v * 100).toFixed(0) + '%'; vol.setAttribute('aria-valuenow', Math.round(v * 100)); };
    vol.addEventListener('pointerdown', e => { if (!this._id) return; drag = true; this._dragging = true; vol.setPointerCapture(e.pointerId); show(at(e)); e.stopPropagation(); });
    vol.addEventListener('pointermove', e => { if (drag) show(at(e)); });
    const end = e => {
      if (!drag) return;
      drag = false; this._dragging = false;
      const v = at(e); show(v);
      this._group().forEach(id => B.callDomain(this._hass, 'media_player', 'volume_set', { entity_id: id, volume_level: v }));
    };
    vol.addEventListener('pointerup', end);
    vol.addEventListener('pointercancel', () => { drag = false; this._dragging = false; this._sig = null; this._render(); });
    vol.addEventListener('click', e => e.stopPropagation());   /* two quick slider taps are not a double tap */
  }

  _group() { return this._hass ? groupOf(this._hass.states, this._id) : []; }

  _render() {
    const h = this._hass; if (!h || !this._e) return;
    const sp = B.sources().speakers;
    const own = this._cfg.music_player || (window[DOMAIN].config && window[DOMAIN].config.music_player);
    const off = notSetUp(B.sources(), own), pnl = this._e('.pnl');
    pnl.classList.toggle('off', off);
    pnl.querySelector('.empty').innerHTML = off ? B.notSetUpHtml(language(this._cfg, h)) : '';
    ['.cover', '.info', '.speakers'].forEach(k => { this._e(k).style.display = off ? 'none' : ''; });
    if (off) { this._sig = null; return; }
    const speakers = (sp && h.states[sp] && h.states[sp].attributes.speakers) || [];
    const id = this._id = pickPlayer(h.states, speakers, own), s = id && h.states[id], a = (s && s.attributes) || {};
    const name = x => (speakers.find(l => l.id === x) || {}).name || (h.states[x] && h.states[x].attributes.friendly_name) || x;
    const group = this._group(), lang = language(this._cfg, h);
    const sig = JSON.stringify([lang, id, s && s.state, a.media_title, a.media_artist, a.media_album_name, a.entity_picture, a.volume_level, group,
      speakers.map(l => [l.id, l.name, h.states[l.id] && h.states[l.id].attributes.volume_level])]);
    if (sig === this._sig) return;
    this._sig = sig;
    const d = describe(s, group.map(name).join(' + '), this._cfg.hint || t('music.hint', null, lang), lang);
    const cv = this._e('.cover');
    cv.classList.toggle('img', !!a.entity_picture);
    cv.style.backgroundImage = a.entity_picture ? 'url("' + a.entity_picture + '")' : '';
    this._e('.status').innerHTML = (d.live ? '<b class="live">' + esc(t('music.live', null, lang)) + '</b>' : '') + '<span>' + esc(d.status) + '</span>';
    this._e('.title').textContent = d.title;
    this._e('.sub').textContent = d.sub;
    this._e('.time').style.visibility = d.showTime ? '' : 'hidden';
    ['.prev', '.next'].forEach(k => this._e(k).classList.toggle('off', !d.showSkip));
    this._e('.pp').innerHTML = s && s.state === 'playing' ? SVG.pause : SVG.play;
    const vol = this._e('.vol');
    vol.style.visibility = s ? '' : 'hidden';
    if (s && !this._dragging) {
      const v = Math.round((Number(a.volume_level) || 0) * 100);
      vol.querySelector('i').style.width = v + '%'; vol.setAttribute('aria-valuenow', v);
    }
    const bx = this._e('.sp-row');
    bx.querySelectorAll('button').forEach(b => b.remove());
    speakerOrder(speakers, h, window[DOMAIN] && window[DOMAIN].deviceId).forEach(l => {
      const on = group.includes(l.id), v = h.states[l.id] && h.states[l.id].attributes.volume_level;
      bx.insertAdjacentHTML('beforeend', '<button data-id="' + esc(l.id) + '" class="' + (on ? 'on' : '') + '" aria-pressed="' + on + '">' + SVG.speaker + esc(l.name)
        + (on && v != null ? ' <span class="vol-n">' + Math.round(v * 100) + ' %</span>' : '') + '</button>');
    });
    const more = () => bx.classList.toggle('more', bx.scrollLeft + bx.clientWidth < bx.scrollWidth - 1);
    more();
    if (!bx._more) { bx._more = true; bx.addEventListener('scroll', more, { passive: true }); }
    this._progress();
  }

  _progress() {
    const s = this._id && this._hass && this._hass.states[this._id]; if (!s || !this._e) return;
    const p = progress(s); if (!p) return;
    this._e('.pos').textContent = mmss(p.pos); this._e('.dur').textContent = '−' + mmss(p.dur - p.pos);
    this._e('.time i').style.width = p.pct.toFixed(1) + '%';
  }
}

B.registerCard(import.meta.url, 'music', MusicCard, { name: 'Music', description: 'Now playing with controls and speaker groups' });
