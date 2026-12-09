"""Home Assistant's own timers (intent integration) as OpenVoiceDisplay shows them.

Public intents only: OpenVoiceDisplay reads timers through `HassTimerStatus` and starts and cancels
them
through `HassStartTimer` and `HassCancelTimer`, like any intent caller. Exact events come from a
handler (`ha_handler.py`); everything else is learned by polling at the moments that can change
something. A timer that vanishes is never taken for a finished one: only exact events ring.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import partial
from typing import Any

from homeassistant.components.intent.timers import TimerInfo
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.helpers import intent
from homeassistant.helpers.event import (
    TrackStates,
    async_track_point_in_utc_time,
    async_track_state_change_filtered,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN, EVENT_TIMER_WARNING
from ..data import entry_for_device, household
from ..listeners import Listeners

_LOGGER = logging.getLogger(__name__)
HA_TIMERS: HassKey[HaTimerWatcher] = HassKey(f"{DOMAIN}_ha_timers")
FALLBACK_INTERVAL = timedelta(seconds=30)  # automations and text input start timers unseen
AFTER_END = timedelta(seconds=1)  # a read this long after the end of the next timer
SAME_END = 2  # seconds: two reads of one running timer that differ less keep the first end


@dataclass(frozen=True)
class HaTimer:
    id: str
    device_id: str
    name: str
    start: tuple[int, int, int]  # hours, minutes, seconds as the user gave them
    active: bool
    ends_at: datetime  # while paused: when it would end if resumed now
    seconds_left: int = field(compare=False)  # only for paused timers; the end is `ends_at`

    @property
    def start_seconds(self) -> int:
        hours, minutes, seconds = self.start
        return hours * 3600 + minutes * 60 + seconds

    def as_dict(self, now: datetime) -> dict[str, Any]:
        """Same fields as an engine timer (the display and `timer_list` read both alike)."""
        expires = self.ends_at if self.active else now + timedelta(seconds=self.seconds_left)
        return {
            "id": self.id,
            "device_id": self.device_id,
            "kind": "timer",
            "name": self.name,
            "status": "running" if self.active else "paused",
            "created": (expires - timedelta(seconds=self.start_seconds)).isoformat(),
            "expires": expires.isoformat(),
            "original_expires": expires.isoformat(),
            "remaining": max(0, round((expires - now).total_seconds())),
            "source": "ha",
        }


def _from_info(info: TimerInfo, now: datetime) -> HaTimer:
    left = info.seconds_left
    return HaTimer(
        info.id,
        info.device_id or "",
        info.name or "",
        (info.start_hours or 0, info.start_minutes or 0, info.start_seconds or 0),
        info.is_active,
        now + timedelta(seconds=left),
        left,
    )


def _from_status(raw: dict[str, Any], now: datetime) -> HaTimer:
    left = int(raw["total_seconds_left"])
    return HaTimer(
        str(raw["id"]),
        str(raw["device_id"]),
        str(raw["name"]),
        (int(raw["start_hours"]), int(raw["start_minutes"]), int(raw["start_seconds"])),
        bool(raw["is_active"]),
        now + timedelta(seconds=left),
        left,
    )


def split_seconds(total: int) -> dict[str, dict[str, int]]:
    """Duration slots of the timer intents."""
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    parts = {"hours": hours, "minutes": minutes, "seconds": seconds}
    return {key: {"value": value} for key, value in parts.items() if value}


class HaTimerWatcher:
    """Snapshot of all HA timers without a delayed command, kept up to date for the displays."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._timers: dict[str, HaTimer] = {}
        self._listeners: Listeners[[str]] = Listeners()
        self._off = False
        self._unsubs: list[CALLBACK_TYPE] = []
        self._next: CALLBACK_TYPE | None = None
        self._warn: dict[str, CALLBACK_TYPE] = {}
        self._warned: set[str] = set()

    def timers(self, device_id: str | None = None) -> list[HaTimer]:
        found = (t for t in self._timers.values() if device_id in (None, t.device_id))
        return sorted(found, key=lambda t: t.ends_at)

    def get(self, timer_id: str) -> HaTimer | None:
        return self._timers.get(timer_id)

    def add_listener(self, listener: Callable[[str], None]) -> CALLBACK_TYPE:
        """Called with the device id whose timers changed."""
        return self._listeners.add(listener)

    async def async_start(self) -> None:
        tracker = async_track_state_change_filtered(
            self.hass, TrackStates(False, set(), {"assist_satellite"}), self._on_satellite
        )
        self._unsubs = [
            tracker.async_remove,
            async_track_time_interval(self.hass, self._on_interval, FALLBACK_INTERVAL),
        ]
        await self.async_refresh()

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs = []
        self._unschedule()
        for unsub in self._warn.values():
            unsub()
        self._warn.clear()

    # --- reading --------------------------------------------------------------------------------

    async def async_refresh(self) -> None:
        """Read the timers now (after OpenVoiceDisplay changed one, or when something may have)."""
        if self._off:
            return
        now = dt_util.utcnow()
        try:
            response = await intent.async_handle(self.hass, DOMAIN, intent.INTENT_TIMER_STATUS, {})
            raw = response.speech_slots["timers"]
            found = {t.id: t for t in (_from_status(item, now) for item in raw)}
        except (intent.IntentError, KeyError, TypeError, ValueError) as err:
            # `HassTimerStatus` was replaced by something else: HA timers do not show
            self._off = True
            self._timers = {}
            self._unschedule()
            _LOGGER.warning(
                "HA timers do not show: HassTimerStatus has an unexpected shape (%s)", err
            )
            self._listeners.notify("")
            return
        self._set(found)

    @callback
    def request_refresh(self) -> None:
        self.hass.async_create_background_task(self.async_refresh(), f"{DOMAIN} ha timers")

    @callback
    def _on_satellite(self, event: Event[EventStateChangedData]) -> None:
        new = event.data["new_state"]
        old = event.data["old_state"]
        if new is not None and old is not None and new.state == "idle" and old.state != "idle":
            self.request_refresh()

    @callback
    def _on_interval(self, _now: datetime) -> None:
        if self._timers:  # nothing to keep current without a timer (each read is a log line)
            self.request_refresh()

    # --- exact events ---------------------------------------------------------------------------

    @callback
    def apply(self, info: TimerInfo, gone: bool) -> None:
        """An exact event of a handler: the timer changed or ended."""
        found = dict(self._timers)
        if gone:
            found.pop(info.id, None)
        else:
            found[info.id] = _from_info(info, dt_util.utcnow())
        self._set(found)

    # --- snapshot -------------------------------------------------------------------------------

    def _set(self, found: dict[str, HaTimer]) -> None:
        for timer_id, new in found.items():
            old = self._timers.get(timer_id)
            if (
                old
                and old.active
                and new.active
                and abs((new.ends_at - old.ends_at).total_seconds()) < SAME_END
            ):
                found[timer_id] = replace(new, ends_at=old.ends_at)
        changed = {
            (found.get(timer_id) or self._timers[timer_id]).device_id
            for timer_id in self._timers.keys() | found.keys()
            if self._timers.get(timer_id) != found.get(timer_id)
        }
        self._timers = found
        self._schedule()
        self._schedule_warnings()
        for device_id in changed:
            self._listeners.notify(device_id)

    def _schedule(self) -> None:
        self._unschedule()
        ends = [t.ends_at for t in self._timers.values() if t.active]
        if ends:
            self._next = async_track_point_in_utc_time(
                self.hass, self._on_end, min(ends) + AFTER_END
            )

    def _schedule_warnings(self) -> None:
        """`openvoicedisplay_timer_warning` once per timer, `warning_seconds` before it ends."""
        warning = timedelta(seconds=household(self.hass).warning_seconds)
        now = dt_util.utcnow()
        for unsub in self._warn.values():
            unsub()
        self._warn.clear()
        self._warned &= self._timers.keys()
        if not warning:
            return
        for timer in self._timers.values():
            if timer.active and timer.id not in self._warned and timer.ends_at - now > warning:
                self._warn[timer.id] = async_track_point_in_utc_time(
                    self.hass, partial(self._on_warning, timer.id), timer.ends_at - warning
                )

    @callback
    def _on_warning(self, timer_id: str, _now: datetime) -> None:
        self._warn.pop(timer_id, None)
        timer = self._timers.get(timer_id)
        if timer is None or not timer.active or timer_id in self._warned:
            return
        self._warned.add(timer_id)
        if entry_for_device(self.hass, timer.device_id):
            self.hass.bus.async_fire(
                EVENT_TIMER_WARNING,
                {
                    "timer_id": timer.id,
                    "device_id": timer.device_id,
                    "kind": "timer",
                    "name": timer.name,
                },
            )

    def _unschedule(self) -> None:
        if self._next:
            self._next()
            self._next = None

    @callback
    def _on_end(self, _now: datetime) -> None:
        self._next = None
        self.request_refresh()


async def async_start_timer(
    hass: HomeAssistant, device_id: str, seconds: int, name: str, language: str | None = None
) -> None:
    """Start a HA timer for the device; raises an `IntentError` (no timer support, ...)."""
    slots: dict[str, Any] = split_seconds(seconds)
    if name:
        slots["name"] = {"value": name}
    await intent.async_handle(
        hass, DOMAIN, intent.INTENT_START_TIMER, slots, language=language, device_id=device_id
    )


async def async_cancel_timer(hass: HomeAssistant, timer: HaTimer) -> None:
    """Cancel one HA timer, found by its name and start length on its device."""
    slots: dict[str, Any] = {
        f"start_{unit}": {"value": value}
        for unit, value in zip(("hours", "minutes", "seconds"), timer.start, strict=True)
        if value
    }
    if timer.name:
        slots["name"] = {"value": timer.name}
    await intent.async_handle(
        hass, DOMAIN, intent.INTENT_CANCEL_TIMER, slots, device_id=timer.device_id
    )
