/* Scenarios (data uses the keys the cards read: weather `now`, calendar `events` with start/end/title, display data `pattern`, ...).
   Fields: n name, card (clock alarm info weather calendar music visual), mode 'night', clickText (chip text), timers, mut (JS run on hass: h, now, ids),
   info, display (data of the visual view), wait (ms), language, household, kiosk, viewport, scale (device pixel ratio).
   Fixed time 2026-10-10 20:30 Europe/Berlin, viewport 1280x800, network blocked (see rig.mjs). German texts are sample data for the de language. */

export const FIXED_TIME = '2026-10-10T20:30:00+02:00';
export const TEST_PHOTO = '/photo.jpg';

/* timer in the openvoicedisplay sensor format: in_min = minutes until expiry, total_min = total minutes */
export const T = (id, kind, name, status, in_min, total_min) => ({ id, kind, name, status, in_min, total_min });
const FULL_TIMERS = [T('t1', 'timer', 'Nudeln', 'running', 7, 10), T('a1', 'alarm', '', 'running', 630, 720), T('a2', 'alarm', 'Arbeit', 'running', 4320, 4400), T('r1', 'reminder', 'Müll rausbringen', 'running', 120, 180)]; // german-ok
const PLAYING = "Object.assign(h.states[ids.player],{state:'playing'});";
const FULL = "h.states[ids.planner].attributes.chips=['Paket abholen',{text:'Abgabe Hausarbeit',calendar:'Uni'}];" + PLAYING // german-ok
  + "h.states[ids.calendar].attributes.events.unshift({start:new Date(now.getTime()+45*6e4).toISOString(),end:new Date(now.getTime()+105*6e4).toISOString(),title:'Telefonat',location:'Büro, Hamburg',color:'#30b3ff'});"; // german-ok
export const UNDO_TEXT = 'Seminar entfernt', UNDO_ASK = 'Rückgängig?', UNDO_ID = 'a1b2c3d4'; // german-ok
/* hint chip with a confirm action (hint_sources.py): the first tap shows `ask`, the second one calls the service */
const UNDO_CHIP = "h.states[ids.planner].attributes.chips.push(" + JSON.stringify({ text: UNDO_TEXT, calendar: 'Uni', confirm: { id: UNDO_ID, service: 'openvoicedisplay.calendar', data: { action: 'undo', id: UNDO_ID }, ask: UNDO_ASK } }) + ");";
const INFO = { message: 'Heute wird es sonnig bei 21 Grad, am Abend ziehen vereinzelt Wolken auf.' }; // german-ok
export const PENDING_TEXT = 'Milch kaufen'; // german-ok
const PENDING_TIMERS = [...FULL_TIMERS, T('p1', 'reminder', PENDING_TEXT, 'pending', -30, 60), T('p2', 'reminder', '', 'pending', -5, 20)];
const ALARM_LIST = [T('t1', 'timer', 'Nudeln', 'running', 7, 10), T('t2', 'timer', 'Wäsche', 'running', 75, 90), T('a1', 'alarm', '', 'snoozed', 9, 20), T('a2', 'alarm', 'Arbeit', 'running', 2000, 2100), T('r1', 'reminder', 'Mama anrufen', 'running', 120, 180)]; // german-ok
const ALARM_RINGING = [T('t1', 'timer', 'Tee', 'ringing', -1, 5), T('a1', 'alarm', '', 'running', 600, 700)]; // german-ok
export { FULL, UNDO_CHIP, FULL_TIMERS };

/* display data per pattern type: { title, subtitle?, pattern: { type, ... }, photo?, image?, image_source? } */
const P = {
  figure: { title: 'Einwohner Deutschlands', subtitle: 'Stand 2025', pattern: { type: 'figure', value: '83,5', unit: 'Mio. Einwohner', context: ['Platz 19 weltweit', 'größtes Land der EU'] } }, // german-ok
  ranking: { title: 'Höchste Berge', pattern: { type: 'ranking', unit: 'm', entries: [{ text: 'Mount Everest', value: 8849, label: '8.849 m' }, { text: 'K2', value: 8611, label: '8.611 m' }, { text: 'Kangchendzönga', value: 8586, label: '8.586 m' }, { text: 'Lhotse', value: 8516 }] } }, // german-ok
  trend: { title: 'Weltbevölkerung', pattern: { type: 'trend', unit: 'Milliarden Menschen', points: [{ x: '1950', y: 2.5 }, { x: '1970', y: 3.7 }, { x: '1990', y: 5.3 }, { x: '2010', y: 6.9 }, { x: '2025', y: 8.2 }] } }, // german-ok
  trendzig: { title: 'Temperatur', pattern: { type: 'trend', unit: '°C', points: [{ x: 'Mo', y: 12 }, { x: 'Di', y: 19 }, { x: 'Mi', y: 9 }, { x: 'Do', y: 21 }, { x: 'Fr', y: 20 }, { x: 'Sa', y: 14 }, { x: 'So', y: 17 }, { x: 'Mo', y: 8 }, { x: 'Di', y: 15 }, { x: 'Mi', y: 16 }] } }, // german-ok
  steps: { title: 'Reifen wechseln', pattern: { type: 'steps', steps: ['Auto sichern', 'Radmuttern lösen', 'Wagen anheben', 'Rad tauschen', 'Muttern über Kreuz anziehen'] } }, // german-ok
  timeline: { title: 'Eiffelturm', pattern: { type: 'timeline', events: [{ when: '1887', text: 'Baubeginn' }, { when: '1889', text: 'Eröffnung zur Weltausstellung' }, { when: '1991', text: 'UNESCO-Welterbe (Seine-Ufer)' }] } }, // german-ok
  term: { title: 'Serendipität', pattern: { type: 'term', term: 'Serendipität', explanation: 'Eine zufällige Beobachtung von etwas ursprünglich nicht Gesuchtem, das sich als neue Entdeckung erweist.', synonyms: ['Glücksfund', 'Zufallsfund'] } }, // german-ok
  quote: { title: 'Zitat', pattern: { type: 'quote', text: 'Phantasie ist wichtiger als Wissen, denn Wissen ist begrenzt.', author: 'Albert Einstein' } }, // german-ok
  suggestion: { title: 'Abendessen', image: TEST_PHOTO, image_source: 'Test', pattern: { type: 'suggestion', suggestion: 'Ofengemüse mit Feta', reason: 'Schnell gemacht und nutzt, was im Kühlschrank ist.', extras: ['30 Minuten', 'vegetarisch'] } }, // german-ok
  profile: { title: 'Eiffelturm', subtitle: 'Wahrzeichen von Paris', photo: 'Eiffelturm', image: TEST_PHOTO, image_source: 'Example Author', pattern: { type: 'profile', facts: [{ label: 'Höhe', value: '330 m' }, { label: 'Gebaut', value: '1887–1889 für die Weltausstellung' }, { label: 'Architekt', value: 'Gustave Eiffel' }] } }, // german-ok
  map: { title: 'Hamburg – Berlin', pattern: { type: 'map', places: [{ name: 'Hamburg', note: 'Start' }, { name: 'Berlin', note: '' }], route: true, extent: 'country' } } // german-ok
};
const display = k => ({ view: 'pattern', ...P[k] });
/* the same pattern with an own photo (any pattern may show it, the wide ones do not) */
const withPhoto = k => ({ ...display(k), image: TEST_PHOTO, image_source: 'Example Author' });

/* README screenshots (`node rig.mjs defaults --filter readme-`, see docs/assets.md): English sample data */
const README_MUT = "h.states[ids.planner].attributes.chips=['Pick up parcel'];" + PLAYING
  + "h.states[ids.calendar].attributes.events.unshift({start:new Date(now.getTime()+45*6e4).toISOString(),end:new Date(now.getTime()+105*6e4).toISOString(),title:'Call with Sam',location:'Office',color:'#30b3ff'});";
const README = [
  { n: 'readme-clock', card: 'clock', timers: [T('t1', 'timer', 'Pasta', 'running', 7, 10), T('a1', 'alarm', '', 'running', 630, 720)], mut: README_MUT },
  { n: 'readme-timers', card: 'alarm', timers: [T('t1', 'timer', 'Pasta', 'running', 7, 10), T('t2', 'timer', 'Laundry', 'running', 75, 90), T('a1', 'alarm', '', 'snoozed', 9, 20), T('a2', 'alarm', 'Work', 'running', 2000, 2100), T('r1', 'reminder', 'Call grandma', 'running', 120, 180)] },
  { n: 'readme-ringing', card: 'alarm', timers: [T('t1', 'timer', 'Tea', 'ringing', -1, 5)] },
  { n: 'readme-answer', card: 'info', info: { message: 'The Odyssey is attributed to Homer, a Greek poet who probably lived in the 8th century BC.' } },
  { n: 'readme-clock-phone', card: 'clock', viewport: { width: 390, height: 844 }, timers: [T('t1', 'timer', 'Pasta', 'running', 7, 10)], mut: README_MUT },
  { n: 'readme-trend', card: 'visual', wait: 1200, display: { view: 'pattern', title: 'World population', pattern: { type: 'trend', unit: 'billion', points: [{ x: '1950', y: 2.5 }, { x: '1970', y: 3.7 }, { x: '1990', y: 5.3 }, { x: '2010', y: 6.9 }, { x: '2025', y: 8.2 }] } } },
  { n: 'readme-profile', card: 'visual', wait: 1200, display: { view: 'pattern', title: 'Eiffel Tower', subtitle: 'Landmark of Paris', image: TEST_PHOTO, image_source: 'Example Author', pattern: { type: 'profile', facts: [{ label: 'Height', value: '330 m' }, { label: 'Built', value: '1887–1889 for the World Fair' }, { label: 'Architect', value: 'Gustave Eiffel' }] } } },
  { n: 'readme-map', card: 'visual', wait: 2500, display: { view: 'pattern', title: 'Hamburg to Berlin', pattern: { type: 'map', places: [{ name: 'Hamburg', note: 'Start' }, { name: 'Berlin', note: '' }], route: true, extent: 'country' } } },
  { n: 'readme-weather', card: 'weather' },
  { n: 'readme-calendar', card: 'calendar' },
  { n: 'readme-music', card: 'music', mut: PLAYING }
].map(s => ({ ...s, scale: 2, household: { language: 'en', locale: 'en-US', time_format: '12' } }));

/* "defaults" set: cards without options, language en, default background. Screenshots for review by eye. */
const D = { language: 'en', defaults: true };
export const DEFAULTS = [
  { n: 'clock', card: 'clock', timers: FULL_TIMERS, mut: FULL },
  { n: 'clock-night', card: 'clock', timers: FULL_TIMERS, mut: FULL, mode: 'night' },
  /* exactly one chip */
  { n: 'clock-one-chip', card: 'clock', timers: [T('t1', 'timer', 'Nudeln', 'running', 7, 10)] }, // german-ok
  /* a title cut at a word: the chip shrinks to the shortened title (no empty space beside it) */
  { n: 'clock-long-title', card: 'clock', timers: [T('t1', 'timer', 'Pasta', 'running', 7, 10), T('r1', 'reminder', 'Pick up the prescription at the pharmacy downtown before it closes tonight', 'pending', -5, 20)] },
  /* reminders fired but not confirmed: chip per reminder, a tap confirms it (printed call: openvoicedisplay.timer_cancel p1) */
  { n: 'clock-pending', card: 'clock', timers: PENDING_TIMERS, mut: FULL, language: 'de' },
  { n: 'clock-pending-tap', card: 'clock', timers: PENDING_TIMERS, mut: FULL, clickText: PENDING_TEXT },
  { n: 'clock-pending-night', card: 'clock', timers: PENDING_TIMERS, mut: FULL, mode: 'night' },
  { n: 'alarm-empty', card: 'alarm' },
  { n: 'alarm-list', card: 'alarm', timers: ALARM_LIST },
  { n: 'info', card: 'info', info: { message: 'It will be sunny at 21 degrees today, with some clouds moving in this evening.' } },
  { n: 'info-waiting', card: 'info', info: { loading: true } },
  { n: 'weather', card: 'weather' },
  { n: 'calendar', card: 'calendar' },
  { n: 'music', card: 'music', mut: PLAYING },
  { n: 'music-empty', card: 'music', mut: "delete h.states[ids.player].attributes.media_title;h.states[ids.player].attributes.active_queue=null;" },
  { n: 'visual-quote', card: 'visual', display: display('quote'), wait: 1200 },
  { n: 'visual-figure', card: 'visual', display: display('figure'), wait: 1200 },
  { n: 'visual-map', card: 'visual', display: display('map'), wait: 2500 },
  { n: 'visual-radar', card: 'visual', display: { view: 'radar' }, wait: 2500 },
  /* photo patterns (patterns.js PHOTO_PATTERNS) and two without room, which must not show it */
  ...['figure', 'timeline', 'steps', 'quote', 'profile', 'term', 'suggestion', 'ranking', 'trend']
    .map(k => ({ n: 'visual-' + k + '-photo', card: 'visual', display: withPhoto(k), wait: 1200 })),
  ...README
].map(s => ({ ...D, ...s }));

/* acceptance of the display language: the kiosk user's browser/profile is English and 12 h, the household decides.
   `node rig.mjs defaults --filter display-` */
const KIOSK = { language: 'en', time_format: '12' };
const HOUSEHOLD = { de: { language: 'de', locale: 'de-DE', time_format: 'auto' }, en: { language: 'en', locale: 'en-US', time_format: '12' } };
const BORN = { view: 'pattern', title: 'Albert Einstein', photo: 'Albert Einstein', pattern: { type: 'profile', facts: [{ label: 'Geboren', value: '1879-03-14' }, { label: 'Gestorben', value: '1955-04-18' }, { label: 'Beruf', value: 'Physiker' }] } }; // german-ok
export const ACCEPT = Object.entries(HOUSEHOLD).flatMap(([lang, household]) => [
  { n: 'clock', card: 'clock', timers: FULL_TIMERS, mut: FULL },
  { n: 'alarm', card: 'alarm', timers: ALARM_LIST },
  { n: 'alarm-ringing', card: 'alarm', timers: ALARM_RINGING },
  { n: 'info', card: 'info', info: { message: 'It will be sunny at 21 degrees today.' } },
  { n: 'visual-profile', card: 'visual', display: BORN, wait: 1200 }
].map(s => ({ ...D, ...s, n: 'display-' + s.n + '-' + (lang === 'de' ? 'de24' : 'en12'), language: lang, household, kiosk: KIOSK })));

/* Screen matrix (node rig.mjs matrix): a representative subset of the cards at the screen sizes below, de and en.
   The cards have no light theme (always the dark background image), so there is no light/dark axis. */
export const VIEWPORTS = {
  echo5: { width: 960, height: 480 }, echo8: { width: 1280, height: 800 }, 'tablet-landscape': { width: 1920, height: 1200 },
  'tablet-portrait': { width: 1200, height: 1920 }, 'phone-portrait': { width: 390, height: 844 }, tv: { width: 1920, height: 1080 }
};
/* findings the matrix surfaced and that are accepted for now: 'scenario@viewport' -> reason (printed as KNOWN, not failing) */
export const KNOWN = {};
const MATRIX_BASE = lang => {
  const d = n => DEFAULTS.find(s => s.n === n);
  const info = lang === 'de' ? INFO : d('info').info;
  return [
    d('clock'), d('clock-long-title'), { ...d('clock'), n: 'clock-detail', tapEmpty: true }, d('alarm-list'), { n: 'alarm-ringing', card: 'alarm', timers: ALARM_RINGING },
    { ...d('info'), info }, d('weather'), d('calendar'), d('music'),
    { n: 'visual-ranking', card: 'visual', display: display('ranking'), wait: 1200 },
    { n: 'visual-trend', card: 'visual', display: display('trend'), wait: 1200 },
    { n: 'visual-trend-zigzag', card: 'visual', display: display('trendzig'), wait: 1200 },
    d('visual-map'), { n: 'visual-profile', card: 'visual', display: BORN, wait: 1200 }
  ].map(s => ({ ...D, ...s, language: lang, household: HOUSEHOLD[lang] })); // the household decides the cards' language
};
export const MATRIX = ['de', 'en'].flatMap(lang => Object.entries(VIEWPORTS).flatMap(([vp, viewport]) =>
  MATRIX_BASE(lang).map(s => ({ ...s, base: s.n, vp, n: `${s.n}-${lang}-${vp}`, viewport }))));
