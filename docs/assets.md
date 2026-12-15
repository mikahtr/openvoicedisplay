# Bundled assets — origin and licences

The background photo is described here in detail. The complete list of bundled material (fonts, icons, the alarm sound, vendored libraries) with sources and licence texts is [NOTICE](../NOTICE) (copied into the package).

## Default background: `frontend/cards/assets/background.jpg`
- **Photo:** "Grünblättrige Pflanze" by **Josefin** ([@josefin](https://unsplash.com/@josefin)),
  https://unsplash.com/photos/WS5yjFjycNY — a free Unsplash photo (not Unsplash+). Checked on 2026-10-15.
- **Licence:** [Unsplash License](https://unsplash.com/license): copy, modify, distribute and use, also commercially, free of
  charge, no attribution required (we credit anyway). Not allowed: selling unaltered copies as such, or compiling Unsplash
  photos into a similar/competing service. Shipping one edited image as a product background is covered.
- **Not under the AGPL:** the photo stays under the Unsplash License. Forks and copies of this repository receive it
  under that licence.
- **Modifications:** cropped to 16:10 (78 % of the width, x 0.182, y 0.128) so that every border shows leaves, colour-graded
  towards the look of the original design, and blurred. Made once, outside the repository.

## Other assets
Also bundled: the font Inter (OFL-1.1), the alarm sound `frontend/sounds/alarm.mp3` (Android Open Source Project, Apache-2.0),
icons (Material Design Icons under the Pictogrammers Free License, Material Icons and Home Assistant weather icons under
Apache-2.0, Lucide under ISC with Feather parts under MIT) and map libraries (vector-tile, pbf, point-geometry).
[NOTICE](../NOTICE) is the complete list. Map data at runtime: © OpenStreetMap contributors, OpenMapTiles, OpenFreeMap
(attribution shown on the map); radar: Deutscher Wetterdienst; photos in the visual card: Wikimedia Commons with author and
licence from the file metadata.

## Brand images: [custom_components/openvoicedisplay/brand/icon.png](../custom_components/openvoicedisplay/brand/icon.png) and others
`icon.png`, `logo.png`, `dark_logo.png` and their `@2x` versions are our own work: a display frame with a sound ripple,
drawn as plain geometry. The wordmark "OpenVoiceDisplay" is Inter (OFL-1.1) converted to paths. The SVG sources are in
[docs/brand/icon.svg](brand/icon.svg), [logo.svg](brand/logo.svg), [dark_logo.svg](brand/dark_logo.svg). Like the name, they are not under the AGPL (see [TRADEMARKS.md](../TRADEMARKS.md)).

## README images — `docs/images/`
The screens are rendered by the card rig with its made-up English sample data (`cd tools/rig && node rig.mjs defaults --filter readme-`,
scenarios `readme-*` in `tools/rig/scenarios.mjs`, device pixel ratio 2) and saved as 1200 px JPEG. `hero.png` puts the
`readme-clock` screenshot into a plain drawn tablet frame with a shadow (no third-party device
artwork). They show the default background above (same Unsplash licence) and the bundled font and icons.
`profile.jpg` contains "Tour Eiffel vue du Champ-de-Mars" by Jebulon,
https://commons.wikimedia.org/wiki/File:Tour_Eiffel_vue_du_Champ-de-Mars.jpg, released under CC0 1.0 (public domain
dedication), a daytime view. The rig serves it from `tools/rig/photos/eiffel-tower.jpg` (960 px wide).
