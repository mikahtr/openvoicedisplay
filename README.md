<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/dark_logo.svg">
    <img src="docs/brand/logo.svg" alt="OpenVoiceDisplay" width="420">
  </picture>
</p>

<p align="center">
  <b>A screen for Home Assistant's voice assistant.</b><br>
  Answers, a clock, timers, weather and your calendar on any device with a browser.
</p>

<p align="center">
  <a href="https://github.com/mikahtr/openvoicedisplay/releases"><img src="https://img.shields.io/github/v/release/mikahtr/openvoicedisplay?include_prereleases&label=release" alt="Release"></a>
  <a href="https://github.com/mikahtr/openvoicedisplay/actions/workflows/ci.yml"><img src="https://github.com/mikahtr/openvoicedisplay/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://www.home-assistant.io/"><img src="https://img.shields.io/badge/Home%20Assistant-2026.10%2B-41BDF5?logo=homeassistant&logoColor=white" alt="Home Assistant 2026.10+"></a>
  <a href="https://hacs.xyz/docs/faq/custom_repositories/"><img src="https://img.shields.io/badge/HACS-custom%20repository-41BDF5" alt="HACS custom repository"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--only-blue" alt="License AGPL-3.0-only"></a>
</p>

<p align="center">
  <img src="docs/images/hero.png" alt="The OpenVoiceDisplay clock on a wall display and on a phone" width="820">
</p>

<p align="center">
  <a href="#screens">Screens</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#install">Install</a> ·
  <a href="#set-up">Set up</a> ·
  <a href="#devices">Devices</a> ·
  <a href="docs/configuration.md">Configuration</a> ·
  <a href="docs/privacy.md">Privacy</a>
</p>

OpenVoiceDisplay adds a screen and extra assistant features to Home Assistant's Assist. A satellite (microphone and speaker) still does the voice. OpenVoiceDisplay shows the answer, a clock, timers, weather and your calendar on any device with a browser: an old tablet, a wall panel, a phone, an Echo Show running LineageOS.

It works with the satellites, speech services and AI provider you already have in Home Assistant, and adds to Home Assistant's own voice features instead of replacing them.

> [!NOTE]
> **Version 0.46.0, an early project with one maintainer.** What has been checked:
>
> - The maintainer uses it daily with OpenAI and Tavily on an Android display that runs a modified VACA build.
> - Kiosk Satellite was found, added and paired in an Android emulator (2026-11-21).
> - A fresh Home Assistant 2026.11 install with OpenAI was checked on 2026-12-09, up to the first answer in Home Assistant's Assist dialog (no satellite, no display). Installing through HACS or the Marketplace was not checked.
>
> Anything marked "Not tested" below may not work. Please open an issue if it does not.

## Screens

| | |
| :---: | :---: |
| ![An answer on screen](docs/images/answer.jpg) | ![Weather](docs/images/weather.jpg) |
| Every spoken answer is also shown | Weather with the next hours and days |
| ![Calendar](docs/images/calendar.jpg) | ![Music](docs/images/music.jpg) |
| Calendar from Home Assistant's calendars | What is playing, on which speaker |
| ![Timers, alarms and reminders](docs/images/timers.jpg) | ![A timer rings](docs/images/ringing.jpg) |
| Timers, alarms and reminders | A timer rings, stop it by voice or touch |
| ![A chart as an answer](docs/images/trend.jpg) | ![A fact sheet as an answer](docs/images/profile.jpg) |
| The display agent can answer with a chart… | …or a fact sheet, a map, a photo, steps, a ranking |

All screens use made-up sample data. The cards scale from a 5-inch Echo Show to a TV, in landscape and portrait.

## How it works

```mermaid
flowchart LR
  S["Satellite<br/>microphone and speaker"] -- voice --> P
  subgraph HA["Home Assistant"]
    P["Assist pipeline<br/>speech-to-text, agent, text-to-speech"]
    O["OpenVoiceDisplay<br/>tools, timers, display agent"]
    P <--> O
  end
  P -- spoken answer --> S
  O -- views and answers --> D["Display<br/>any browser at /openvoicedisplay"]
```

The satellite and the display can be one device (an Android tablet running a satellite app and a kiosk browser) or two (a Voice PE next to a wall tablet). OpenVoiceDisplay adds tools to your conversation agent, so the agent can set alarms, show things and remember facts, and it keeps the display in step with what the satellite is doing.

| AI path | How far it has been checked |
| --- | --- |
| OpenAI | Used daily by the maintainer |
| Tavily web search | Used by the maintainer |
| Ollama and Wyoming (local) | Work through the same Home Assistant interfaces; a clean-install run is still to be done |
| Gemini, Anthropic | Not verified by the maintainer: covered by tests against Home Assistant's provider-neutral interfaces (`conversation`, `ai_task`, `stt`, `tts`), not run against the real service |

## What it does

- **Answers on screen.** Every spoken answer is also shown; an optional display agent picks a fitting view (weather, calendar, music, a map, a chart, a photo).
- **Clock as home screen.** Chips for running timers, the next event, rain and what is playing.
- **Timers, alarms, reminders.** Set by voice, ringing on the device, stopped by voice or touch. Night mode and screen brightness follow the room's light.
- **Works without an AI** for timers, stopping, the display and local device commands; with a conversation agent you also get memory, web search, a good-night routine (tomorrow's day, a wake-up suggestion, lights off).
- **Cost limit.** Tracks what the AI calls cost and steps down before a daily limit is reached.
- **Private by default.** Runs inside your Home Assistant, no telemetry; see [Privacy](#privacy).

German and English, one household. See [Limitations](#limitations).

## Install

You need Home Assistant 2026.10 or newer.

**HACS (recommended).** OpenVoiceDisplay is not in the HACS default list yet, so add it as a custom repository:

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mikahtr&repository=openvoicedisplay&category=integration)

Or by hand: install [HACS](https://hacs.xyz), open HACS, three-dot menu, **Custom repositories**, add `https://github.com/mikahtr/openvoicedisplay` with type **Integration**. Then search for **OpenVoiceDisplay**, download it and restart Home Assistant.

**Marketplace (Home Assistant 2026.11 or newer).** Settings, **Marketplace**, upper right **Add from link**, enter `mikahtr/openvoicedisplay` and select **Add**. The Marketplace asks you to connect your GitHub account once. Existing HACS custom repositories carry over when you update to 2026.11.

**Manual.** Download the [latest release](https://github.com/mikahtr/openvoicedisplay/releases), copy `custom_components/openvoicedisplay` into the `custom_components` folder of your Home Assistant configuration and restart Home Assistant.

## Set up

Words used below:

- **Satellite**: a device with a microphone and speaker that sends your voice to Home Assistant (an "Assist satellite").
- **Display**: a browser that shows `<your Home Assistant>/openvoicedisplay`. When it is linked to one OpenVoiceDisplay device, it is **paired** with that device.
- **OpenVoiceDisplay Speech**: an optional speech-to-text entity that OpenVoiceDisplay adds. It wraps a speech provider and ends a command itself. You can use Home Assistant Cloud or Wyoming instead; the setup page offers it with **Use recommended**.

You need speech-to-text and text-to-speech in Home Assistant (Home Assistant Cloud, Wyoming with Whisper and Piper, or OpenAI) and a satellite for voice. A conversation agent (an integration such as OpenAI, Gemini, Anthropic or Ollama) is optional and unlocks the AI features. A Tavily API key adds web search and pictures.

1. **Add the integration.** After the restart: Settings, Devices & services, **Add integration**, **OpenVoiceDisplay**, or use this button:

   [![Open your Home Assistant instance and start setting up OpenVoiceDisplay.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=openvoicedisplay)

   The dialog asks which conversation agent should answer questions (you can skip it and choose later), and shows the values it takes from Home Assistant (name, language, weather).
2. **Allow OpenVoiceDisplay on the agent.** Open the agent's integration in Settings, Devices & services, then the agent's settings, and tick **OpenVoiceDisplay** under **AI tools** (German UI: **KI-Tools**). It can only be ticked after OpenVoiceDisplay is set up. The setup page and a repair issue point to it. Skip this step if you use no AI.
3. **Add a satellite.** Add one to Home Assistant through its own integration (see [Devices](#devices)). OpenVoiceDisplay finds every Assist satellite that has no OpenVoiceDisplay device and offers it under Settings, Devices & services as **New device found**. Confirm it; name and area come from the satellite's device. You can also use **Add device** on the OpenVoiceDisplay integration.
4. **Open the display.** On the screen you want to use, open `<your Home Assistant>/openvoicedisplay`, or set it as the start page of your kiosk app. An administrator sees a setup page with rows for AI, speech, devices and weather/calendar, and a "Which device is this?" choice that lists the OpenVoiceDisplay devices without a display. Pick one. For speech, **Use recommended** sets up OpenVoiceDisplay Speech. A kiosk app can skip the question with `/openvoicedisplay?device=<name>` (name, entry id or entity id of the device).
5. **Ask something.** Say your wake word and ask "What time is it?" or "Set a timer for five minutes". The answer is spoken and shown on the display.

**Why pairing needs an administrator.** Listing the devices and linking a browser to one change how your Home Assistant is set up, so those two steps are admin-only. You need this once. After pairing, sign the display in as a user without administrator rights: a wall screen stays signed in all day, and an administrator session there gives anyone standing at it full control of Home Assistant. The display only has to stay signed in, with any user. A browser that is not paired and is not an administrator sees a notice instead of the setup page.

### Without a satellite

OpenVoiceDisplay devices are created from Assist satellites. Without one you can set up the AI and speech and use Home Assistant's own Assist dialog, but there is no display device yet. Timers need a satellite: if you ask for a timer in the Assist dialog in a browser, the assistant answers that it cannot set timers.

## Devices

A satellite app gives voice. OpenVoiceDisplay's panel gives the display. Which device does what:

| Device or app | Voice | Display | Timers ring | Shows timers | Status |
| --- | --- | --- | --- | --- | --- |
| [VACA](https://github.com/msp1974/ViewAssist_Companion_App) (Android, Apache-2.0; needs its integration from HACS) | yes | yes | yes, OpenVoiceDisplay rings through the timer signal of the VACA integration | OpenVoiceDisplay | One app, no overlay. A modified VACA build runs on the maintainer's Echo; the upstream app is not tested with OpenVoiceDisplay. [Setup](docs/devices/android.md#a-vaca-view-assist-companion-app) |
| [Ava](https://github.com/brownard/Ava) (Apache-2.0) with [FreeKiosk](https://github.com/RushB-fr/freekiosk) (MIT), Android | yes | yes | yes, Ava rings | OpenVoiceDisplay's chips | No extra Home Assistant integration, no overlay. Not tested. [Setup](docs/devices/android.md#b-ava--freekiosk) |
| [Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite) by jxlarrea (Android, CC BY-NC-ND) | yes | yes | yes, the app rings (keep "Enable timers" on) | the app's timer view and OpenVoiceDisplay's chips | Found, added and paired in an Android emulator on 2026-11-21. Ringing and stopping were not checked. It draws its own voice overlay over OpenVoiceDisplay. [Setup](docs/devices/android.md#c-kiosk-satellite) |
| [Home Assistant Voice PE](https://www.home-assistant.io/voice-pe/) and other ESPHome satellites ([Home Assistant's voice docs](https://www.home-assistant.io/voice_control/)) | yes | no | yes, the device rings | OpenVoiceDisplay's chips on another display | Not tested |
| [linux-voice-assistant](https://github.com/OHF-Voice/linux-voice-assistant) (added through the ESPHome integration) | yes | no | yes, the device rings | OpenVoiceDisplay's chips on another display | Not tested |
| Satellite without timer support | yes | depends | yes, OpenVoiceDisplay rings | OpenVoiceDisplay | Not tested |
| Any browser | no | yes | no | the timers of its linked satellite | Display works; voice needs a satellite elsewhere |

Notes:

- The step-by-step Android guide and a comparison of the paths are in [docs/devices/android.md](docs/devices/android.md).
- VACA, Ava, FreeKiosk and Kiosk Satellite are separate apps with their own licences. You install them yourself; OpenVoiceDisplay does not bundle them. Check each licence for your use.
- Timers are Home Assistant's own timers: they end if Home Assistant restarts. Alarms and reminders are OpenVoiceDisplay's and survive a restart. OpenVoiceDisplay registers a timer handler only for a device that has none, and never replaces the handler of another integration.
- Kiosk Satellite shows timers itself, and OpenVoiceDisplay's clock shows the same timers as chips, so they appear twice. To hide one of them, turn off the floating timer pills in the app's timer settings (the app's full-screen timer view stays).
- Stopping by voice needs no setup: while something rings, "stop", "timer off", "alarm off" and "reminder off" work in German and English. Details in [docs/configuration.md](docs/configuration.md#stopping-by-voice).
- Echo Show devices that run LineageOS can use the Android apps above. OpenVoiceDisplay works with Android; it does not target the original Amazon software.
- Kiosk Satellite needs a long-lived access token from your Home Assistant profile; creating it is the longest step of its setup. VACA and FreeKiosk sign in with a normal Home Assistant login.

## Blueprints

Five small automation blueprints use OpenVoiceDisplay's event entity and services. Home Assistant cannot ship blueprints inside an integration, so you import them yourself. The light blueprints need the device's event entity to be in an area; they act on the lights of that area.

| Blueprint | What it does | Import |
| --- | --- | --- |
| Timer finished, flash the lights | Flashes the lights in the device's area | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmikahtr%2Fopenvoicedisplay%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fopenvoicedisplay%2Ftimer_finished_flash_lights.yaml) |
| Alarm ringing, lights on | Switches on the lights in the device's area | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmikahtr%2Fopenvoicedisplay%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fopenvoicedisplay%2Falarm_ringing_lights_on.yaml) |
| Nobody home, display to night mode | Night mode while nobody is home, normal when someone returns | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmikahtr%2Fopenvoicedisplay%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fopenvoicedisplay%2Fnobody_home_display_night.yaml) |
| Good night by voice (without an AI) | "Good night" runs the evening routine of the satellite that heard it | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmikahtr%2Fopenvoicedisplay%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fopenvoicedisplay%2Fgood_night_by_voice.yaml) |
| Doorbell, show the camera | Shows a camera on a display while the doorbell rings (needs one view row, described in the blueprint) | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmikahtr%2Fopenvoicedisplay%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fopenvoicedisplay%2Fdoorbell_shows_camera.yaml) |

## Settings

Open the OpenVoiceDisplay panel at `/openvoicedisplay#settings`, or use **Configure** on the OpenVoiceDisplay integration. The menu (Search, General, Assistant & AI, Speech recognition, Devices, Features, Advanced) is described in [docs/configuration.md](docs/configuration.md#settings).

## Costs

OpenVoiceDisplay does not bill anything. The AI features call paid APIs with your own keys, and the background jobs (memory consolidation, chip titles) use them too. A small warm-up request is also sent to OpenAI, see [outside services](docs/privacy.md#outside-services). OpenVoiceDisplay tracks the cost in US dollars. It computes the amount itself from the reported token counts, with the bundled price data of the genai-prices library (no network access) or the prices you enter, so the figure is an estimate and not your provider's invoice.

- `sensor.openvoicedisplay_costs_today` shows today's amount, `sensor.openvoicedisplay_budget` its level (`normal`, `notice`, `saving`, `stopped`).
- The daily limit is 1 USD by default (Assistant & AI). The **fallback AI** is the agent that answers at 100 % instead of the main AI. You choose it under Advanced, option "Fallback AI".

| Share of the daily limit | What happens |
| --- | --- |
| 50 % | The budget sensor shows a notice. Nothing is switched off. |
| 75 % | The assistant remembers nothing new, and the display agent and fallback search pause until midnight. |
| 100 % | The fallback AI answers instead of the main AI until midnight. Local commands keep working. |

- The percentages can be changed in Advanced.
- Cost accounting is on by default only if a provider that reports token usage is set up (OpenAI, Anthropic, Google or Home Assistant Cloud).
- Every turn also emits `openvoicedisplay_usage` with token counts.

A daily figure depends on your model and how much you talk, so none is given here. Look at the cost sensor for a few days before you change the limit.

## Limitations

- Languages: German (`de`) and English (`en`) only. Spoken answers, card labels and prompts exist in these two.
- If you change Home Assistant's language later, press **Use recommended** on the setup page again. It switches the voice pipeline to the new language; until then the pipeline and the Assist greeting keep the old one.
- One user per household: the memory is shared by everyone in the household, not kept per person.
- No satellite, no display device: see [Without a satellite](#without-a-satellite).
- Without an AI: voice timers (Home Assistant's own timer sentences), stopping by voice, the clock, weather and calendar display, and the local device commands (which use Home Assistant's own intents) work. Setting alarms and reminders by voice needs a conversation agent that uses OpenVoiceDisplay's tools, because no sentence for them exists in Home Assistant; without an AI you set them with the service `openvoicedisplay.timer_start` (kind alarm or reminder) in an automation or script. Free-form questions, memory, web search and the display agent need a conversation agent too.
- Display: a browser that can open Home Assistant and stays signed in. For a wall-mounted screen use a kiosk app so it keeps the page open.
- Long commands: OpenVoiceDisplay adds a second speech entity, "OpenVoiceDisplay Speech (long commands)". It ends the command itself, up to 60 seconds by default, and is meant for satellites that do not wait for Home Assistant's voice-started signal. The upstream VACA app gives up after 5 seconds without that signal, so it cannot use this entity; whether Ava or Kiosk Satellite can is not tested yet. Use the normal OpenVoiceDisplay Speech entity unless long commands are cut off.

## Troubleshooting

- **A repair issue says OpenVoiceDisplay is not active on the agent.** Open the conversation agent's integration in Home Assistant, open the agent's settings and tick "OpenVoiceDisplay" under "AI tools" (German UI: "KI-Tools"). The issue goes away by itself.
- **A satellite is not offered.** OpenVoiceDisplay offers enabled Assist satellites that have a device and no OpenVoiceDisplay device. A satellite you ignored in the discovery list counts as having one. Add it by hand with **Add device**.
- **The display cannot be paired.** Pairing needs an administrator account. A non-administrator sees a notice instead of the setup page.
- **Speech recognition fails.** If a repair issue names a missing speech backend, choose another one under **Speech recognition**.
- **Asking for help.** Download diagnostics from Settings, Devices & services, OpenVoiceDisplay, three-dot menu, **Download diagnostics**. Keys, tokens, passwords, URLs, the browser id, names (user, timers, reminders), city, notes and prompts are redacted; look at the file before you share it. Then open an issue on GitHub.

## Privacy

OpenVoiceDisplay runs inside your Home Assistant. Nothing is sent to the authors of this integration, and it has no telemetry.

- What leaves your Home Assistant: requests to the services you set up (your AI provider, speech, Tavily, OpenStreetMap Nominatim for map places, and the map, photo and radar services the display's browser calls). The full list is in [docs/privacy.md](docs/privacy.md#outside-services).
- What is stored: memory, timers, cost totals and learned habits in Home Assistant's `.storage/`, listed in [docs/privacy.md](docs/privacy.md#stored-in-home-assistant). No audio is stored.
- The turn log (what was said and answered) is off for new installs.
- Diagnostics redact keys, tokens, URLs and personal names.

## Updating and removing

Update OpenVoiceDisplay in HACS or the Marketplace and restart Home Assistant. Your settings and stored data stay.

To remove it: Settings, Devices & services, OpenVoiceDisplay, three-dot menu of an entry, **Delete**. Removing a device entry deletes its timers and its own stores. Removing the main entry also deletes the sentence file of the local commands (`custom_sentences/<language>/openvoicedisplay_local_commands.yaml`) and the turn log, and the last entry takes everything OpenVoiceDisplay stored with it. Then remove OpenVoiceDisplay in HACS or the Marketplace and restart Home Assistant.

## Contributing

Contributions are welcome, see [CONTRIBUTING.md](CONTRIBUTING.md), which also has the commands to build and test. Report vulnerabilities as described in [SECURITY.md](SECURITY.md).

## License

Copyright (C) 2026 mikahtr. OpenVoiceDisplay is licensed under the GNU Affero General Public License, version 3 only (AGPL-3.0-only, [LICENSE](LICENSE)). Third-party material is listed in [NOTICE](NOTICE). The AGPL covers the code. It does not cover the project name and logo ([TRADEMARKS.md](TRADEMARKS.md)), and not the default background photo `frontend/cards/assets/background.jpg`, which is under the [Unsplash License](https://unsplash.com/license); forks receive it under that licence.

## Disclaimer

OpenVoiceDisplay is an independent project. It is not affiliated with, endorsed by or sponsored by Home Assistant,
the Open Home Foundation, Nabu Casa, Amazon, Apple or Google. All product and company names, including
Home Assistant, Echo, Alexa, Apple, Google and all other product names, are trademarks of their
owners and are used only to describe compatibility.
