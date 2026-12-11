# Configuration details

The settings live in the OpenVoiceDisplay panel (`/openvoicedisplay#settings`). Home Assistant's own **Configure** dialog on the
OpenVoiceDisplay entry has the same settings and links to the panel. Each OpenVoiceDisplay device's Home Assistant page has a **Visit**
link to the settings of that device.

## Settings

The settings menu has these entries (the names match the UI):

- **Search**: find a setting by keyword, for example "alarm".
- **General**: your name and city, clock display, expert mode (expert: language, time format, test services).
- **Assistant & AI**: every AI choice on one page. The main agent, scripts, a default AI task for extra tasks (empty means Home Assistant's preferred AI task) and, while the feature is on, the AI task of memory, display agent and chip titles, plus the search agent. The page names the model each part really uses. Also the daily cost limit (expert: your own instructions, tool rows).
- **Speech recognition**: how speech is recognised (OpenVoiceDisplay's speech entities, which wrap any speech-to-text provider, and OpenAI streaming if the OpenAI integration is set up) and when your sentence is over (smart turn detection).
- **Devices**: wake word and wake sound for all devices.
- **Features**: Memory, Music, Web search, Good night, Display with answers, Commands without AI, Weather & forecast, Calendars. Switching one on without what it needs leads to the page that fixes it, or explains how.
- **Advanced** (expert mode only): views of the displays, cost levels and prices, assist pipeline, fallback agent, pause entity.

Alarm settings are number entities of the OpenVoiceDisplay device. "Ringing duration" defaults to 10 minutes for new installs (0 = ring until stopped). "Alarm volume" at 0 % leaves the volume of the media player unchanged; above 0 it sets that volume while the alarm rings and restores the old one afterwards.

An AI task is resolved in this order: the part's own choice, the default AI task, Home Assistant's preferred AI task.

Each device also has its own options: the linked media player, alarm switch, brightness, mute, wake-word threshold,
home view and view list, night mode (automatic, by presence), auto brightness, local behaviour and reminders.

## Prompt addition

The prompt addition is a template appended to the prompt. It can use `exposed_entities` (entity_id, name, state,
aliases) and `last_command`: what the asking satellite's last voice command changed in the last 10 minutes (one line
per device, `entity_id before→now HH:MM`; empty otherwise), so requests like "only the shelf back on" can be resolved.
Common phrasings ("turn it back on", "undo") are restored locally by the local commands feature without the AI.

Put `last_command` at the very end of the addition. It changes often, and everything after it would miss OpenAI's
prompt prefix cache. English example (the template text follows the language of your assistant):

```
{% if last_command %}
# Last command here (before→now)
{{ last_command }}{% endif %}
```

## Stopping by voice

Stopping by voice needs no setup. While something of OpenVoiceDisplay's rings, or a reminder was just announced, OpenVoiceDisplay registers its stop sentences with Home Assistant (German and English: "stop", "timer off", "alarm off", "reminder off" and variants), and removes them about five seconds after the last ringing ended. The rest of the time OpenVoiceDisplay registers no sentence and Home Assistant behaves as without it. While they exist they run before the conversation agent and before Home Assistant's own "cancel timer" sentence. "Stop" ends what rings and otherwise pauses the music; "timer off" ends a ringing timer; "alarm off" and "reminder off" only touch what OpenVoiceDisplay rings. For a device OpenVoiceDisplay does not manage, or when nothing of OpenVoiceDisplay's acts, the sentence goes to Home Assistant's own intents, and a sentence Home Assistant has no intent for gets no answer during that short window. This needs the `conversation` integration (Assist). The `OpenVoiceDisplayStop` intent stays for your own custom sentences.

## Services

All services are defined in `custom_components/openvoicedisplay/services.yaml`.

- Timers and alarms: `timer_start`, `timer_list`, `timer_cancel`, `timer_stop`, `stop`
- Display: `navigate`, `set_mode`, `show`
- Calendar: `calendar`, `refresh_calendar`
- Good night: `good_night` (runs the routine, see [Good night](good-night.md)), `good_night_preview` (returns what the routine would say now)
- Assistant: `assistant_brake`, `turn_log`, `local_commands_report`, `memory_consolidate`, `memory_clear`, `display_eval`

These refuse calls made by a non-admin user (calls from automations carry no user and are not affected):
`assistant_brake`, `turn_log`, `local_commands_report`, `memory_consolidate`, `memory_clear`, `display_eval`.
`memory_consolidate` and `display_eval` cost money and also need the assistant option "Switch on test services"
(General, expert mode).

The timer, display and calendar services are open to every Home Assistant user, like Home Assistant's own services.
A display signed in with a non-admin user calls them when a chip is tapped (for example the calendar's undo). Home
Assistant's own calendar lets every user add, change and delete events too, so `calendar` gives no user more than
that. One limit: a non-admin user cannot fill a view's URL fields with `show` (for example the web page view), so
only an administrator or an automation can put a web page on a display.

## Events

Use them in automations or to build your own statistics.

| Event | Fired when |
| --- | --- |
| `openvoicedisplay_answer` | The main agent finished an answer. Carries `agent_id`, `conversation_id`, `device_id` and `tools` (names of the tools used), but no question, answer or tool data, because Home Assistant stores every event in its database. The text is in the opt-in sensor `sensor.openvoicedisplay_last_answer` (disabled by default) |
| `openvoicedisplay_usage` | Token usage of a conversation turn, with model and tool details |
| `openvoicedisplay_satellite` | Satellite activity (`device_id`, `kind`: `listening`, `processing`, `responding`, `finished`, `dropped` = wake word without a command, `unavailable` = dropped out mid-turn) |
| `openvoicedisplay_timer_warning` | A timer is about to expire |
| `openvoicedisplay_timer_expired` | A timer or alarm expired |
| `openvoicedisplay_timer_snoozed` | A ringing timer or alarm was snoozed (the event entity reports it for alarms only) |
| `openvoicedisplay_ringing_stopped` | A ringing alarm was stopped |
| `openvoicedisplay_reminder_missed` | A reminder could not be announced (nobody home, quiet mode, announcements off) |
| `openvoicedisplay_display_activity` | A display was touched or changed view |
| `openvoicedisplay_calendar_changed` | The assistant calendar changed |

### Event entity

Each OpenVoiceDisplay device has an event entity. Its event types are `timer_finished`, `timer_warning`, `alarm_ringing`,
`alarm_stopped`, `alarm_snoozed`, `reminder_due` and `reminder_missed`. The attributes are `kind` (`timer`, `alarm` or
`reminder`), and, when known, `name` and `id`. The blueprints use this entity.

## Extensions

Another custom integration can add assistant modules, its own texts and prompts, a richer calendar source,
calendar-tool actions, the evening plan and hint chips on the clock. It imports only `custom_components.openvoicedisplay.api`
(the list there is the whole interface) and declares `openvoicedisplay` in its manifest's `dependencies`.
