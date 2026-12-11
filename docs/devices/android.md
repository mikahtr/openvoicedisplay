# Android setup

OpenVoiceDisplay needs two things on a device: a **satellite** (microphone, speaker, wake word) and a **screen** that shows `<your Home Assistant>/openvoicedisplay`. On Android three unmodified apps can do this. None of them is bundled with OpenVoiceDisplay or maintained by it; you install them yourself and each has its own licence.

Path A was run with the upstream VACA 0.14.1 in an Android 13 emulator on 2026-12-11 (Home Assistant 2026.12.2, Whisper and Piper over Wyoming), and Kiosk Satellite was tried in an emulator on 2026-11-21. Ava + FreeKiosk is not tested. The steps come from each app's source and documentation and from OpenVoiceDisplay's code; steps marked *untested* still need a try on a real device.

## Which path

| | A. VACA | B. Ava + FreeKiosk | C. Kiosk Satellite |
| --- | --- | --- | --- |
| Apps | View Assist Companion App (VACA) | Ava (voice) and FreeKiosk (screen) | Kiosk Satellite |
| Extra in Home Assistant | VACA integration from HACS | Nothing (Home Assistant's own ESPHome integration) | Nothing (ESPHome integration) |
| Voice overlay on screen | No | No (Ava draws nothing) | Yes, its own; closest to OpenVoiceDisplay with skin "Voice Only" |
| Who rings timers | OpenVoiceDisplay, through the VACA integration's timer signal | Ava itself (it registers as Home Assistant's timer device) | the app itself ("Enable timers" on) |
| Who rings alarms and reminders | OpenVoiceDisplay (alarm switch of the app) | OpenVoiceDisplay, as an announcement on Ava | OpenVoiceDisplay, as an announcement |
| Wake word models | Both engines; the openWakeWord models are CC BY-NC-SA 4.0 (see below) | microWakeWord | Three engines, all models ship with the app |
| Start on boot | As the Android home app | FreeKiosk: Launch on Boot. Ava: needs help (see path B) *(untested)* | Setting "Start on boot" or home launcher |
| App licence | Apache-2.0 | Ava Apache-2.0, FreeKiosk MIT | CC BY-NC-ND 4.0: personal, non-commercial use only; no modified builds |
| Screen control from HA (brightness, screen on) | Yes | No | Yes |

**Recommendation.** **A (VACA)**: one app, voice and screen together, no overlay, screen control from Home Assistant; it is the tested path. It costs one extra integration. Use **B (Ava + FreeKiosk)** if you do not want an extra integration in Home Assistant and can accept two apps and no screen control. Use **C** only if you want its overlay and accept the licence.

OpenVoiceDisplay finds the satellite of any path by itself: Home Assistant shows it as a discovered device, and OpenVoiceDisplay then offers it as **New device found** (Settings, Devices & services). If it does not, open the OpenVoiceDisplay integration and choose **Add device**.

## Before you start (all paths)

1. OpenVoiceDisplay is installed and its setup page (`/openvoicedisplay` as an administrator) shows no row that is still open: open rows have an empty circle and a button, finished rows a check mark (see the README, "Set up").
2. The Android device runs Android 8 or newer and stays on power. Wake word detection runs all day and drains a battery.
3. The device reaches Home Assistant over Wi-Fi at its internal URL. Check Settings, System, Network, **Local network URL**; a wrong URL gives a 404 on the device.
4. Home Assistant has a voice assistant (Settings, Voice assistants) with speech-to-text and text-to-speech in your language. **Use recommended** on OpenVoiceDisplay's setup page fills it in: with the OpenAI integration it sets up the normal **OpenVoiceDisplay Speech** entity, otherwise it picks an engine you have, such as Whisper and Piper. "OpenVoiceDisplay Speech (long commands)" sends no voice-started signal, and VACA gives up after 5 s without one, so VACA cannot use it. Ava (it stops on voice-ended or speech-end) and Kiosk Satellite may be able to *(untested)*.
5. An **administrator** account for pairing, and a separate **non-administrator** user for the screen itself (Settings, People, Users, **Add user**, Administrator off). A screen stays signed in all day: signed in as an administrator, anyone standing at it has full control of Home Assistant. After pairing, open `<your Home Assistant>/profile` on the screen, choose **Log out** and log in as the display user; the pairing belongs to the screen's browser, not to the user. *(untested: that the pairing survives the logout in each app)*

## A. VACA (View Assist Companion App)

Two parts: an integration in Home Assistant and the Android app. Their versions must match.

Sources: [integration and APK releases](https://github.com/msp1974/ViewAssist_Companion_App), [app source](https://github.com/msp1974/ViewAssistCompanionApp), [wiki](https://github.com/msp1974/ViewAssist_Companion_App/wiki). Both repositories are Apache-2.0. The integration needs Home Assistant 2026.9.0 or newer. The wiki asks for a device WebView of version 110 or newer (87 at the very least). VACA works without View Assist; do not install View Assist for OpenVoiceDisplay.

1. If the device ran Fully Kiosk, Hassmic, Stream Assist or similar, uninstall them first; they fight over the microphone.
2. In Home Assistant open HACS, search for **View Assist Companion App** (or add `msp1974/ViewAssist_Companion_App` as a custom repository, type Integration), download it and restart Home Assistant.
3. On the Android device, download `vaca-<version>.apk` from the [latest release](https://github.com/msp1974/ViewAssist_Companion_App/releases/latest) (same version as the integration) and install it. Allow installs from this source if Android asks.
4. Open the app. It shows a blue "Waiting for connection" screen with an IP address and port.
5. In Home Assistant, Settings, Devices & services: the device shows up as discovered. Click **Add** and go through the wizard. If it is not discovered, choose **Add integration**, **View Assist Companion App**, and enter the IP and port from the screen.
6. The device plays a tune and shows the Home Assistant login. Log in. VACA signs in through Home Assistant's external authentication. Use an administrator account for the pairing in step 9, then switch to the display user ("Before you start", 5).
7. **Start page.** Settings, Devices & services, **View Assist Companion App**, the entry of this device, three-dot menu, **Configure** (every VACA device is its own entry, so this is set per device). Enter `openvoicedisplay` in **Default dashboard path**; leave Home Assistant URL empty unless the internal URL is wrong. Save. If the device stays on the old page, press its **Refresh** button (on the device page in Home Assistant) or restart the app.
   - Enter the path without a query. The app appends the path with Android's URI builder, which most likely escapes a `?`, so `openvoicedisplay?device=<name>` should not work here. The picker in step 9 replaces it. *(untested)*
   - The option is only used when View Assist is not installed. With View Assist installed, its own dashboard setting wins.
8. **Wake word.** On the VACA device page in Home Assistant, set **Wake word engine** to **MicroWakeWord** and pick a **Wake word**. See "Wake word licences" below. VACA 0.14.1 starts with no wake word, so it does not listen until you pick one.
9. **OpenVoiceDisplay device.** Settings, Devices & services: confirm **New device found** for the VACA satellite (name and area come from its device). Then the page on the VACA screen shows OpenVoiceDisplay's setup page: choose **Which device is this?** and pick that device. The choice is stored for the screen's browser, under a random id the page keeps. If the setup page on the screen does not show the picker after you confirmed the device, press the **Refresh** button again. After pairing, the page hides Home Assistant's sidebar on that screen.
10. Say the wake word and ask "What time is it?" and "Set a timer for one minute". The timer rings on the device through VACA's **Alarm** switch and stops when you say "stop", tap **Stop** on the screen, or turn the switch off. VACA ends the ringing already at the wake word; the "stop" after it is then answered silently.
11. **Start on boot.** VACA has no boot receiver (checked: no `BOOT_COMPLETED` in the source). It can be the Android home app (its manifest registers the HOME category); choose it as the default home app when Android asks, or under Settings, Apps, Default apps, Home app. It then opens after every reboot and connects to Home Assistant by itself.

What OpenVoiceDisplay uses from VACA, all present upstream: Alarm switch, Mute switch, Wake word threshold, Screen brightness, Auto brightness, Screen on, Light level, Do not disturb, Wake word and Wake word sound selects, Alarm sound select, Refresh button, Speech (STT) sensor, media player. One match is indirect: upstream calls it `screen_auto_brightness`, OpenVoiceDisplay looks for `auto_brightness`, which matches through the end of the entity id. *(untested)*

## B. Ava + FreeKiosk

[Ava](https://github.com/brownard/Ava) is the voice satellite (Apache-2.0, releases are APK files, last release v0.6.2 in June 2026, described by its author as experimental). [FreeKiosk](https://github.com/RushB-fr/freekiosk) (MIT) shows the page. Neither knows the other. Ava draws nothing on screen.

Ava opens a port with no authentication so Home Assistant can reach it. Use it only on a trusted home network.

### Ava (voice)

1. Download `Ava-v<version>-release.apk` from [releases](https://github.com/brownard/Ava/releases) and install it.
2. Open it, allow the microphone (and notifications if asked). Optionally change **Name** and **Port** (default 6053). *(permission prompts untested)*
3. Tap to start the satellite service. It keeps running in the background until you stop it. Turn on **Autostart service** so it starts whenever the app opens.
4. In Home Assistant, Settings, Devices & services: **ESPHome** shows Ava as discovered. Add it. If not, add the ESPHome integration manually with the device's IP and port 6053.
5. Complete the voice assistant wizard: choose the voice assistant that uses OpenVoiceDisplay Speech and a wake word (microWakeWord models only).
6. Confirm **New device found** for Ava in OpenVoiceDisplay (or **Add device**).
7. In the Android battery settings, exempt Ava from battery optimisation so the service is not stopped. *(untested)*

### FreeKiosk (screen)

1. Download the latest `freekiosk-<version>.apk` from [releases](https://github.com/RushB-fr/freekiosk/releases) and install it. The newest stable release is 2.0.0; 2.1.0 is still beta.
2. Open FreeKiosk. Tap the hidden button in the bottom-right corner five times, enter or set a PIN (4 to 6 digits).
3. Set the mode to **Website (WebView)** and the URL to `http://<your Home Assistant>:8123/openvoicedisplay`. To skip the pairing question add `?device=<device name>` (the OpenVoiceDisplay device's name, or its entry id). *(untested in FreeKiosk)*
4. Load the page, log in to Home Assistant once with an administrator account. After pairing (step 6, or right away with `?device=`) switch to the display user ("Before you start", 5). *(untested: how long the login lasts after a restart of the app)*
5. **Settings, Security, Launch on Boot**: on. Tap **Start Kiosk Mode**.
6. If you did not use `?device=`: choose **Which device is this?** on OpenVoiceDisplay's setup page and pick Ava's device.
7. **Ava after a reboot.** Ava has no boot receiver (checked: no `BOOT_COMPLETED` in its source), so after a reboot nothing starts it. Two ways, neither tested:
   - Open Ava by hand once after each reboot.
   - Enable FreeKiosk's REST API (Settings, Advanced, REST API; port 8080) and have a Home Assistant automation send `POST http://<device>:8080/api/app/launch` with `{"package": "com.example.ava"}` when the Ava device becomes unavailable and available again. *(untested)*
8. Say the wake word, ask "Set a timer for one minute". Home Assistant runs the timer; Ava rings it itself and OpenVoiceDisplay's clock shows it as a chip. Ava's own stop word ends it. An alarm or reminder is rung by OpenVoiceDisplay as an announcement on Ava; "Stopp" ends it. *(sounds and stop word untested)*

No screen controls in Home Assistant: OpenVoiceDisplay's brightness and screen features stay hidden for Ava (it has no such entities). FreeKiosk offers its own REST and MQTT controls; OpenVoiceDisplay does not use them.

## C. Kiosk Satellite

[Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite) is one app for voice and screen, licensed CC BY-NC-ND 4.0: free for personal, non-commercial use, modified builds may not be redistributed. It draws its own voice overlay on top of the page. OpenVoiceDisplay tested discovery, adding and pairing in an Android emulator on 2026-11-21; voice on a real device is open.

1. Create a long-lived access token (Home Assistant profile, Security, Long-lived access tokens) with an administrator account; pairing in step 3 needs one. After pairing, create a token as the display user and replace the administrator token in Kiosk Satellite's settings, then delete the administrator token. A token lives for ten years, so an administrator token kept in the app gives anyone with the device full control. Kiosk Satellite needs an administrator token only for its tool-use lines and result panels, which step 4 turns off. *(untested: that replacing the token keeps the pairing)*
2. Install the APK from [kiosksatellite.com/download](https://kiosksatellite.com/download) or the GitHub releases and open it. Follow the setup wizard: Home Assistant address, token, dashboard `/openvoicedisplay`. Leave **Voice Satellite** on.
3. Home Assistant shows the kiosk as discovered under ESPHome. Add it, then confirm **New device found** in OpenVoiceDisplay. Pick the same device under **Which device is this?** on the screen. *(tried in an emulator)*
4. To get close to OpenVoiceDisplay's own look: Settings, Voice Satellite, **Appearance**: **Assistant 1 skin** = Voice Only, **Background** = lowest. **Conversation**: switch **Show what you said**, **Show the answer** and **Show tool use** off. OpenVoiceDisplay already shows the answer on its own page.
5. Settings, **Start on boot**, or Settings, **Home Launcher** to make it the home app.
6. Timer ringing and the stop word are untested. Kiosk Satellite also has its own timer view; OpenVoiceDisplay's timers are separate.

## Wake word licences

- openWakeWord's pre-trained models are CC BY-NC-SA 4.0 (non-commercial, share-alike). VACA ships them next to the microWakeWord models, and its engine default in the current source is openWakeWord. For personal use that is fine; OpenVoiceDisplay never ships or recommends them.
- The microWakeWord models `alexa`, `hey_jarvis`, `hey_mycroft`, `okay_nabu` come from the `esphome/micro-wake-word-models` repository (Apache-2.0). The origin and licence of `hey_luna`, `hey_home_assistant` and Ava's extra models (`choo_choo_homie`, `hey_peppa_pig`, `okay_computer`) were not checked.
- Custom wake words: VACA reads files from `<config>/vaca/custom/` in Home Assistant (wiki, "Custom Files"); Ava reads a directory on the device chosen in its settings.

## What the upstream VACA app does not do

The upstream app has no commands beyond Home Assistant's own limits, no barge-in during an answer, no speaker gate and no raw audio to speech-to-text. Expect: commands end by Home Assistant's own rules, no barge-in, VACA's own audio processing, and the start page set through the integration option in step 7.

One limit matters for an AI assistant: upstream VACA ends a turn that has not started to play the answer within 20 s of the wake word (5 s without speech). A slow answer (web search, several tool calls) may be cut off. *(untested)*

## For developers

- The panel detects VACA through its JavaScript bridge `ViewAssistApp`; the display's id is a random one like in every other browser (`frontend/lib.js`).
- The VACA start page option is read by `getVADashboardPath` in the VACA integration (`custom.py`).
- The entities OpenVoiceDisplay takes from VACA are matched by the rules in `device_links.py` against the integration's translation keys.
