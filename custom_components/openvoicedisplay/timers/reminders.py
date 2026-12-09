"""Reminder announcement or openvoicedisplay_reminder_missed. A fired reminder is announced once and
stays pending as a chip for CHIP_AFTER_ANNOUNCEMENT, or a day if it could not be announced. It
ends earlier with "Stop"/"Ok" within ACK_WINDOW after the announcement (confirm_heard), a tap on
its chip (timer_cancel) or the assistant's tool."""

import logging
from collections.abc import Callable
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .. import satellite as sat
from .. import texts
from ..const import DOMAIN, EVENT_REMINDER_MISSED, EVENT_TIMER_EXPIRED
from ..features import FeatureOptions
from ..timers.engine import ENGINE

_LOGGER = logging.getLogger(__name__)

IDLE_TIMEOUT = 600  # seconds a conversation may keep the satellite busy, then it counts as missed
SETTLE = 3  # seconds idle before announcing: a follow-up question starts right after idle
ACK_WINDOW = timedelta(seconds=90)  # "Stop"/"Ok" this soon after the announcement confirms it
CHIP_AFTER_ANNOUNCEMENT = timedelta(minutes=10)  # nothing tells whether anyone was in the room


def reminder_text(language: str, name: str) -> str:
    return (
        texts.text(language, "reminders.announce_named", name=name)
        if name
        else texts.text(language, "reminders.announce")
    )


def confirm_heard(hass: HomeAssistant, device_id: str) -> int:
    """Confirm the device's pending reminders announced within ACK_WINDOW; their count."""
    engine = hass.data[ENGINE]
    now = dt_util.utcnow()
    heard = [
        t.id
        for t in engine.pending(device_id)
        if t.announced is not None and now - t.announced <= ACK_WINDOW
    ]
    for timer_id in heard:
        engine.cancel(timer_id)
    return len(heard)


async def async_setup(hass: HomeAssistant, entry: ConfigEntry) -> Callable[[], None] | None:
    data = entry.runtime_data
    options = FeatureOptions.from_entry(entry)
    engine = hass.data[ENGINE]

    async def expired(event: Event) -> None:
        if event.data.get("kind") != "reminder" or event.data.get("device_id") != data.device_id:
            return
        name = str(event.data.get("name") or "").strip()
        text = reminder_text(hass.config.language, name)
        satellite = data.links.satellite
        speak = (
            data.settings.announce_reminders
            and sat.may_speak(hass, entry)
            and hass.states.get(satellite) is not None
        )
        timer_id = str(event.data.get("timer_id"))

        def missed() -> None:  # stays pending: chip on the display, the assistant mentions it
            hass.bus.async_fire(
                EVENT_REMINDER_MISSED,
                {"device_id": data.device_id, "timer_id": timer_id, "name": name, "text": text},
            )

        if not speak:
            missed()
            return
        async with sat.speaking_lock(hass, satellite):  # one announcement at a time
            if not await sat.wait_idle(hass, satellite, SETTLE, IDLE_TIMEOUT):
                missed()
                return
            # confirmed or named by the assistant during the conversation: nothing to announce
            pending = engine.pending(data.device_id)
            if not any(t.id == timer_id and not t.mentioned for t in pending):
                return
            service_data = {"entity_id": [satellite], "message": text, "preannounce": True}
            if options.reminder_chime:
                service_data["preannounce_media_id"] = options.reminder_chime
            engine.mark(timer_id, announced=True)  # "Stop" during the announcement counts too
            try:
                await hass.services.async_call(
                    "assist_satellite", "announce", service_data, blocking=True
                )
            except HomeAssistantError as err:
                _LOGGER.warning("Reminder %s could not be announced: %s", timer_id, err)
                engine.unmark_announced(timer_id)  # not heard: it cannot be confirmed by voice
                return
            # the window starts when it was heard to the end; the assistant need not repeat it
            engine.mark(timer_id, announced=True, mentioned=True)
            engine.drop_pending_at(timer_id, dt_util.utcnow() + CHIP_AFTER_ANNOUNCEMENT)

    @callback
    def on_expired(event: Event) -> None:  # a task of the entry: a reload cancels a waiting one
        entry.async_create_background_task(hass, expired(event), f"{DOMAIN} reminder")

    return hass.bus.async_listen(EVENT_TIMER_EXPIRED, on_expired)
