/* Anonymised hass fixture. Generated relative to `now`, so the rig needs no personal snapshot. Pure ES module (browser + Node). */

export const SOURCES = {
  weather: 'sensor.openvoicedisplay_weather',
  calendar: 'sensor.openvoicedisplay_calendar',
  speakers: 'sensor.openvoicedisplay_speakers',
  planner: 'sensor.openvoicedisplay_planner'
};
export const DEVICE_ID = 'rig-device-1';
const OVD_CONFIG = {
  home_view: 'clock', satellite: 'assist_satellite.rig_echo', mute: 'switch.rig_echo_mute', media_player: 'media_player.rig_echo_media_player',
  music_player: 'media_player.rig_echo_music', stt: 'sensor.rig_echo_stt', refresh: 'button.rig_echo_refresh'
};
export const SECOND_PLAYER = 'media_player.rig_room_2';

const st = (entity_id, state, attributes = {}) => ({ entity_id, state, attributes: { friendly_name: entity_id, ...attributes } });
const iso = d => d.toISOString();

export function makeSnapshot(now) {
  const hour = new Date(Math.ceil(now.getTime() / 3600e3) * 3600e3);
  const conds = ['partlycloudy', 'partlycloudy', 'cloudy', 'cloudy', 'rainy', 'cloudy', 'partlycloudy', 'sunny'];
  const hourly = Array.from({ length: 48 }, (_, i) => {
    const t = new Date(hour.getTime() + i * 3600e3);
    return { t: iso(t), c: conds[i % conds.length], temp: Math.round(18 - Math.abs(((i + 20) % 24) - 14) * 0.6), p: i % 8 === 4 ? 60 : 10, wet: i % 8 === 4, gust: 15 + (i % 5) * 5 };
  });
  const daily = Array.from({ length: 7 }, (_, i) => ({ t: iso(new Date(now.getTime() + i * 864e5)), c: conds[(i * 3) % conds.length], max: 19 - i, min: 10 - (i % 3), mm: i % 3 ? 0 : 2.4, p: 10 + i * 8 }));
  const day = (n, h, m = 0) => { const d = new Date(now.getTime() + n * 864e5); d.setHours(h, m, 0, 0); return d; };
  const colors = { Work: '#b18cff', Uni: '#7ed99b', Family: '#fdd93c', Birthdays: '#ff9f5a', Holidays: '#d4d4d4', Assistent: '#2dd4bf' };
  const ev = (start, end, title, location, color) => ({ start: iso(start), end: iso(end), title, location, color });
  const events = [
    { start: now.toISOString().slice(0, 10), end: iso(day(1, 0)).slice(0, 10), title: 'Any day task', location: '', color: colors.Work },
    ev(day(1, 8), day(1, 16, 30), 'Work', 'Main Street 1, Springfield', colors.Work),
    ev(day(2, 18), day(2, 19), 'Hairdresser', '', colors.Birthdays),
    ev(day(3, 8), day(3, 16, 30), 'Work', 'Main Street 1, Springfield', colors.Work),
    ev(day(4, 10), day(4, 12), 'Seminar', 'Room 2.04', colors.Uni),
    ev(day(5, 15), day(5, 17), 'Family visit', '', colors.Family),
    { start: day(6, 0).toISOString().slice(0, 10), end: day(7, 0).toISOString().slice(0, 10), title: 'Public holiday', location: '', color: colors.Holidays }
  ];
  const states = {
    [SOURCES.weather]: st(SOURCES.weather, iso(now), {
      now: { c: 'cloudy', temp: 19, p: 10, wet: false, feels_like: 18, humidity: 75, wind: 10, gust: 25, uv: 2 }, hourly, daily
    }),
    [SOURCES.calendar]: st(SOURCES.calendar, iso(now), { days: 10, colors, events }),
    [SOURCES.speakers]: st(SOURCES.speakers, '2', { speakers: [{ id: OVD_CONFIG.music_player, name: 'Living room' }, { id: SECOND_PLAYER, name: 'Study' }] }),
    [SOURCES.planner]: st(SOURCES.planner, '0', { chips: [] }),
    'sun.sun': st('sun.sun', 'below_horizon', { elevation: -10, azimuth: 300 }),
    /* image entities of the display agent's own photo (the card reads entity_picture) */
    'image.rig_photo': st('image.rig_photo', '1', { entity_picture: '/photo.jpg' }),
    'image.rig_readme_photo': st('image.rig_readme_photo', '1', { entity_picture: '/photos/eiffel-tower.jpg' }),
    [OVD_CONFIG.stt]: st(OVD_CONFIG.stt, 'Who wrote the Odyssey'),
    [OVD_CONFIG.mute]: st(OVD_CONFIG.mute, 'off'),
    'sensor.rig_echo_timer': st('sensor.rig_echo_timer', '0', { device_id: DEVICE_ID, timers: [], ringing: false }),
    'number.rig_echo_return_seconds': st('number.rig_echo_return_seconds', '15'),
    [OVD_CONFIG.music_player]: st(OVD_CONFIG.music_player, 'idle', {
      friendly_name: 'Living room', active_queue: 'q1', volume_level: 0.3, media_title: 'Example Song', media_artist: 'Example Artist', media_album_name: 'Example Album',
      media_duration: 215, media_position: 40, media_position_updated_at: iso(now), group_members: [], media_content_id: 'library://track/1'
    }),
    [SECOND_PLAYER]: st(SECOND_PLAYER, 'idle', { friendly_name: 'Study', active_queue: 'q2', volume_level: 0.2, group_members: [] })
  };
  const ent = (entity_id, extra = {}) => ({ entity_id, platform: 'openvoicedisplay', device_id: DEVICE_ID, ...extra });
  const entities = {
    'sensor.rig_echo_timer': ent('sensor.rig_echo_timer', { translation_key: 'timers' }),
    'number.rig_echo_return_seconds': ent('number.rig_echo_return_seconds', { translation_key: 'return_seconds' }),
    [SOURCES.weather]: ent(SOURCES.weather), [SOURCES.calendar]: ent(SOURCES.calendar),
    [OVD_CONFIG.music_player]: { entity_id: OVD_CONFIG.music_player, platform: 'music_assistant', device_id: 'rig-device-2' },
    [OVD_CONFIG.mute]: { entity_id: OVD_CONFIG.mute, platform: 'vaca', device_id: DEVICE_ID }
  };
  return {
    states, entities,
    config: { latitude: 51.5, longitude: 7.0, location_name: 'Home', time_zone: 'Europe/Berlin', language: 'de', unit_system: { temperature: '°C' } },
    locale: { language: 'de', number_format: 'language', time_format: 'language', date_format: 'language', time_zone: 'local', first_weekday: 'language' },
    themes: {}, selectedTheme: null, user: { id: 'rig-user', name: 'Rig', is_admin: true }, language: 'de',
    openvoicedisplay: { deviceId: DEVICE_ID, config: OVD_CONFIG, mode: 'normal', view: 'clock' }
  };
}
