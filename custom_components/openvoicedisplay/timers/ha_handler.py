"""OpenVoiceDisplay's timer handler for devices that have none, and the exact events it gets.

HA runs a timer only for a device with a handler. OpenVoiceDisplay registers one for its own devices
whose satellite integration did not (never over another handler). A finished timer rings through
the engine, so ringing, stop, snooze and events work as for alarms.
"""

import logging
from collections.abc import Callable
from typing import Any

from homeassistant.components.intent import timers as ha
from homeassistant.components.intent.const import TIMER_DATA
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN
from ..data import OpenVoiceDisplayConfigEntry, entry_for_device
from .engine import ENGINE
from .ha_timers import HA_TIMERS

_LOGGER = logging.getLogger(__name__)
# device id → (our handler, unregister); one per device and HA run, entries come and go
OWN: HassKey[dict[str, tuple[ha.TimerHandler, Callable[[], None]]]] = HassKey(
    f"{DOMAIN}_timer_handlers"
)


def has_ringer(hass: HomeAssistant, device_id: str | None) -> bool:
    """The device is a loaded OpenVoiceDisplay device with a ringer."""
    entry = entry_for_device(hass, device_id) if device_id else None
    return entry is not None and entry.runtime_data.ringer is not None


@callback
def on_timer_event(hass: HomeAssistant, event: ha.TimerEventType, info: ha.TimerInfo) -> None:
    """Exact event of a HA timer on an OpenVoiceDisplay device (own handler or VACA's signal)."""
    watcher = hass.data.get(HA_TIMERS)
    if watcher is None or not has_ringer(hass, info.device_id):
        return  # not a loaded OpenVoiceDisplay device: nothing here would ring or show it
    finished = event is ha.TimerEventType.FINISHED
    watcher.apply(info, gone=finished or event is ha.TimerEventType.CANCELLED)
    if finished:
        hass.data[ENGINE].ring(
            info.device_id or "", info.name or "", info.created_seconds, "ha", info.id
        )


@callback
def async_sync(hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
    """Register our handler for the entry's device unless it has one. Only while the satellite
    is available: an integration that registers on connect must not find us first."""
    device_id = entry.runtime_data.device_id
    satellite = entry.runtime_data.satellite
    if not device_id:
        return
    if satellite is None or not satellite.available:
        return
    if ha.async_device_supports_timers(hass, device_id):
        return

    @callback
    def handler(event: ha.TimerEventType, info: ha.TimerInfo) -> None:
        on_timer_event(hass, event, info)

    unregister = ha.async_register_timer_handler(hass, device_id, handler)
    hass.data.setdefault(OWN, {})[device_id] = (handler, unregister)


@callback
def async_watch(hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> Callable[[], None]:
    """Register now, when the satellite becomes available again and when its device changes."""
    device_id = entry.runtime_data.device_id
    satellite = entry.runtime_data.satellite
    assert satellite is not None

    @callback
    def changed(_event: Event[Any] | None = None) -> None:
        async_sync(hass, entry)

    @callback
    def ours(data: Any) -> bool:
        return bool(data.get("device_id") == device_id)

    unsubs = [
        satellite.add_listener(changed),
        hass.bus.async_listen(
            dr.EVENT_DEVICE_REGISTRY_UPDATED,
            changed,
            event_filter=ours,
        ),
    ]
    changed()

    @callback
    def stop() -> None:
        for unsub in unsubs:
            unsub()
        async_remove(hass, device_id or "")  # an unloaded entry must not keep the device's timers

    return stop


@callback
def async_remove(hass: HomeAssistant, device_id: str) -> None:
    """The device left OpenVoiceDisplay: take our handler away, and only ours.

    `unregister()` pops whatever handler is there, so the one private read of HA's timer data
    checks first that it is still ours (another integration may have registered over it). If
    the read fails, nothing is unregistered.
    """
    own = hass.data.get(OWN, {}).pop(device_id, None)
    if own is None:
        return
    handler, unregister = own
    try:
        current = hass.data[TIMER_DATA].handlers.get(device_id)
    except KeyError, AttributeError:
        return
    if current is handler:
        unregister()
