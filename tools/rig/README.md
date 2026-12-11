# Card rig

Renders the stage cards (`custom_components/openvoicedisplay/frontend/cards/*.js`) and the panel pages in headless Chromium
with a frozen `hass` object, a mocked `window.openvoicedisplay` and a fixed time (10.10.2026 20:30 Europe/Berlin). The network is
blocked. No Home Assistant is needed.

## Setup (once)

    cd tools/rig && npm ci && npx playwright install chromium

Node >= 22. `node_modules/` and `out/` are git-ignored.

## Run

    node rig.mjs defaults   # cards with default options, language en -> out/defaults/<scenario>.png (review by eye)
    node rig.mjs matrix     # screen matrix -> out/matrix/<scenario>-<lang>-<size>.png, exit 1 on a layout problem
    node rig.mjs checks     # interaction checks (checks.mjs), exit 1 on failure
    node setup.mjs          # panel setup page -> out/setup/<scenario>-<lang>-<size>.png
    node settings.mjs       # panel settings view with a mocked options flow (settings-flow.json) -> out/settings/

Options of `rig.mjs`: `--new DIR` (folder with `cards/`, default: the frontend of this repo), `--filter a,b` (scenario names
containing `a` or `b`, `=name` is exact), `--out DIR`. `setup.mjs` and `settings.mjs` take `--out` and `--filter` as well.
`RIG_JOBS=n` sets the number of parallel browsers of the matrix (default 4, about 1.5 min).

## Scenarios

`scenarios.mjs` holds the data in the keys the cards read (weather `now`, calendar `events` with `start/end/title`, display data
`pattern` ...). Fields: `n` name, `card`, `mode`, `timers`, `mut` (JavaScript run on the mocked `hass`), `info`, `display`, `wait`,
`language`, `household`, `kiosk`, `viewport`.

- `defaults`: cards without options, plus the display-language cases (`display-*`: the kiosk browser is English and 12 h,
  the household language decides).
- `matrix`: a subset of the cards at Echo Show 5/8, tablet landscape and portrait, phone portrait and 1080p TV, in de and en.
  Each shot is checked for page overflow, text outside the viewport and console errors. Accepted findings go into `KNOWN`.

`page.html` is the rig page. It maps a scenario's card name to `cards/<name>.js` and the `openvoicedisplay-<name>-card` element.
The mock follows the panel (`frontend/openvoicedisplay-panel.js`): `openvoicedisplay.call` adds `device_id` only when the service
declares it (`hass.services` is built from `services.yaml`), the return time comes from `config.sources.return_seconds`, and
`<domain>/geocode { query, language }` answers `{ lat, lon, bb: [south, north, west, east] } | null`.

## Data

`fixtures.mjs` builds a neutral hass state (generic names, places, calendar titles, device ids) relative to the fixed time.
German texts in the scenarios are sample data for the de language. `RIG_PHOTOS=/dir` serves own files as `/photos/<file>` for display
data. `/photo.jpg` is a generated test photo.
