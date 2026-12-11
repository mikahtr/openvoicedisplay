"""The "Stop" command: stop what rings, else the first registered fallback that acts (e.g. pause
music) — intent OpenVoiceDisplayStop and service openvoicedisplay.stop Both, and
the intent OpenVoiceDisplayConfirm ("Ok"), also confirm a reminder announced just before."""

from collections.abc import Awaitable, Callable
from typing import Any

import probatio as vol
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import intent
from homeassistant.util.hass_dict import HassKey

from .. import texts
from ..const import DOMAIN, NAME
from ..data import OpenVoiceDisplayData, entry_for_device
from ..satellite import LAST_DEVICE_KEY
from ..services import stop_timers
from ..services_helpers import register_service
from .reminders import confirm_heard
from .speech import text

# fallback(device_id) → speech if it acted (e.g. "Pausiert"), else None
StopFallback = Callable[[str | None], Awaitable[str | None]]
FALLBACKS: HassKey[list[StopFallback]] = HassKey(f"{DOMAIN}_stop_fallbacks")
# last used satellite device (written by the satellite activity feature)
INTENT_STOP = f"{NAME}Stop"
INTENT_CONFIRM = f"{NAME}Confirm"  # "ok", "done" ... after a reminder


def async_register_stop_fallback(hass: HomeAssistant, fallback: StopFallback) -> Callable[[], None]:
    fallbacks = hass.data.setdefault(FALLBACKS, [])
    fallbacks.append(fallback)
    return lambda: fallbacks.remove(fallback)


def last_device(hass: HomeAssistant) -> str | None:
    """Last used openvoicedisplay device, else the first one with a display."""
    stored = hass.data.get(LAST_DEVICE_KEY)
    if stored and entry_for_device(hass, stored):
        return stored
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        data = getattr(entry, "runtime_data", None)
        if isinstance(data, OpenVoiceDisplayData) and data.display:
            return data.device_id
    return None


def resolve_device(hass: HomeAssistant, device_id: str | None) -> str | None:
    """The asking device if it is a openvoicedisplay device, else the last used one."""
    if device_id and entry_for_device(hass, device_id):
        return device_id
    return last_device(hass)


async def async_stop(
    hass: HomeAssistant, device_id: str | None, language: str | None
) -> dict[str, Any]:
    device = resolve_device(hass, device_id)
    stopped = stop_timers(hass, device) if device else {"count": 0, "alarm": False}
    # "Stop" right after a reminder announcement also confirms it
    heard = confirm_heard(hass, device) if device else 0
    speech = None
    fallbacks: list[StopFallback] = hass.data.get(FALLBACKS, [])
    if not stopped["count"]:
        for fallback in list(fallbacks):
            if speech := await fallback(device):
                break
    if stopped["count"]:
        speech = text(language, "stop_alarm" if stopped["alarm"] else "stop_timer")
    paused = bool(speech) and not stopped["count"]
    if not speech and heard:
        speech = texts.text(language, "reminders.done")
    return {
        "speech": speech or text(language, "nothing"),
        "count": stopped["count"],
        "alarm": stopped["alarm"],
        "paused": paused,
    }


async def async_stop_spoken(
    hass: HomeAssistant, device_id: str | None, language: str | None, target: str
) -> str | None:
    """Speech of a "stop" said for a target ("" = nothing to say). None: the target is a timer and
    none of ours rings, so the sentence belongs to Home Assistant's own timers."""
    if not target:
        result = await async_stop(hass, device_id, language)
        # nothing acted (e.g. "Stop" right after the satellite cut its own speech): stay silent
        return result["speech"] if result["count"] or result["paused"] else ""
    device = resolve_device(hass, device_id)
    if target in ("reminder", "confirm"):
        heard = confirm_heard(hass, device) if device else 0
        return texts.text(language, "reminders.done") if heard else ""
    stopped = stop_timers(hass, device) if device else {"count": 0, "alarm": False}
    if stopped["count"]:
        return text(language, "stop_alarm" if stopped["alarm"] else "stop_timer")
    return None if target == "timer" else ""


class StopIntentHandler(intent.IntentHandler):
    intent_type = INTENT_STOP
    description = "Stops a ringing timer or alarm, else pauses what is playing"

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        target = str((intent_obj.slots.get("target") or {}).get("value") or "")
        speech = await async_stop_spoken(hass, intent_obj.device_id, intent_obj.language, target)
        if speech is None:
            return await intent.async_handle(
                hass,
                intent_obj.platform,
                intent.INTENT_CANCEL_TIMER,
                {},
                intent_obj.text_input,
                intent_obj.context,
                intent_obj.language,
                intent_obj.assistant,
                intent_obj.device_id,
                intent_obj.satellite_id,
                intent_obj.conversation_agent_id,
            )
        # empty speech makes the pipeline skip TTS; set, so no sentence response template fills in
        response = intent_obj.create_response()
        response.async_set_speech(speech)
        return response


class ConfirmIntentHandler(intent.IntentHandler):
    intent_type = INTENT_CONFIRM
    description = "Confirms the reminder that was just announced"

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        device = resolve_device(intent_obj.hass, intent_obj.device_id)
        heard = confirm_heard(intent_obj.hass, device) if device else 0
        if not heard:  # not a confirmation: with "prefer local intents" it goes on to the agent
            response = intent_obj.create_response()
            response.async_set_error(intent.IntentResponseErrorCode.NO_VALID_TARGETS, "")
            return response
        response = intent_obj.create_response()
        response.async_set_speech(texts.text(intent_obj.language, "reminders.done"))
        return response


async def async_setup(hass: HomeAssistant) -> None:
    async def stop(call: ServiceCall) -> ServiceResponse:
        return await async_stop(hass, call.data.get("device_id"), hass.config.language)

    register_service(
        hass,
        "stop",
        stop,
        vol.Schema({vol.Optional("device_id"): cv.string}),
        SupportsResponse.OPTIONAL,
        needs_entry=True,
    )
    intent.async_register(hass, StopIntentHandler())
    intent.async_register(hass, ConfirmIntentHandler())
