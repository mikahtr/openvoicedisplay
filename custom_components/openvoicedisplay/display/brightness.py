"""Automatic screen brightness from lux.

Triggers: lux unchanged for lux_stable_seconds, leaving night (after NightBrightness restored the
brightness), OpenVoiceDisplay's own "automatic brightness" switch on for 5 s. Guard: not night,
switch on,
lux and brightness numbers, |target - brightness| ≥ tolerance. Then every second a tenth of the rest
(floor, ≥ 1) towards the target, re-reading both, until < 1 away, night, switch off or 120 steps.
One run at a time."""

import asyncio
import datetime as dt
import logging
import math
from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later, async_track_state_change_event

from ..const import DOMAIN
from ..features import FeatureOptions
from .controller import DisplayController, Mode

_LOGGER = logging.getLogger(__name__)

STEP_SECONDS: float = 1
SWITCH_ON_SECONDS = 5
MAX_STEPS = 120


def target(lux: float, o: FeatureOptions) -> float | None:
    """Old brightness template: clamp(round(f·ln(lux+1) + o)). HA's `round(0)` is Python's round
    (half to even); None where the template fails (log of a value ≤ 0)."""
    try:
        value = round(o.brightness_factor * math.log(lux + 1) + o.brightness_offset)
    except ValueError:
        return None
    return max(o.brightness_min, min(o.brightness_max, value))


def _number(state: str | None) -> float | None:
    """Template `is_number`: a finite float."""
    try:
        value = float(state) if state is not None else math.nan
    except ValueError:
        return None
    return value if math.isfinite(value) else None


class AutoBrightness:
    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        display: DisplayController,
        options: FeatureOptions,
        lux: str,
        brightness: str,
    ) -> None:
        self.hass, self._entry, self._display, self._o = hass, entry, display, options
        self._lux, self._brightness = lux, brightness
        self._settings = entry.runtime_data.settings
        self._running = False

    def _state(self, entity_id: str) -> str | None:
        state = self.hass.states.get(entity_id)
        return state.state if state else None

    def _float0(self, entity_id: str) -> float:
        """Template `states(x) | float(0)`."""
        try:
            return float(self._state(entity_id) or "")
        except ValueError:
            return 0

    @callback
    def check(self) -> None:
        if self._running or self._display.mode is Mode.NIGHT or not self._settings.auto_brightness:
            return
        lux, now = _number(self._state(self._lux)), _number(self._state(self._brightness))
        if lux is None or now is None:
            return
        goal = target(lux, self._o)
        if goal is None or abs(goal - now) < self._o.brightness_tolerance:
            return
        self._running = True
        self._entry.async_create_background_task(self.hass, self._run(), f"{DOMAIN} brightness")

    async def _run(self) -> None:
        try:
            for index in range(1, MAX_STEPS + 1):
                goal = target(self._float0(self._lux), self._o)
                if goal is None:
                    return
                now = self._float0(self._brightness)
                step = max(1, math.floor(abs(goal - now) / 10))
                value = now + step if goal > now else now - step
                await self.hass.services.async_call(
                    "number",
                    "set_value",
                    {"entity_id": self._brightness, "value": value},
                    blocking=True,
                )
                await asyncio.sleep(STEP_SECONDS)
                goal = target(self._float0(self._lux), self._o)
                if (
                    goal is None
                    or abs(goal - self._float0(self._brightness)) < 1
                    or self._display.mode is Mode.NIGHT
                    or not self._settings.auto_brightness
                    or index >= MAX_STEPS
                ):
                    return
        except HomeAssistantError as err:
            _LOGGER.warning("Setting %s failed: %s", self._brightness, err)
        finally:
            self._running = False


async def async_setup(hass: HomeAssistant, entry: ConfigEntry) -> Callable[[], None] | None:
    display: DisplayController | None = entry.runtime_data.display
    options = FeatureOptions.from_entry(entry)
    links = entry.runtime_data.links
    if display is None:
        return None
    if not links.light_sensor or not links.brightness:
        return None  # the guard could never pass
    switch = er.async_get(hass).async_get_entity_id(
        "switch", DOMAIN, f"{entry.runtime_data.device_id}_auto_brightness"
    )
    if switch is None:
        return None
    auto = AutoBrightness(hass, entry, display, options, links.light_sensor, links.brightness)
    timers: dict[str, CALLBACK_TYPE] = {}

    def cancel(key: str) -> None:
        if unsub := timers.pop(key, None):
            unsub()

    def later(key: str, seconds: float) -> None:
        @callback
        def fire(_now: dt.datetime) -> None:
            timers.pop(key, None)
            auto.check()

        cancel(key)
        timers[key] = async_call_later(hass, seconds, fire)

    @callback
    def lux_changed(event: Event[EventStateChangedData]) -> None:
        # state trigger with `for`: a new value restarts the period (attribute-only changes don't)
        old, new = event.data["old_state"], event.data["new_state"]
        if new is not None and (old is None or old.state != new.state):
            later("lux", options.lux_stable_seconds)

    @callback
    def switch_changed(event: Event[EventStateChangedData]) -> None:
        # state trigger `to: "on"` with `for: 5 s`
        old, new = event.data["old_state"], event.data["new_state"]
        if new is None or new.state != "on":
            cancel("switch")
        elif old is None or old.state != "on":
            later("switch", SWITCH_ON_SECONDS)

    unsubs = [
        async_track_state_change_event(hass, auto._lux, lux_changed),
        async_track_state_change_event(hass, switch, switch_changed),
        entry.runtime_data.night.add_left_listener(auto.check),
    ]

    def unsub() -> None:
        for u in unsubs:
            u()
        for key in list(timers):
            cancel(key)

    return unsub
