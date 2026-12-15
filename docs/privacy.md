# Privacy

OpenVoiceDisplay runs inside your Home Assistant. Nothing is sent to the authors of this integration, and it
contains no telemetry. You run it, so you are the controller of the data it processes. Tell the people who
live in or visit the rooms where a satellite listens.

## Outside services

| Service | What is sent | When | Optional |
| --- | --- | --- | --- |
| Your conversation agent and AI tasks (any provider of Home Assistant's `conversation` and `ai_task`, for example OpenAI, Gemini, Anthropic, Ollama) | The recognised text of a request, the prompt, tool results the agent asks for (calendar entries, memory facts, web results, entity states); for the modules also the turn for memory extraction, display agent input and chip titles | Every turn, and the background jobs of the enabled modules | Needed for the AI modules and for alarms and reminders by voice; timers and the display work without |
| OpenAI, warm-up request (`api.openai.com`) | The text "Hi" with a 16-token limit, to the model of your main agent, with no data of yours | Only with "Warm up the AI" on (off by default, expert settings): when a satellite starts listening after about 2 minutes without a request to that agent. Only when the main agent is from the OpenAI Conversation integration, and not while the cost brake is active | Costs a few tokens each time |
| OpenAI transcription (`api.openai.com`) | The audio of a command (FLAC), the language, a prompt and keywords | While you speak, only if speech recognition uses OpenAI | Yes |
| Embeddings of the memory (OpenAI, Gemini or Ollama; "auto" uses the provider of the memory's AI task, any other provider or "words" is computed locally) | Fact and topic text | When memory stores or searches facts | Yes, "words" stays local |
| Tavily (`api.tavily.com`) | The search query text and your Home Assistant country code | Web search, and a picture search when the display agent asks for a current photo | Yes, needs your key; Tavily may keep and use search queries (Tavily terms) |
| Websites in Tavily image results | A plain GET of the image URL from your Home Assistant, so that site sees your IP address | After a picture search; non-public addresses are refused | Follows Tavily |
| OpenStreetMap Nominatim (`nominatim.openstreetmap.org`, or your own server) | The place name (for example an event location) and the language, from your Home Assistant | Map view of the visual card | On by default (option "Places on the map"); see below |
| Hugging Face (`huggingface.co`) | Only the file request | Once, to download the Smart Turn model (checked against a sha256) | Yes, smart turn detection |
| Wikipedia, Wikidata, Wikimedia Commons | The topic to show and the language | Visual card, requested by the display's browser | Only with the visual card |
| OpenFreeMap (`tiles.openfreemap.org`) | Tile coordinates, so roughly the map area | Visual card map, requested by the display's browser | Only with the visual card |
| Deutscher Wetterdienst (`maps.dwd.de`) | The map area of the rain radar | Visual card, requested by the display's browser, inside the German radar coverage only | Card option `radar: none` |
| Raster map tiles you configure (Esri with your key, or another URL) | Tile coordinates | Only if you set the card option `tiles` | Yes |

Nominatim: OpenVoiceDisplay sends at most one request per second from your Home Assistant. That limit is per
install. The OpenStreetMap Foundation's [usage policy](https://operations.osmfoundation.org/policies/nominatim/) limits
the traffic of all users together, so many installs on the public server add up. To turn geocoding off, switch off
"Places on the map". To use your own server, enter it under "Own Nominatim server".

Requests made by the display's browser reveal the display's IP address to those services. Weather and
calendars come from the Home Assistant integrations you chose; OpenVoiceDisplay only reads them.

## Stored in Home Assistant

Everything is in `.storage/` and therefore in Home Assistant backups, except the sentence file of the local commands (`custom_sentences/<language>/openvoicedisplay_local_commands.yaml` in your configuration folder). Removing the last OpenVoiceDisplay entry
deletes all of it; removing the main entry deletes the stores of its modules, removing a satellite
deletes its own.

| Store | Content | Retention |
| --- | --- | --- |
| `openvoicedisplay.memory.*` | Remembered facts with their vectors, and the last 12 questions and answers of the past 48 hours as prompt context | Until forgotten |
| `openvoicedisplay.memory.*.backups` | A copy of all facts, taken before each consolidation (nightly, and only when facts changed since the last one) | The newest 7 copies, older ones are dropped; "forget" removes the matching facts from them too, `memory_clear` empties them |
| `openvoicedisplay.turn_log` | Recognised text, answer, timings, names of used tools, changed entities; no audio | 14 days, at most 2000 turns; off for new installs, kept on for installs that upgraded from a version where it was on; switching "Keep the turn log" off deletes it |
| `openvoicedisplay.timers`, `openvoicedisplay.ringer.*` | Timers, alarms, reminders | Until done or dropped |
| `openvoicedisplay.costs` | Token and cost totals per day | 60 days |
| `openvoicedisplay.proactive`, `openvoicedisplay.good_night`, `openvoicedisplay.night.*`, `openvoicedisplay.web_search`, `openvoicedisplay.brake` | Learned habits such as the evening question, night mode state, search counters, cost brake | Until the entry is removed |
| `openvoicedisplay.geocode` | Place names asked at Nominatim and the coordinates returned | 1000 entries, least recently used out; a miss is retried after a week |
| `openvoicedisplay.smart_turn_v3_2.onnx` | The downloaded model | Until the entry is removed |

Questions and answers are not put on the Home Assistant event bus, so the recorder database and its backups do not
contain them. The event `openvoicedisplay_answer` carries ids and tool names only. The text of the latest answer is
held by `sensor.openvoicedisplay_last_answer`, which is disabled by default; if you enable it, the recorder stores
that state like any other sensor. The names of timers, alarms and reminders in the attributes of the timer sensors and
the event entity are not recorded either. The events `openvoicedisplay_timer_warning`, `openvoicedisplay_timer_expired`,
`openvoicedisplay_timer_snoozed` and `openvoicedisplay_reminder_missed` do carry the name, so that automations can use
it, and Home Assistant's recorder stores events by default. To keep them out, list them under `exclude`, `event_types`
in the [recorder configuration](https://www.home-assistant.io/integrations/recorder/#configure-filter).

Each web search adds a logbook entry that names only the source (the search agent, Tavily); the query text is not
written to the logbook, which every Home Assistant user can read.

A browser that opens the display keeps a random id in its local storage and in a cookie for the path
`/openvoicedisplay` of your Home Assistant. It links the browser to its device and is sent to nobody else.

A photo from a picture search is kept in memory only (the newest one per display) and served through Home
Assistant's authenticated image proxy. It is not written to disk and not placed under `/local/`.

## Deleting

Telling the assistant to forget something deletes the matching facts, also from the backups. The service
`memory_clear` deletes all facts, the history and the backups. Forgetting does not touch the turn log, which
still holds what was said until it expires or you switch it off, and it cannot reach copies kept by Home
Assistant (recorder, logbook, assist debug data) or by your AI provider.

Removing a device entry (Settings, Devices & services, OpenVoiceDisplay) deletes its timers and its own stores.
Removing the main entry also deletes the sentence file of the local commands
(`custom_sentences/<language>/openvoicedisplay_local_commands.yaml`) and the turn log, and removing the last entry
deletes everything OpenVoiceDisplay stored.

## Provider terms

OpenVoiceDisplay sends your data only to the services in the table above, and only for the features you use.
By using one you accept that provider's terms and privacy policy: OpenAI, Google (Gemini), Anthropic,
Tavily, Wikimedia (Wikipedia, Wikidata, Commons), the OpenStreetMap Foundation (Nominatim usage policy),
OpenFreeMap, Deutscher Wetterdienst, Hugging Face, and any speech or map provider you configure. Services
that need a key use your key, so the contract is between you and that provider. Nominatim, OpenFreeMap and the Wikimedia
sites are free public services without a service guarantee; for heavy use run your own.

## Diagnostics

Download diagnostics from Settings, Devices & services, OpenVoiceDisplay, three-dot menu, **Download diagnostics**.
Redacted: keys, tokens, passwords and URLs, the browser id of a display, and names (your user name, timer and
reminder names), city, notes and prompts. Look at the file before you attach it to an issue.

## Good to know

- Sensitive facts (health, religion, finances and similar) are filtered by the model after it has seen the
  text, and it can miss some.
- Do not use the free tier of the Gemini API for personal data of people in the EEA, the UK or Switzerland:
  Google may use free-tier content to improve its products. Use a paid key.

