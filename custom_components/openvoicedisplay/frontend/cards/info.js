// SPDX-License-Identifier: AGPL-3.0-only
/* openvoicedisplay info card (view `info`): shows an assistant answer with the question above it.
   Data: window[DOMAIN].data(<view>) (message, loading, question; set by the `show` service), view name from the panel
   (`_view`) or config `view`; fallback for the question is the device's STT sensor (config `stt`, else the device link).
   Content is a 1280 x 800 stage scaled to the screen. Hold = mute, double tap = normal mode (base gestures).
   Pure helpers are exported and tested in info.test.mjs. */
import { DOMAIN } from '../lib.js';
import * as B from './base.js';

const { esc, t, language } = B;


/* ---------- pure logic ---------- */

/** AI answers are written to be read aloud: strip leftover Markdown (`**`, `__`, backticks, heading marks). */
export const plain = s => String(s || '').replace(/\*\*|__|`/g, '').replace(/^#+\s*/gm, '').trim();

/** Font size steps by word count: short answers big so the view does not look empty. */
export function fontSize(words) {
  return [[10, 70], [25, 55], [50, 43], [Infinity, 35]].find(s => words <= s[0])[1];
}

/** Next smaller size while the text does not fit (never below 30). */
export const shrink = size => Math.max(30, size - 4);

/**
 * Question to show: `question` of the answer data, else the STT sensor state (local commands, new question), else ''.
 * @param {{question?: string}} data
 * @param {{state: string}|undefined} stt
 */
export function questionText(data, stt) {
  if (data && typeof data.question === 'string' && data.question.trim()) return data.question.trim();
  return stt && ['unknown', 'unavailable', ''].indexOf(stt.state) < 0 ? stt.state.trim() : '';
}

/** Change signature: re-render only when question, waiting flag or message changed. */
export const signature = (question, loading, message) => [question, loading, message].join('\u0001');

/* ---------- card ---------- */

const CSS = B.STAGE_CSS + B.NIGHT_CSS + `
:host { -webkit-tap-highlight-color: transparent; }
.stage {
  --tshadow: none;
  font-family: "${B.FONT}", Roboto, sans-serif; font-weight: 400; color: var(--fg); line-height: normal; text-shadow: var(--tshadow);
  display: flex; align-items: center; justify-content: center; padding: 48px;
}
.stage.night { --tshadow: none; }
.pnl { width: fit-content; min-width: 700px; max-width: 1120px; max-height: 704px; padding: 52px 56px; display: flex; flex-direction: column; gap: 16px; border-radius: ${B.tokens.radius}; background: var(--glass); border: 1px solid var(--glass-line); box-shadow: var(--shadow); min-width: 0; }
.q { font-size: 26px; font-weight: 500; color: var(--fg2); line-height: 1.3; }
.a { font-size: var(--as, 35px); line-height: 1.3; letter-spacing: -.005em; margin-top: 4px; white-space: pre-line; overflow-y: auto; touch-action: pan-y; scrollbar-width: none; overscroll-behavior: contain; min-height: 0; }
.a::-webkit-scrollbar { display: none; }
.dots span { display: inline-block; width: 12px; height: 12px; margin-right: 10px; border-radius: 50%; background: var(--fg2); animation: p 1.2s infinite ease-in-out; }
.dots span:nth-child(2) { animation-delay: .2s; } .dots span:nth-child(3) { animation-delay: .4s; }
@keyframes p { 0%, 80%, 100% { opacity: .25; } 40% { opacity: 1; } }
`;

const HTML = `
<div class="bg"><img alt=""></div><div class="vig"></div>
<div class="stage">
  <div class="pnl"><div class="q"></div><div class="a"></div></div>
</div>`;

class InfoCard extends B.StageCard {
  set hass(h) { this._hass = h; if (this.$) this._render(); }

  connectedCallback() {
    super.connectedCallback();
    if (!this.shadowRoot) this._build();
    B.connect(this, () => B.fitStage(this, this.$.stage, true));
    B.fadeIn(this.$.stage, true);
    this._dataOff = window[DOMAIN].on('data', m => { if (m.view === this._view()) this._render(); });
    this._render();
  }

  _view() { return this._cfg.view || this._cfg._view || 'info'; }

  _build() {
    B.loadFont();
    const root = this.attachShadow({ mode: 'open' });
    root.innerHTML = '<style>' + CSS + '</style>' + HTML;
    const q = s => root.querySelector(s);
    this.$ = { stage: q('.stage'), bgImg: q('.bg img'), q: q('.q'), a: q('.a') };
    B.setBackground(this.$.bgImg, this._cfg);
    this._last = '';
    this._gesturesOff = B.gestures(root, this);
  }

  /* font size by length, too long: smaller first, then scroll */
  _fitText() {
    const a = this.$.a;
    let size = fontSize((a.textContent.match(/\S+/g) || []).length);
    a.style.setProperty('--as', size + 'px');
    while (size > 30 && a.scrollHeight > a.clientHeight + 2) { size = shrink(size); a.style.setProperty('--as', size + 'px'); }
  }

  _render() {
    const h = this._hass;
    if (!h || !this.$) return;
    const d = window[DOMAIN].data(this._view()) || {};
    B.applyNight(this, this.$.stage);
    const stt = h.states[this._cfg.stt || (window[DOMAIN].config && window[DOMAIN].config.stt)];
    const question = questionText(d, stt), waiting = d.loading === true;
    const sig = signature(question, waiting, d.message);
    if (sig === this._last) return;
    this._last = sig;
    this.$.q.textContent = question ? t('info.quote', { q: question }, language(this._cfg, h)) : '';
    this.$.q.style.display = question ? '' : 'none';
    this.$.a.innerHTML = waiting ? '<div class="dots"><span></span><span></span><span></span></div>' : esc(plain(d.message));
    this.$.a.scrollTop = 0;
    this._fitText();
  }
}

B.registerCard(import.meta.url, 'info', InfoCard, { name: 'Info', description: 'Answer view for the display' });
