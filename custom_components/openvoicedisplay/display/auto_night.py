"""Automatic night mode from area lights and lux.

While the device's "automatic night mode" switch is on, every minute: night on within the window if
the mode is normal, the satellite's area has lights, none is on and lux is 0 ≤ lux ≤ night_lux or
unreadable; night off at any time if an area light is on.
Daylight: lux crossing above day_lux and staying above for day_minutes
ends night (semantics of a `numeric_state` trigger with `for`: armed only after a value not above
the limit)."""

import datetime as dt
from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.util import dt as dt_util

from ..areas import area_entities
from ..data import DeviceSettings
from ..features import FeatureOptions
from ..timeutil import in_window
from .controller import DisplayController, Mode


def area_of(hass: HomeAssistant, entity_id: str) -> str | None:
    """Template `area_id(entity)`: the entity's area, else its device's area."""
    entity = er.async_get(hass).async_get(entity_id)
    if entity is None:
        return None
    if entity.area_id:
        return entity.area_id
    device = dr.async_get(hass).async_get(entity.device_id) if entity.device_id else None
    return device.area_id if device else None


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


async def async_setup(hass: HomeAssistant, entry: ConfigEntry) -> Callable[[], None] | None:
    display = entry.runtime_data.display
    options = FeatureOptions.from_entry(entry)
    if display is None:
        return None
    settings = entry.runtime_data.settings
    satellite: str = entry.runtime_data.links.satellite
    lux_entity: str | None = entry.runtime_data.links.light_sensor

    @callback
    def check(_now: dt.datetime) -> None:
        if not settings.night_auto:
            return
        state = hass.states.get(lux_entity) if lux_entity else None
        lux = _float(state.state if state else None)
        area = area_of(hass, satellite)
        lights = [e for e in area_entities(hass, area) if e.startswith("light.")] if area else []
        light_on = any(hass.states.is_state(e, "on") for e in lights)
        if (
            in_window(dt_util.now().time(), options.night_start, options.night_end)
            and display.mode is Mode.NORMAL
            and lights
            and not light_on
            and (lux is None or 0 <= lux <= options.night_lux)
        ):
            display.set_mode(Mode.NIGHT)
        elif display.mode is Mode.NIGHT and light_on:
            display.set_mode(Mode.NORMAL)

    unsubs = [async_track_time_change(hass, check, second=0)]
    if lux_entity:
        unsubs.append(_track_daylight(hass, lux_entity, options, display, settings))

    def unsub() -> None:
        for u in unsubs:
            u()

    return unsub


def _track_daylight(
    hass: HomeAssistant,
    lux_entity: str,
    options: FeatureOptions,
    display: DisplayController,
    settings: DeviceSettings,
) -> Callable[[], None]:
    def above(state: str) -> bool | None:
        """numeric_state `above`; None = not a number (the trigger logs and ignores it)."""
        if state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return False
        try:
            return float(state) > options.day_lux
        except ValueError:
            return None

    current = hass.states.get(lux_entity)
    armed = current is not None and above(current.state) is False
    pending: CALLBACK_TYPE | None = None

    def cancel() -> None:
        nonlocal pending
        if pending:
            pending()
            pending = None

    @callback
    def fire(_now: dt.datetime) -> None:
        nonlocal pending
        pending = None
        if settings.night_auto and display.mode is Mode.NIGHT:
            display.set_mode(Mode.NORMAL)

    @callback
    def changed(event: Event[EventStateChangedData]) -> None:
        nonlocal armed, pending
        if (new := event.data["new_state"]) is None:
            return
        matching = above(new.state)
        if not matching:
            cancel()  # the `for` period needs the condition to hold throughout
            if matching is False:
                armed = True
        elif armed:
            armed = False
            cancel()
            pending = async_call_later(hass, options.day_minutes * 60, fire)

    unsub = async_track_state_change_event(hass, lux_entity, changed)

    def remove() -> None:
        unsub()
        cancel()

    return remove
