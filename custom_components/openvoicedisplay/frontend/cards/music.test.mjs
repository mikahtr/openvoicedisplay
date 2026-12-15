/* music.js pure logic. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { pickPlayer, groupOf, isRadio, mmss, volumeAt, describe, progress, speakerOrder } from './music.js';
import { missingKeys } from './i18n.js';

const P = (state, attrs = {}) => ({ state, attributes: attrs });
const speakers = [{ id: 'mp.a' }, { id: 'mp.b' }, { id: 'mp.c' }];

test('pickPlayer: playing before paused before idle-with-title, only with an active queue', () => {
  const states = {
    'mp.a': P('paused', { active_queue: 'qa' }),
    'mp.b': P('playing', { active_queue: 'qb' }),
    'mp.c': P('idle', { active_queue: 'qc', media_title: 'x' }),
    'mp.own': P('idle'),
  };
  assert.equal(pickPlayer(states, speakers, 'mp.own'), 'mp.b');
  delete states['mp.b'].attributes.active_queue;                   /* playing without a queue is ignored */
  assert.equal(pickPlayer(states, speakers, 'mp.own'), 'mp.a');
  states['mp.a'].state = 'idle';
  assert.equal(pickPlayer(states, speakers, 'mp.own'), 'mp.c');    /* speaker paused: idle with a title */
  delete states['mp.c'].attributes.media_title;
  assert.equal(pickPlayer(states, speakers, 'mp.own'), 'mp.own');
  assert.equal(pickPlayer(states, speakers, 'mp.missing'), null);
  assert.equal(pickPlayer(states, speakers, undefined), null);
  assert.equal(pickPlayer(states, undefined, 'mp.own'), 'mp.own');
});

test('pickPlayer: a grouped player resolves to the group leader', () => {
  const states = {
    'mp.a': P('playing', { active_queue: 'q', group_members: ['mp.c', 'mp.a'] }),
    'mp.c': P('playing', { group_members: ['mp.c', 'mp.a'] }),
  };
  assert.equal(pickPlayer(states, speakers, null), 'mp.c');
});

test('groupOf: members, itself, unknown', () => {
  const states = { 'mp.a': P('idle', { group_members: ['mp.a', 'mp.b'] }), 'mp.b': P('idle', { group_members: [] }), 'mp.c': P('idle') };
  assert.deepEqual(groupOf(states, 'mp.a'), ['mp.a', 'mp.b']);
  assert.deepEqual(groupOf(states, 'mp.b'), ['mp.b']);
  assert.deepEqual(groupOf(states, 'mp.c'), ['mp.c']);
  assert.deepEqual(groupOf(states, 'nope'), []);
  assert.deepEqual(groupOf(states, null), []);
});

test('isRadio, mmss, volumeAt', () => {
  assert.equal(isRadio('library://radio/12'), true);
  assert.equal(isRadio('library://track/12'), false);
  assert.equal(isRadio(undefined), false);
  assert.equal(mmss(0), '0:00'); assert.equal(mmss(65.4), '1:05'); assert.equal(mmss(-3), '0:00'); assert.equal(mmss(undefined), '0:00');
  const r = { left: 100, width: 200 };
  assert.equal(volumeAt(200, r), 0.5);
  assert.equal(volumeAt(150.5, r), 0.25);   /* rounded to 2 decimals */
  assert.equal(volumeAt(50, r), 0);
  assert.equal(volumeAt(400, r), 1);
  assert.equal(volumeAt(10, { left: 0, width: 0 }), 1);   /* unmeasured track does not divide by zero */
});

test('describe: no music shows the hint; track; paused; radio with and without now-playing', () => {
  const none = describe(P('idle'), 'Kitchen', 'Say "play music"', 'de');
  assert.deepEqual(none, { live: false, status: 'Bereit auf Kitchen', title: 'Keine Musik', sub: 'Say "play music"', showTime: false, showSkip: false }); // german-ok
  assert.equal(describe(undefined, '', 'h', 'de').status, 'Bereit auf '); // german-ok
  const track = P('playing', { media_title: 'Song', media_artist: 'Band', media_album_name: 'Album', media_duration: 200 });
  assert.deepEqual(describe(track, 'Kitchen + Study', 'h', 'de'),
    { live: false, status: 'Spielt auf Kitchen + Study', title: 'Song', sub: 'Band · Album', showTime: true, showSkip: true }); // german-ok
  assert.equal(describe({ ...track, state: 'paused' }, 'Kitchen', 'h', 'de').status, 'Pausiert auf Kitchen'); // german-ok
  assert.equal(describe({ ...track, state: 'paused' }, 'Kitchen', 'h', 'en').status, 'Paused on Kitchen');
  const radio = P('playing', { media_content_id: 'library://radio/1', media_album_name: 'Example FM', media_title: 'Song A', media_artist: 'Band B', media_duration: 10 });
  assert.deepEqual(describe(radio, 'Kitchen', 'h', 'de'),
    { live: true, status: 'Radio auf Kitchen', title: 'Example FM', sub: 'Jetzt: Band B – Song A', showTime: false, showSkip: false }); // german-ok
  const station = P('playing', { media_content_id: 'library://radio/1', media_title: 'Example FM' });
  const d = describe(station, 'Kitchen', 'h', 'de');
  assert.equal(d.title, 'Example FM'); assert.equal(d.sub, '');
  assert.equal(describe(P('paused', radio.attributes), 'K', 'h', 'de').live, false);
  assert.equal(describe(P('playing', { media_title: 'Solo' }), 'K', 'h', 'de').sub, '');
});

test('progress: extrapolates while playing, clamps, null without duration', () => {
  const now = Date.parse('2026-10-10T18:30:00Z');
  const a = { media_duration: 200, media_position: 50, media_position_updated_at: '2026-10-10T18:29:30Z' };
  assert.deepEqual(progress(P('playing', a), now), { pos: 80, dur: 200, pct: 40 });
  assert.deepEqual(progress(P('paused', a), now), { pos: 50, dur: 200, pct: 25 });
  assert.equal(progress(P('playing', { ...a, media_position: 190 }), now).pos, 200);
  assert.equal(progress(P('playing', { media_position: 5 }), now), null);
});

test('i18n: all music keys exist in de and en', () => assert.deepEqual(missingKeys('music.'), []));

test('notSetUp: no speakers source and no own player; the text exists in de and en', async () => {
  const { notSetUp } = await import('./music.js'), { t } = await import('./i18n.js');
  assert.equal(notSetUp({ speakers: null }, undefined), true);
  assert.equal(notSetUp({}, ''), true);
  assert.equal(notSetUp({ speakers: 'sensor.s' }, undefined), false);
  assert.equal(notSetUp({ speakers: null }, 'media_player.x'), false);
  assert.equal(t('common.notSetUp', null, 'en'), 'Not set up yet – Settings → OpenVoiceDisplay → Features');
  assert.equal(t('common.notSetUp', null, 'de'), 'Noch nicht eingerichtet – Einstellungen → OpenVoiceDisplay → Funktionen'); // german-ok
});

test('speakerOrder: speakers in the area of the display first, otherwise as configured', () => {
  const sp = [{ id: 'mp.kitchen' }, { id: 'mp.living' }, { id: 'mp.bath' }, { id: 'mp.living2' }];
  const hass = {
    entities: { 'mp.kitchen': { area_id: 'kitchen' }, 'mp.living': { device_id: 'd1' }, 'mp.bath': {}, 'mp.living2': { area_id: 'living' } },
    devices: { d1: { area_id: 'living' }, echo: { area_id: 'living' } },
  };
  assert.deepEqual(speakerOrder(sp, hass, 'echo').map(l => l.id), ['mp.living', 'mp.living2', 'mp.kitchen', 'mp.bath']);
  assert.deepEqual(speakerOrder(sp, hass, 'unknown').map(l => l.id), sp.map(l => l.id));
  assert.deepEqual(speakerOrder(sp, {}, 'echo').map(l => l.id), sp.map(l => l.id));
});
