# Good night

The evening routine of the good-night module (an overview of tomorrow and a wake-up suggestion) starts in three ways:

- The service `openvoicedisplay.good_night` (and the intent `OpenVoiceDisplayGoodNight`, for sentences you define yourself). It turns off the lights in the satellite's area (option "Light off at Good night") and speaks "Good night." (German: "Gute Nacht.") together with the routine.
- The last light in the satellite's area goes off between the times set in "Light off from" and "Light off until".
- The assistant calls the tool `good_night`.

The routine is spoken once per evening. To see what it would say right now without speaking or saving anything, call the service `openvoicedisplay.good_night_preview`.

## Saying "Good night"

- With an AI conversation agent: the OpenVoiceDisplay tool "Good night" (offered while the good-night module is on) is called when you wish good night or go to bed. You do not need to set up anything else.
- Without an AI: import the blueprint `good_night_by_voice` (import button in the README), choose your sentences (default "Gute Nacht" and "Good night") and save the automation. It calls the service `openvoicedisplay.good_night` for the satellite that heard you and speaks the answer.

OpenVoiceDisplay does not register a permanent sentence, so Home Assistant behaves as before for everyone who does not import the blueprint.
