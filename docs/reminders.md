# Reminders

A reminder is spoken once on its satellite. It is asked as a question ("Got it?") when the satellite supports
`assist_satellite.start_conversation` (it then listens without the wake word), otherwise it is announced. When nobody
is home or quiet mode is on, the event `openvoicedisplay_reminder_missed` fires instead.

Until it is confirmed a reminder stays pending: status `pending` in the timer sensor, a chip on the clock view, and
the assistant mentions it once in the next conversation on that device. A reminder is confirmed by:

- a tap on its chip,
- "Stop" or "Ok" within 90 seconds after the announcement,
- telling the assistant (tool `reminder_done`, offered while reminders are pending).

Unconfirmed reminders are dropped 24 hours after firing. "No" or silence leaves a reminder pending.
`OpenVoiceDisplayConfirm` only answers right after an announcement; otherwise it returns `no_valid_targets`, so a plain "ok"
reaches the assistant as usual.

## "Ok" needs no setup

OpenVoiceDisplay registers the confirm sentences (from its text files, German and English) only while a reminder awaits its
confirmation, and removes them a few seconds later. These sentences are registered with Home Assistant in memory, not written to a file. (Only the optional local commands feature writes a sentence file to `custom_sentences`.) The rest of the time
Home Assistant behaves as without OpenVoiceDisplay. The intent `OpenVoiceDisplayConfirm` stays for sentences you define yourself.
