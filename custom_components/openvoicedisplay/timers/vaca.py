"""VACA's timer signal: the one integration adapter.

The VACA integration (tested with 0.14.0) passes every timer event of a satellite on to
`vaca_{device_id}_timer_event` (device id, event type, timer info). That hook is VACA's own
extension point, not an HA API, so the payload is checked and anything else is ignored.
If a read of HA's timers shows a timer of the device that no event announced, the hook is not
working (another VACA version): OpenVoiceDisplay says so once, in the log and as a repair issue.
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from functools import partial
from typing import Any

from homeassistant.components.intent import timers as ha
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later

from ..const import DOMAIN
from ..data import OpenVoiceDisplayConfigEntry
from .ha_handler import on_timer_event
from .ha_timers import HA_TIMERS

_LOGGER = logging.getLogger(__name__)
PLATFORM = "vaca"
GRACE = timedelta(seconds=5)  # a started timer's event arrives at once; a read this late is not


def signal(device_id: str) -> str:
    return f"{PLATFORM}_{device_id}_timer_event"


@callback
def async_watch(
    hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry
) -> Callable[[], None] | None:
    """Listen to the signal if the device's satellite entity belongs to VACA."""
    registered = er.async_get(hass).async_get(entry.runtime_data.links.satellite)
    if registered is None or registered.platform != PLATFORM:
        return None
    device_id = entry.runtime_data.device_id
    issue = f"vaca_hook_{device_id}"
    heard: set[str] = set()  # timers an event announced
    checking: dict[str, CALLBACK_TYPE] = {}

    @callback
    def received(*args: Any) -> None:
        try:
            _, event, info = args
            event = ha.TimerEventType(str(getattr(event, "value", event)))
        except ValueError:
            _LOGGER.warning("VACA timer signal has an unexpected payload: %r", args)
            return
        if isinstance(info, ha.TimerInfo):
            heard.add(info.id)
            ir.async_delete_issue(hass, DOMAIN, issue)
            on_timer_event(hass, event, info)

    @callback
    def check(timer_id: str, _now: datetime) -> None:
        checking.pop(timer_id, None)
        watcher = hass.data.get(HA_TIMERS)
        if timer_id in heard or watcher is None or watcher.get(timer_id) is None:
            return
        if ir.async_get(hass).async_get_issue(DOMAIN, issue) is None:  # once
            _LOGGER.warning(
                "%s: a timer runs but VACA sent no timer event; it cannot ring",
                entry.title,
            )
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="vaca_hook",
            translation_placeholders={"device": entry.title},
        )

    @callback
    def polled(changed_device: str) -> None:
        watcher = hass.data.get(HA_TIMERS)
        if watcher is None or changed_device != device_id:
            return
        for timer in watcher.timers(device_id):
            if timer.id not in heard and timer.id not in checking:
                checking[timer.id] = async_call_later(
                    hass, GRACE.total_seconds(), partial(check, timer.id)
                )

    unsubs = [async_dispatcher_connect(hass, signal(device_id), received)]
    if watcher := hass.data.get(HA_TIMERS):
        unsubs.append(watcher.add_listener(polled))

    @callback
    def stop() -> None:
        for unsub in [*unsubs, *checking.values()]:
            unsub()
        checking.clear()

    return stop
