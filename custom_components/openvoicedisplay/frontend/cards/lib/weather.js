// SPDX-License-Identifier: AGPL-3.0-only
/* Weather: icons, condition texts, weather model, rain sentence, calendar colour (pure, re-exported by ../base.js).
   Icon paths (17×17 viewBox): Home Assistant frontend weather icons (home-assistant/frontend, Apache-2.0, see NOTICE);
   fog, hail and sleet parts are own additions. */
import { tokens } from './tokens.js';
import { t } from '../i18n.js';

/* icon parts: [css class, path] */
const PARTS = {"sunny": [["sun", "M4.6 8.5a3.9 3.9 0 1 0 7.8 0a3.9 3.9 0 1 0 -7.8 0"], ["sun", "M7.825 1.275A0.675 0.675 0 0 1 9.175 1.275L9.175 2.525A0.675 0.675 0 0 1 7.825 2.525Z"], ["sun", "M13.132 2.914A0.675 0.675 0 0 1 14.086 3.868L13.202 4.752A0.675 0.675 0 0 1 12.248 3.798Z"], ["sun", "M15.725 7.825A0.675 0.675 0 0 1 15.725 9.175L14.475 9.175A0.675 0.675 0 0 1 14.475 7.825Z"], ["sun", "M14.086 13.132A0.675 0.675 0 0 1 13.132 14.086L12.248 13.202A0.675 0.675 0 0 1 13.202 12.248Z"], ["sun", "M9.175 15.725A0.675 0.675 0 0 1 7.825 15.725L7.825 14.475A0.675 0.675 0 0 1 9.175 14.475Z"], ["sun", "M3.868 14.086A0.675 0.675 0 0 1 2.914 13.132L3.798 12.248A0.675 0.675 0 0 1 4.752 13.202Z"], ["sun", "M1.275 9.175A0.675 0.675 0 0 1 1.275 7.825L2.525 7.825A0.675 0.675 0 0 1 2.525 9.175Z"], ["sun", "M2.914 3.868A0.675 0.675 0 0 1 3.868 2.914L4.752 3.798A0.675 0.675 0 0 1 3.798 4.752Z"]], "moon": [["moon", "m 13.502891,11.382935 c -1.011285,1.859223 -2.976664,3.121381 -5.2405751,3.121381 -3.289929,0 -5.953329,-2.663833 -5.953329,-5.9537625 0,-2.263911 1.261724,-4.228856 3.120948,-5.240575 -0.452782,0.842738 -0.712753,1.806363 -0.712753,2.832381 0,3.289928 2.663833,5.9533275 5.9533291,5.9533275 1.026017,0 1.989641,-0.259969 2.83238,-0.712752"]], "pcn": [["moon", "m14.981 4.2112c0 1.9244-1.56 3.4844-3.484 3.4844-1.9244 0-3.4844-1.56-3.4844-3.4844s1.56-3.484 3.4844-3.484c1.924 0 3.484 1.5596 3.484 3.484"]], "pcd": [["sun", "m14.981 4.2112c0 1.9244-1.56 3.4844-3.484 3.4844-1.9244 0-3.4844-1.56-3.4844-3.4844s1.56-3.484 3.4844-3.484c1.924 0 3.484 1.5596 3.484 3.484"]], "cloud": [["cloud-back", "m3.8863 5.035c-0.54892 0.16898-1.04 0.46637-1.4372 0.8636-0.63077 0.63041-1.0206 1.4933-1.0206 2.455 0 1.9251 1.5589 3.4682 3.4837 3.4682h6.9688c1.9251 0 3.484-1.5981 3.484-3.5232 0-1.9251-1.5589-3.5232-3.484-3.5232h-1.0834c-0.25294-1.6916-1.6986-2.9083-3.4463-2.9083-1.7995 0-3.2805 1.4153-3.465 3.1679"], ["cloud-front", "m4.1996 7.6995c-0.33902 0.10407-0.64276 0.28787-0.88794 0.5334-0.39017 0.38982-0.63147 0.92322-0.63147 1.5176 0 1.1896 0.96414 2.1431 2.1537 2.1431h4.3071c1.1896 0 2.153-0.98742 2.153-2.1777 0-1.1896-0.96344-2.1777-2.153-2.1777h-0.66992c-0.15593-1.0449-1.0499-1.7974-2.1297-1.7974-1.112 0-2.0274 0.87524-2.1417 1.9586"]], "rain": [["rain", "m5.2852 14.734c-0.22401 0.24765-0.57115 0.2988-0.77505 0.11395-0.20391-0.1845-0.18732-0.53481 0.036689-0.78281 0.14817-0.16298 0.59126-0.32914 0.87559-0.42369 0.12453-0.04092 0.22684 0.05186 0.19791 0.17956-0.065617 0.2921-0.18732 0.74965-0.33514 0.91299"], ["rain", "m11.257 14.163c-0.22437 0.24765-0.57115 0.2988-0.77505 0.11395-0.2039-0.1845-0.18768-0.53481 0.03669-0.78281 0.14817-0.16298 0.59126-0.32914 0.8756-0.42369 0.12453-0.04092 0.22684 0.05186 0.19791 0.17956-0.06562 0.2921-0.18732 0.74965-0.33514 0.91299"], ["rain", "m8.432 15.878c-0.15452 0.17039-0.3937 0.20567-0.53446 0.07867-0.14041-0.12735-0.12876-0.36865 0.025753-0.53975 0.10195-0.11218 0.40711-0.22684 0.60325-0.29175 0.085725-0.02858 0.15628 0.03563 0.13652 0.12382-0.045508 0.20108-0.12912 0.51647-0.23107 0.629"], ["rain", "m7.9991 14.118c-0.19226 0.21237-0.49001 0.25612-0.66499 0.09737-0.17462-0.15804-0.16051-0.45861 0.03175-0.67098 0.12665-0.14005 0.50729-0.28293 0.75071-0.36336 0.10689-0.03563 0.19473 0.0441 0.17004 0.15346-0.056092 0.25082-0.16051 0.64347-0.28751 0.78352"]], "pour": [["rain", "m10.648 16.448c-0.19226 0.21449-0.49001 0.25894-0.66499 0.09878-0.17498-0.16016-0.16087-0.4639 0.03175-0.67874 0.12665-0.14146 0.50694-0.2854 0.75071-0.36724 0.10689-0.03563 0.19473 0.0448 0.17004 0.15558-0.05645 0.25365-0.16051 0.65017-0.28751 0.79163"], ["rain", "m5.9383 16.658c-0.22437 0.25012-0.5715 0.30162-0.77505 0.11501-0.20391-0.18627-0.18768-0.54046 0.036689-0.79093 0.14817-0.1651 0.59126-0.33267 0.87559-0.42827 0.12418-0.04127 0.22648 0.05221 0.19791 0.18168-0.065617 0.29528-0.18732 0.75741-0.33514 0.92251"]], "wind": [["cloud-back", "m 13.59616,15.30968 c 0,0 -0.09137,-0.0071 -0.250472,-0.0187 -0.158045,-0.01235 -0.381353,-0.02893 -0.64382,-0.05715 -0.262466,-0.02716 -0.564444,-0.06385 -0.877358,-0.124531 -0.156986,-0.03034 -0.315383,-0.06844 -0.473781,-0.111478 -0.157691,-0.04551 -0.313266,-0.09842 -0.463902,-0.161219 l -0.267406,-0.0949 c -0.09984,-0.02646 -0.205669,-0.04904 -0.305153,-0.06738 -0.193322,-0.02716 -0.3838218,-0.03316 -0.5640912,-0.02011 -0.3626556,0.02611 -0.6847417,0.119239 -0.94615,0.226483 -0.2617611,0.108656 -0.4642556,0.230364 -0.600075,0.324203 -0.1358195,0.09419 -0.2049639,0.160514 -0.2049639,0.160514 0,0 0.089958,-0.01623 0.24765,-0.04445 0.1559278,-0.02575 0.3764139,-0.06174 0.6367639,-0.08714 0.2596444,-0.02646 0.5591527,-0.0441 0.8678333,-0.02328 0.076905,0.0035 0.1538111,0.01658 0.2321278,0.02293 0.077611,0.01058 0.1534581,0.02893 0.2314221,0.04022 0.07267,0.01834 0.1397,0.03986 0.213078,0.05644 l 0.238125,0.08925 c 0.09207,0.03281 0.183444,0.07055 0.275872,0.09878 0.09243,0.0261 0.185208,0.05327 0.277636,0.07161 0.184856,0.0388 0.367947,0.06174 0.543983,0.0702 0.353131,0.01905 0.678745,-0.01341 0.951442,-0.06456 0.27305,-0.05292 0.494595,-0.123119 0.646642,-0.181681 0.152047,-0.05785 0.234597,-0.104069 0.234597,-0.104069"], ["cloud-back", "m 4.7519154,13.905801 c 0,0 0.091369,-0.0032 0.2511778,-0.0092 0.1580444,-0.0064 0.3820583,-0.01446 0.6455833,-0.03281 0.2631722,-0.01729 0.5662083,-0.04269 0.8812389,-0.09137 0.1576916,-0.02434 0.3175,-0.05609 0.4776611,-0.09384 0.1591027,-0.03951 0.3167944,-0.08643 0.4699,-0.14358 l 0.2702277,-0.08467 c 0.1008945,-0.02222 0.2074334,-0.04127 0.3072695,-0.05574 0.1943805,-0.01976 0.3848805,-0.0187 0.5651499,0.0014 0.3608917,0.03951 0.67945,0.144639 0.936625,0.261761 0.2575278,0.118534 0.4554364,0.247297 0.5873754,0.346781 0.132291,0.09913 0.198966,0.168275 0.198966,0.168275 0,0 -0.08925,-0.01976 -0.245886,-0.05397 C 9.9423347,14.087088 9.7232597,14.042988 9.4639681,14.00736 9.2057347,13.97173 8.9072848,13.94245 8.5978986,13.95162 c -0.077258,7.06e-4 -0.1541638,0.01058 -0.2328333,0.01411 -0.077964,0.0078 -0.1545166,0.02328 -0.2331861,0.03175 -0.073025,0.01588 -0.1404055,0.03422 -0.2141361,0.04798 l -0.2420055,0.08008 c -0.093486,0.02963 -0.1859139,0.06421 -0.2794,0.0889 C 7.3028516,14.23666 7.2093653,14.2603 7.116232,14.27512 6.9303181,14.30722 6.7465209,14.3231 6.5697792,14.32486 6.2166487,14.33046 5.8924459,14.28605 5.6218654,14.224318 5.3505793,14.161565 5.1318571,14.082895 4.9822793,14.01869 4.8327015,13.95519 4.7519154,13.905801 4.7519154,13.905801"]], "snow": [["snow", "m 8.4319893,15.348341 c 0,0.257881 -0.209197,0.467079 -0.467078,0.467079 -0.258586,0 -0.46743,-0.209198 -0.46743,-0.467079 0,-0.258233 0.208844,-0.467431 0.46743,-0.467431 0.257881,0 0.467078,0.209198 0.467078,0.467431"], ["snow", "m 11.263878,14.358553 c 0,0.364067 -0.295275,0.659694 -0.659695,0.659694 -0.364419,0 -0.6596937,-0.295627 -0.6596937,-0.659694 0,-0.364419 0.2952747,-0.659694 0.6596937,-0.659694 0.36442,0 0.659695,0.295275 0.659695,0.659694"], ["snow", "m 5.3252173,13.69847 c 0,0.364419 -0.295275,0.660047 -0.659695,0.660047 -0.364067,0 -0.659694,-0.295628 -0.659694,-0.660047 0,-0.364067 0.295627,-0.659694 0.659694,-0.659694 0.36442,0 0.659695,0.295627 0.659695,0.659694"]], "bolt": [["sun", "m 9.9252695,10.935875 -1.6483986,2.341014 1.1170184,0.05929 -1.2169864,2.02141 3.0450261,-2.616159 H 9.8864918 L 10.97937,11.294651 10.700323,10.79794 h -0.508706 l -0.2663475,0.137936"]], "fogCloud": [["fog-b", "m3.8863 4.435c-0.54892 0.16898-1.04 0.46637-1.4372 0.8636-0.63077 0.63041-1.0206 1.4933-1.0206 2.455 0 1.9251 1.5589 3.4682 3.4837 3.4682h6.9688c1.9251 0 3.484-1.5981 3.484-3.5232 0-1.9251-1.5589-3.5232-3.484-3.5232h-1.0834c-0.25294-1.6916-1.6986-2.9083-3.4463-2.9083-1.7995 0-3.2805 1.4153-3.465 3.1679"], ["fog-f", "m4.1996 7.099c-0.33902 0.10407-0.64276 0.28787-0.88794 0.5334-0.39017 0.38982-0.63147 0.92322-0.63147 1.5176 0 1.1896 0.96414 2.1431 2.1537 2.1431h4.3071c1.1896 0 2.153-0.98742 2.153-2.1777 0-1.1896-0.96344-2.1777-2.153-2.1777h-0.66992c-0.15593-1.0449-1.0499-1.7974-2.1297-1.7974-1.112 0-2.0274 0.87524-2.1417 1.9586"]], "fog": [["cloud-front", "M2.225 8.6h8.15a0.625 0.625 0 0 1 0 1.25h-8.15a0.625 0.625 0 0 1 0 -1.25Z"], ["cloud-front", "M6.025 11.1h9.15a0.625 0.625 0 0 1 0 1.25h-9.15a0.625 0.625 0 0 1 0 -1.25Z"], ["cloud-front", "M3.425 13.6h7.35a0.625 0.625 0 0 1 0 1.25h-7.35a0.625 0.625 0 0 1 0 -1.25Z"]], "hail": [["ice", "M5.896 14.775L4.9 15.35L3.904 14.775L3.904 13.625L4.9 13.05L5.896 13.625Z"], ["ice", "M9.496 16.275L8.5 16.85L7.504 16.275L7.504 15.125L8.5 14.55L9.496 15.125Z"], ["ice", "M13.096 14.775L12.1 15.35L11.104 14.775L11.104 13.625L12.1 13.05L13.096 13.625Z"]], "sleet": [["rain", "M5.6 13.35c.5 .75 1 1.35 1 1.85a1 1 0 0 1-2 0c0-.5.5-1.1 1-1.85z"], ["flake", "M10.75 13.35A0.25 0.25 0 0 1 11.25 13.35L11.25 15.85A0.25 0.25 0 0 1 10.75 15.85Z"], ["flake", "M11.958 13.758A0.25 0.25 0 0 1 12.208 14.192L10.042 15.442A0.25 0.25 0 0 1 9.792 15.008Z"], ["flake", "M12.208 15.008A0.25 0.25 0 0 1 11.958 15.442L9.792 14.192A0.25 0.25 0 0 1 10.042 13.758Z"]]};
const CLOUDY = ['partlycloudy', 'cloudy', 'windy', 'windy-variant', 'hail', 'rainy', 'snowy', 'snowy-rainy', 'pouring', 'lightning', 'lightning-rainy'];
const RAINY = ['rainy', 'pouring', 'lightning-rainy'];

/**
 * Weather icon as SVG markup (viewBox 0 0 17 17).
 * @param {string} state HA weather condition (`sunny`, `clear-night`, `partlycloudy`, `rainy` …)
 * @param {number|string} size number → width/height attributes, string (CSS length) → inline style
 * @param {Object} [o]
 * @param {boolean} [o.night] night variants (partly cloudy with moon)
 * @param {boolean} [o.sunAtNight] `sunny` at night drawn as moon
 * @param {boolean} [o.wind] wind lines for windy states (default true)
 * @param {string} [o.cls] class of the svg (default `wi`)
 * @returns {string}
 */
export function icon(state, size, o = {}) {
  const P = PARTS, parts = [], night = !!o.night;
  if (state === 'sunny') parts.push(...(night && o.sunAtNight ? P.moon : P.sunny));
  if (state === 'clear-night') parts.push(...P.moon);
  if (state === 'partlycloudy') parts.push(...(night ? P.pcn : P.pcd));
  if (CLOUDY.indexOf(state) >= 0) parts.push(...P.cloud);
  if (state === 'fog') parts.push(...P.fogCloud, ...P.fog);
  if (state === 'hail') parts.push(...P.hail);
  if (state === 'snowy-rainy') parts.push(...P.sleet);
  if (RAINY.indexOf(state) >= 0) parts.push(...P.rain);
  if (state === 'pouring') parts.push(...P.pour);
  if (o.wind !== false && (state === 'windy' || state === 'windy-variant')) parts.push(...P.wind);
  if (state === 'snowy') parts.push(...P.snow);
  if (state === 'lightning' || state === 'lightning-rainy') parts.push(...P.bolt);
  const dim = typeof size === 'number' ? 'width="' + size + '" height="' + size + '"' : 'style="width:' + size + ';height:' + size + '"';
  return '<svg class="' + (o.cls || 'wi') + '" viewBox="0 0 17 17" ' + dim + '>' + parts.map(p => '<path class="' + p[0] + '" d="' + p[1] + '"/>').join('') + '</svg>';
}

/**
 * CSS fill rules for the icon parts below `sel`.
 * @param {string} sel CSS selector of the svg (e.g. `.wi`)
 * @param {Object} [f] overrides: sun, moon, cloudBack, cloudFront, rain (CSS colours); snowOutline: snow flakes with outline
 * @returns {string}
 */
export const iconCss = (sel, f = {}) => {
  const v = Object.assign({ sun: tokens.sun, moon: tokens.moon, cloudBack: tokens.cloudBack, cloudFront: tokens.cloudFront, rain: tokens.rain }, f);
  return sel + ' .sun{fill:' + v.sun + '}' + sel + ' .moon{fill:' + v.moon + '}' + sel + ' .cloud-back{fill:' + v.cloudBack + '}' + sel + ' .cloud-front{fill:' + v.cloudFront + '}' + sel + ' .rain{fill:' + v.rain + '}'
    + sel + ' .fog-b{fill:color-mix(in srgb,' + v.cloudBack + ' 74%,#000)}' + sel + ' .fog-f{fill:color-mix(in srgb,' + v.cloudFront + ' 74%,#000)}'
    + sel + ' .ice{fill:color-mix(in srgb,' + v.rain + ' 30%,' + v.cloudFront + ')}' + sel + ' .flake{fill:' + v.cloudFront + '}'
    + sel + ' .snow{fill:' + v.cloudFront + (f.snowOutline ? ';stroke:' + v.cloudBack + ';stroke-width:1;paint-order:stroke' : '') + '}';
};

/**
 * Condition text: Home Assistant's own translation (`hass.localize`, the same table the weather entity state uses; works for
 * any condition string, so forecast conditions too). Used only when HA speaks the card's language; otherwise, or when HA
 * returns nothing, our fallback table. Unknown state → ''.
 * @param {string} state
 * @param {string} lang
 * @param {{language?: string, localize?: (key: string) => string}} [hass]
 * @returns {string}
 */
export const conditionText = (state, lang, hass) => {
  if (hass && typeof hass.localize === 'function' && String(hass.language || '').slice(0, 2).toLowerCase() === lang) {
    const ha = hass.localize('component.weather.entity_component._.state.' + state);
    if (ha) return ha;
  }
  const key = 'cond.' + state, s = t(key, null, lang);
  return s === key ? '' : s;
};

/**
 * @typedef {Object} Hour
 * @property {Date} time start of the hour (`isNow`: now)
 * @property {number} temp in the weather entity's unit
 * @property {string} cond HA condition
 * @property {number} p precipitation probability %
 * @property {boolean} wet rain hour (openvoicedisplay weather source decides: provider shows a rain symbol)
 * @property {number|null} gust in the weather entity's wind unit
 * @property {boolean} [isNow] the leading point built from the current weather
 */
/**
 * @typedef {Object} WeatherModel
 * @property {string} state current condition
 * @property {number|null} temp current temperature
 * @property {Hour[]} hours from the current hour on; first item is a „now“ point when the forecast starts later
 * @property {Object[]} daily raw `daily` attribute of the weather sensor (`t, c, max, min, mm …`)
 * @property {Object|undefined} sun state object of `sun.sun`
 * @property {{temp: string, wind: string}} units units of the temperatures and wind speeds (attribute `units`; °C and km/h
 *   for a sensor without it)
 * @property {string} attribution attribution of the weather entity ('' without one)
 */
/**
 * Weather model from the openvoicedisplay weather sensor (attributes `now`, `hourly`, `daily`).
 * @param {Object} hass
 * @param {Date} now
 * @param {string|null} entityId weather sensor (from sources().weather); null/missing → empty model
 * @returns {WeatherModel}
 */
export function weatherModel(hass, now, entityId) {
  const S = entityId ? hass.states[entityId] : null, a = (S && S.attributes) || {}, J = a.now || {};
  const fc = (Array.isArray(a.hourly) ? a.hourly : []).map(h => ({ time: new Date(h.t), temp: Number(h.temp), cond: h.c, p: Number(h.p) || 0, wet: !!h.wet, gust: h.gust == null ? null : Number(h.gust) }))
    .filter(h => !isNaN(h.time) && !isNaN(h.temp) && h.time.getTime() > now.getTime() - 3600e3);
  const state = J.c || (fc[0] ? fc[0].cond : 'cloudy');
  const temp = J.temp != null ? Number(J.temp) : (fc[0] ? fc[0].temp : null);
  const pNow = J.p != null ? Number(J.p) : NaN;
  let hours = fc;
  if (temp != null && (!fc.length || fc[0].time > now)) hours = [{ time: now, temp: temp, cond: state, p: isNaN(pNow) ? (fc[0] ? fc[0].p : 0) : pNow, wet: !!J.wet, gust: fc[0] ? fc[0].gust : null, isNow: true }].concat(fc);
  const units = Object.assign({ temp: '°C', wind: 'km/h' }, a.units || {});
  return { state, temp, hours, daily: Array.isArray(a.daily) ? a.daily : [], sun: hass.states['sun.sun'], units, attribution: typeof a.attribution === 'string' ? a.attribution : '' };
}

/* wind speed units of Home Assistant in km/h */
const KMH_PER = { 'km/h': 1, 'm/s': 3.6, 'mph': 1.609344, 'kn': 1.852, 'ft/s': 1.09728 };

/**
 * Wind speed given in km/h, converted to `unit` (a unit Home Assistant does not know → unchanged).
 * @param {number} kmh
 * @param {string} unit
 * @returns {number}
 */
export const fromKmh = (kmh, unit) => kmh / (KMH_PER[unit] || 1);

/**
 * Night sky? `sun.sun` below horizon, without sun entity 20:00–7:00 (replaces `istNacht`).
 * @param {WeatherModel} wm
 * @param {import('./time.js').TimeHelpers} z
 * @param {Date} now
 * @returns {boolean}
 */
export const isNight = (wm, z, now) => wm.sun ? wm.sun.state === 'below_horizon' : (z.hour(now) >= 20 || z.hour(now) < 7);

/**
 * @typedef {Object} RainSentence
 * @property {string} head main sentence (“Rain until about 5 pm.”)
 * @property {string} sub temperature sentence
 * @property {string|null} chip short rain chip (“3.2 mm today”, “14–17 h · 60 %”) or null when dry
 * @property {number} gust strongest gust in the window (0 = none)
 * @property {Hour[]} win the hours the sentence covers
 */
/**
 * Rain sentence for the weather view and the clock panel: rest of today; from 19:00 until
 * tomorrow 12:00. A single dry hour does not split a rain spell.
 * @param {Hour[]} hours WeatherModel.hours
 * @param {Date} now
 * @param {import('./time.js').TimeHelpers} z
 * @param {number} dayMM today's precipitation (mm) from `daily`, 0 if unknown
 * @param {{max: number}|null} tomorrow tomorrow's daily item (adds “tomorrow up to …°” in the evening), or null
 * @param {string} lang
 * @returns {RainSentence}
 */
export function rainSentence(hours, now, z, dayMM, tomorrow, lang) {
  const tr = (key, vars) => t(key, vars, lang);
  const r0 = Math.round, today = z.dayKey(now), late = z.hour(now) >= 19;
  const mmFmt = x => (x < 0.95 ? x.toFixed(1) : x.toFixed(x < 10 ? 1 : 0)).replace('.', tr('num.decimal'));
  const win = [];
  for (const h of hours) {
    const k = z.dayKey(h.time);
    if (!late && k !== today) break;
    if (late && k > today && z.hour(h.time) >= 12) break;
    win.push(h);
  }
  if (!win.length) return { head: tr('rain.loading'), sub: '', chip: null, gust: 0, win };
  const sp = [];
  let cur = null, gap = 0;
  win.forEach((h, i) => {
    if (h.wet) { if (cur && gap <= 1) { cur.end = i; cur.p = Math.max(cur.p, h.p); cur.hard = cur.hard || h.cond === 'pouring'; } else { cur = { start: i, end: i, p: h.p, hard: h.cond === 'pouring' }; sp.push(cur); } gap = 0; }
    else if (cur) gap++;
  });
  const hourOf = i => z.hour(win[i].time), untilOf = i => (z.hour(win[i].time) + 1) % 24;
  const at = i => tr('rain.hour', { h: hourOf(i) }), until = i => tr('rain.hour', { h: untilOf(i) });
  const pmax = Math.max.apply(null, [0].concat(sp.map(s => s.p))), hard = sp.some(s => s.hard);
  let head, chip = null;
  if (sp.length && sp[0].start === 0) {
    const s = sp[0];
    head = s.end >= win.length - 1 ? tr(late ? 'rain.untilNoon' : 'rain.untilEvening') : tr('rain.until', { t: until(s.end) });
    if (sp.length > 1) head = tr('rain.untilShowers', { t: until(s.end) });
    chip = !late && dayMM > 0 ? tr('rain.mmToday', { mm: mmFmt(dayMM) }) : tr(late ? 'rain.pctNoon' : 'rain.pctToday', { p: pmax });
  } else if (sp.length) {
    const s = sp[0], last = sp[sp.length - 1];
    const kind = tr(hard ? 'rain.kindHeavy' : pmax < 50 ? 'rain.kindMaybe' : 'rain.kind');
    head = sp.length >= 2 ? tr('rain.dryUntilShowers', { t: at(s.start) }) : tr('rain.dryUntil', { t: at(s.start), kind });
    chip = tr('rain.range', { from: hourOf(s.start), to: untilOf(last.end), p: pmax });
  } else head = tr(late ? 'rain.dryNoon' : 'rain.dryToday');
  const temps = win.map(h => h.temp);
  let sub;
  if (late) {
    const night = win.filter(h => { const x = z.hour(h.time); return x >= 22 || x < 8; });
    const nn = night.length ? night : win;
    const low = Math.min.apply(null, nn.map(h => h.temp));
    const clear = night.filter(h => h.cond === 'clear-night').length > night.length / 2;
    sub = tr(clear ? 'rain.nightClear' : 'rain.night', { low: r0(low) }) + (tomorrow ? tr('rain.tomorrowMax', { max: r0(tomorrow.max) }) : tr('rain.end'));
  } else {
    const iMax = temps.indexOf(Math.max.apply(null, temps));
    sub = tr('rain.day', { max: r0(temps[iMax]), t: at(iMax), eve: r0(temps[temps.length - 1]) });
  }
  const gusts = win.map(h => h.gust).filter(g => g != null);
  return { head, sub, chip, gust: gusts.length ? Math.max.apply(null, gusts) : 0, win };
}

/**
 * Colour of a calendar event (`color` from the openvoicedisplay calendar sensor), else tokens.calendarDefault.
 * @param {{color?: string}} e
 * @returns {string}
 */
export const calendarColor = e => (e && e.color) || tokens.calendarDefault;
