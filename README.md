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
  <img src="docs/images/hero.png" alt="The OpenVoiceDisplay clock on a wall display" width="820">
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#installation">Installation</a> ·
  <a href="#set-up">Set up</a> ·
  <a href="#devices">Devices</a> ·
  <a href="docs/configuration.md">Configuration</a> ·
  <a href="#faq-and-troubleshooting">FAQ</a> ·
  <a href="docs/privacy.md">Privacy</a>
</p>

OpenVoiceDisplay turns an old tablet, a wall panel or an Echo Show running LineageOS into a screen for Home Assistant's Assist. Your satellite still listens and speaks; OpenVoiceDisplay shows the answer, keeps a clock with your timers on screen and adds alarms, reminders, memory and a display agent to your conversation agent.

It works with the satellites, speech services and AI provider you already have in Home Assistant. OpenVoiceDisplay itself runs inside your Home Assistant and has no telemetry.

> [!NOTE]
> OpenVoiceDisplay is an early project. It is used every day on one setup; other devices and AI providers are less proven, and some are not tested yet. See [Status and limitations](#status-and-limitations), and please open an issue if something does not work.

## Features

- **Answers on screen.** Every spoken answer is also shown. An optional display agent picks a fitting view: weather, calendar, music, a map, a chart, a photo.
- **A clock as home screen**, with chips for running timers, the next event, rain and what is playing.
- **Timers, alarms and reminders.** Set by voice, ringing on the device, stopped by voice or touch. Alarms and reminders survive a restart.
- **Night mode.** Brightness and night mode follow the light in the room.
- **AI extras.** Memory, web search and a good-night routine (tomorrow's day, a wake-up suggestion, lights off) with any conversation agent.
- **Works without an AI** for timers, stopping, the display and Home Assistant's own device commands.
- **Cost limit.** Tracks what the AI calls cost and steps down before a daily limit is reached.
- **German and English.**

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

## Requirements

- **Home Assistant 2026.10** or newer.
- **Speech-to-text and text-to-speech** in Home Assistant: Home Assistant Cloud, Wyoming (Whisper and Piper) or OpenAI.
- **A satellite** for voice, for example a [Voice PE](https://www.home-assistant.io/voice-pe/) or an Android app (see [Devices](#devices)).
- **A browser** for the display. A kiosk app keeps the page open on a wall screen.
- Optional: **a conversation agent** (OpenAI, Gemini, Anthropic, Ollama and others) for the AI features, and a **Tavily API key** for web search and pictures.

## Installation

### HACS (recommended)

OpenVoiceDisplay is not in the HACS default list yet. Add it as a custom repository, either with this button (on Home Assistant 2026.11 and newer it opens the repository in the Marketplace):

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mikahtr&repository=openvoicedisplay&category=integration)

or by hand:

1. Open **HACS** in Home Assistant ([install HACS](https://hacs.xyz) first if you do not have it).
2. Open the three-dot menu in the upper right and choose **Custom repositories**.
3. Enter `https://github.com/mikahtr/openvoicedisplay`, choose the type **Integration** and select **Add**.
4. Search for **OpenVoiceDisplay**, open it and select **Download**.
5. Restart Home Assistant.

### Home Assistant Marketplace (2026.11 or newer)

1. Go to Settings, **Marketplace** (administrators only).
2. Select **Add from link** in the upper right, enter `mikahtr/openvoicedisplay` and select **Add**. If you are asked for the type, choose **Integration**.
3. Select **OpenVoiceDisplay** in the list, select **Install** and confirm with **Install**.
4. Restart Home Assistant if the Marketplace asks for it. A repair under Settings, System, Repairs can do that for you.

HACS custom repositories you already had carry over when you update to 2026.11.

### Manual

1. Download the [latest release](https://github.com/mikahtr/openvoicedisplay/releases/latest).
2. Copy the folder `custom_components/openvoicedisplay` into the `custom_components` folder of your Home Assistant configuration (create it if it does not exist).
3. Restart Home Assistant.

## Set up

1. **Add the integration.** Settings, Devices & services, **Add integration**, **OpenVoiceDisplay**, or use this button:

   [![Open your Home Assistant instance and start setting up OpenVoiceDisplay.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=openvoicedisplay)

   The dialog asks which conversation agent should answer questions (you can skip it and choose later) and shows the values it takes from Home Assistant: name, language, weather.
2. **Allow OpenVoiceDisplay on the agent** (skip this if you use no AI). Open the agent's integration under Settings, Devices & services, open the agent's settings and tick **OpenVoiceDisplay** under **AI tools** (German UI: **KI-Tools**). It can only be ticked after OpenVoiceDisplay is set up; the setup page and a repair issue point you to it.
3. **Add a satellite** to Home Assistant through its own integration (see [Devices](#devices)). OpenVoiceDisplay finds every Assist satellite that has no OpenVoiceDisplay device yet and offers it under Settings, Devices & services as **New device found**. Confirm it; name and area come from the satellite's device. If Home Assistant then asks for a name and area, keep them or change them; the light blueprints use this area. You can also use **Add device** on the OpenVoiceDisplay integration.
4. **Open the display.** On the screen you want to use, open `<your Home Assistant>/openvoicedisplay` as an administrator, or set it as the start page of your kiosk app. A setup page shows rows for AI, speech, devices and weather/calendar. Select **Use this browser as a display** and pick the OpenVoiceDisplay device this screen belongs to. For speech, **Use recommended** fills in your voice assistant: with the OpenAI integration it sets up OpenVoiceDisplay Speech, a speech-to-text entity that ends a command itself, otherwise it picks the engines you have, such as Whisper and Piper. A kiosk app can skip the question with `/openvoicedisplay?device=<name>` (name, entry id or entity id of the device).
5. **Ask something.** Say your wake word and ask "What time is it?" or "Set a timer for five minutes". The answer is spoken and shown on the display.

> [!IMPORTANT]
> Pairing a display needs an administrator account, once. Afterwards, log out on the display (in your Home Assistant profile) and sign in there as a user **without** administrator rights; the pairing belongs to the browser and stays: a wall screen stays signed in all day, and an administrator session there gives anyone standing at it full control of Home Assistant.

**Without a satellite** you can set up the AI and speech and use Home Assistant's own Assist dialog, but there is no display device yet, because OpenVoiceDisplay devices are created from Assist satellites. Timers need a satellite too.

## Devices

The satellite app handles voice; OpenVoiceDisplay's panel is the display. Current state per device:

| Device or app | Voice | Display | Status | Guide |
| --- | :---: | :---: | --- | --- |
| [VACA](https://github.com/msp1974/ViewAssist_Companion_App), Android | ✅ | ✅ | Tested with 0.14.1 in an Android emulator (setup, timers, start on boot) | [Setup](docs/devices/android.md#a-vaca-view-assist-companion-app) |
| [Ava](https://github.com/brownard/Ava) + [FreeKiosk](https://github.com/RushB-fr/freekiosk), Android | ✅ | ✅ | Not tested | [Setup](docs/devices/android.md#b-ava--freekiosk) |
| [Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite), Android | ✅ | ✅ | Found, added and paired in an emulator; ringing not checked | [Setup](docs/devices/android.md#c-kiosk-satellite) |
| [Voice PE](https://www.home-assistant.io/voice-pe/) and other ESPHome satellites | ✅ | – | Not tested | [Home Assistant docs](https://www.home-assistant.io/voice_control/) |
| [linux-voice-assistant](https://github.com/OHF-Voice/linux-voice-assistant) | ✅ | – | Not tested | via the ESPHome integration |
| Any browser | – | ✅ | Works | `/openvoicedisplay` |

**Recommended:** an Android tablet with VACA. One app does voice and display, Home Assistant controls its screen, and set as the Android home app it starts by itself after a reboot. If you already have a Voice PE or another ESPHome satellite, use it for voice and show `/openvoicedisplay` in the browser of any wall tablet next to it.

Echo Show devices that run LineageOS can use the Android apps. OpenVoiceDisplay does not target the original Amazon software. The Android guide compares the three paths in detail: [docs/devices/android.md](docs/devices/android.md).

<details>
<summary><b>Timer handling and app notes</b></summary>

| Device or app | Timer alert from | Timer display |
| --- | --- | --- |
| VACA (needs its integration from HACS) | OpenVoiceDisplay, through the timer signal of the VACA integration | OpenVoiceDisplay |
| Ava with FreeKiosk | Ava | OpenVoiceDisplay's chips |
| Kiosk Satellite (keep "Enable timers" on) | the app | the app's timer view and OpenVoiceDisplay's chips |
| Voice PE, ESPHome, linux-voice-assistant | the device | OpenVoiceDisplay's chips on another display |
| Satellite without timer support | OpenVoiceDisplay | OpenVoiceDisplay |
| Any browser | – | the timers of its linked satellite |

- VACA, Ava, FreeKiosk and Kiosk Satellite are separate apps with their own licences (Kiosk Satellite: CC BY-NC-ND, personal use only). You install them yourself; OpenVoiceDisplay does not bundle them.
- Timers are Home Assistant's own timers and end if Home Assistant restarts. Alarms and reminders are OpenVoiceDisplay's and survive a restart. OpenVoiceDisplay registers a timer handler only for a device that has none and never replaces the handler of another integration.
- Kiosk Satellite shows timers itself, so they appear twice. To hide one, turn off the floating timer pills in the app's timer settings.
- Kiosk Satellite draws its own voice overlay over OpenVoiceDisplay, and it needs a long-lived access token. VACA and FreeKiosk sign in with a normal Home Assistant login.
- Stopping by voice needs no setup: while something rings, "stop", "timer off", "alarm off" and "reminder off" work in German and English ([details](docs/configuration.md#stopping-by-voice)).

</details>

## Blueprints

Five small automation blueprints use OpenVoiceDisplay's event entity and services. Home Assistant cannot ship blueprints inside an integration, so import the ones you want. The light blueprints act on the lights in the area of the device's event entity.

| Blueprint | What it does | Import |
| --- | --- | --- |
| Timer finished, flash the lights | Flashes the lights in the device's area | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmikahtr%2Fopenvoicedisplay%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fopenvoicedisplay%2Ftimer_finished_flash_lights.yaml) |
| Alarm ringing, lights on | Switches on the lights in the device's area | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmikahtr%2Fopenvoicedisplay%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fopenvoicedisplay%2Falarm_ringing_lights_on.yaml) |
| Nobody home, display to night mode | Night mode while nobody is home, normal when someone returns | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmikahtr%2Fopenvoicedisplay%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fopenvoicedisplay%2Fnobody_home_display_night.yaml) |
| Good night by voice (without an AI) | "Good night" runs the evening routine of the satellite that heard it | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmikahtr%2Fopenvoicedisplay%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fopenvoicedisplay%2Fgood_night_by_voice.yaml) |
| Doorbell, show the camera | Shows a camera on a display while the doorbell rings (needs one view row, described in the blueprint) | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmikahtr%2Fopenvoicedisplay%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fopenvoicedisplay%2Fdoorbell_shows_camera.yaml) |

## Configuration

Open the panel at `/openvoicedisplay#settings`, or select **Configure** on the OpenVoiceDisplay integration. The menu has Search, General, Assistant & AI, Speech recognition, Devices, Features and Advanced. Options, services and events are described in [docs/configuration.md](docs/configuration.md). More guides: [reminders](docs/reminders.md), [good night](docs/good-night.md).

## AI costs

The AI features use paid APIs with your own keys. OpenVoiceDisplay estimates the cost from the reported token counts (with bundled price data, no network access) and steps down before a daily limit is reached. The figure is an estimate, not your provider's invoice.

| Share of the daily limit (default 1 USD) | What happens |
| --- | --- |
| 50 % | The budget sensor shows a notice. Nothing is switched off. |
| 75 % | No new memories; the display agent and fallback search pause until midnight. |
| 100 % | The **fallback AI** (Advanced, "Fallback AI") answers instead of the main AI until midnight. Local commands keep working. |

<details>
<summary><b>Sensors and settings for costs</b></summary>

- `sensor.openvoicedisplay_costs_today` shows today's amount, `sensor.openvoicedisplay_budget` its level (`normal`, `notice`, `saving`, `stopped`).
- The limit is under Assistant & AI, the percentages under Advanced.
- Cost accounting is on by default only if a provider that reports token usage is set up (OpenAI, Anthropic, Google or Home Assistant Cloud).
- Every turn also emits the event `openvoicedisplay_usage` with token counts.
- A daily figure depends on your model and how much you talk. Look at the cost sensor for a few days before you change the limit.

</details>

## Privacy

OpenVoiceDisplay runs inside your Home Assistant. Nothing is sent to the authors, and there is no telemetry.

- **What leaves your Home Assistant:** requests to the services you set up (your AI provider, speech, Tavily, OpenStreetMap Nominatim for map places) and the map, photo and radar services the display's browser loads. Full list: [outside services](docs/privacy.md#outside-services).
- **What is stored:** memory, timers, cost totals and learned habits in Home Assistant's `.storage/` ([details](docs/privacy.md#stored-in-home-assistant)). No audio is stored. The turn log (what was said and answered) is off for new installs.
- **Diagnostics** redact keys, tokens, URLs and personal names.

## FAQ and troubleshooting

<details>
<summary><b>A repair issue says OpenVoiceDisplay is not active on the agent.</b></summary>

Open the conversation agent's integration, open the agent's settings and tick "OpenVoiceDisplay" under "AI tools" (German UI: "KI-Tools"). The issue goes away by itself.
</details>

<details>
<summary><b>My satellite is not offered.</b></summary>

OpenVoiceDisplay offers enabled Assist satellites that have a device and no OpenVoiceDisplay device. A satellite you ignored in the discovery list counts as having one. Add it by hand with **Add device** on the OpenVoiceDisplay integration.
</details>

<details>
<summary><b>The display cannot be paired.</b></summary>

Pairing needs an administrator account. A browser that is not paired and not signed in as an administrator sees a notice instead of the setup page.
</details>

<details>
<summary><b>Speech recognition fails.</b></summary>

If a repair issue names a missing speech backend, choose another one under **Speech recognition**.
</details>

<details>
<summary><b>Long commands are cut off.</b></summary>

Try the second speech entity, "OpenVoiceDisplay Speech (long commands)". It ends the command itself, up to 60 seconds by default, and is meant for satellites that do not wait for Home Assistant's voice-started signal. The upstream VACA app gives up after 5 seconds without that signal, so it cannot use this entity; Ava and Kiosk Satellite are not tested. Otherwise keep the normal OpenVoiceDisplay Speech entity.
</details>

<details>
<summary><b>I changed Home Assistant's language.</b></summary>

Press **Use recommended** on the setup page again. It switches the voice pipeline to the new language; until then the pipeline and the Assist greeting keep the old one.
</details>

<details>
<summary><b>Can I set alarms and reminders without an AI?</b></summary>

Timers work with Home Assistant's own sentences. Home Assistant has no sentences for alarms and reminders, so by voice they need a conversation agent that uses OpenVoiceDisplay's tools. Without an AI, set them with the service `openvoicedisplay.timer_start` (kind `alarm` or `reminder`) in an automation or script.
</details>

<details>
<summary><b>How do I ask for help?</b></summary>

Download diagnostics from Settings, Devices & services, OpenVoiceDisplay, three-dot menu, **Download diagnostics**. Keys, tokens, passwords, URLs, the browser id, names (user, timers, reminders), city, notes and prompts are redacted; look at the file before you share it. Then [open an issue](https://github.com/mikahtr/openvoicedisplay/issues/new/choose).
</details>

## Status and limitations

OpenVoiceDisplay is in daily use with OpenAI and Tavily on an Android display with a customised VACA build. A fresh install was checked up to the first answer in Home Assistant's Assist dialog. In an Android emulator, the upstream VACA app was set up with Whisper and Piper over Wyoming and its timers rang and stopped, and Kiosk Satellite was paired. Installing through HACS or the Marketplace has not been checked yet. Ollama, Gemini and Anthropic use Home Assistant's provider-neutral interfaces and are covered by tests, not by real use.

- German and English only.
- One household: the memory is shared by everyone, not kept per person.
- Free-form questions, memory, web search, the display agent and alarms or reminders by voice need a conversation agent.

## Updating and removing

Update in HACS or the Marketplace and restart Home Assistant; settings and stored data stay. To remove OpenVoiceDisplay, delete its entries under Settings, Devices & services, then remove it in HACS or the Marketplace and restart. What gets deleted is listed under [Deleting](docs/privacy.md#deleting).

## Contributing

Issues and pull requests are welcome, see [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## License

[AGPL-3.0-only](LICENSE), Copyright (C) 2026 mikahtr. The name and logo are not covered by the licence ([TRADEMARKS.md](TRADEMARKS.md)); third-party material, including the Unsplash background photo, is listed in [NOTICE](NOTICE).

OpenVoiceDisplay is an independent project, not affiliated with Home Assistant, the Open Home Foundation, Nabu Casa, the Open Voice Network, the Linux Foundation, Amazon, Apple or Google. Product names are trademarks of their owners and are used only to describe compatibility.
