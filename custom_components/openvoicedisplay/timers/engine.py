"""Persistent timer engine shared by all openvoicedisplay devices."""

import builtins
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from functools import partial

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.event import async_call_later, async_track_point_in_utc_time
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.ulid import ulid_now

from ..const import (
    DEFAULT_RING_TIMEOUT_MINUTES,
    DOMAIN,
    EVENT_TIMER_EXPIRED,
    EVENT_TIMER_SNOOZED,
    EVENT_TIMER_WARNING,
)
from ..data import entry_for_device, household
from ..listeners import Listeners
from ..store import VersionedStore
from .models import Kind, Status, Timer, resolve_at

_LOGGER = logging.getLogger(__name__)
STORAGE_VERSION = 1
TIMERS_STORE = f"{DOMAIN}.timers"
SAVE_DELAY = 1
ENGINE: HassKey[TimerEngine] = HassKey(f"{DOMAIN}_engine")
MAX_TIMERS_PER_DEVICE = 50
MAX_SECONDS = 366 * 86400
PENDING_FOR = timedelta(hours=24)  # a reminder nobody confirmed is dropped this long after firing


class TimerEngine:
    """Owns all timers; notifies listeners with the device id on every change."""

    def __init__(self, hass: HomeAssistant, warning_seconds: Callable[[str], int]) -> None:
        self.hass = hass
        self._warning_seconds = warning_seconds
        self._store = VersionedStore(hass, STORAGE_VERSION, TIMERS_STORE)
        self._timers: dict[str, Timer] = {}
        self._scheduled: dict[str, list[CALLBACK_TYPE]] = {}
        self._listeners: Listeners[[str]] = Listeners()

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        for raw in data.get("timers", []):
            try:
                timer = Timer.from_dict(raw)
            except (KeyError, TypeError, ValueError) as err:  # corrupt or a newer format
                _LOGGER.warning("Stored timer skipped (%s): %r", err, raw)
                continue
            self._timers[timer.id] = timer
        # missed expiries fire only once HA has fully started (automations loaded)
        async_at_started(self.hass, self._on_started)

    @callback
    def _on_started(self, _hass: HomeAssistant) -> None:
        self._schedule_all()

    @callback
    def _schedule_all(self) -> None:
        for timer in list(self._timers.values()):
            if timer.status is not Status.RINGING:
                self._schedule(timer)
            else:
                self._limit_unattended(timer)

    # --- public API ---------------------------------------------------------------------------

    def start(
        self,
        device_id: str,
        kind: Kind,
        *,
        seconds: int | None = None,
        at: str | None = None,
        name: str = "",
    ) -> Timer:
        now = dt_util.utcnow()
        if seconds is not None and at is None:
            if seconds <= 0:
                raise ValueError("seconds must be positive")
            if seconds > MAX_SECONDS:
                raise ValueError("seconds must be at most one year")
            expires = now + timedelta(seconds=seconds)
        elif at is not None and seconds is None:
            expires = resolve_at(at, now)
        else:
            raise ValueError("Give exactly one of seconds or at")
        if len(self.list(device_id)) >= MAX_TIMERS_PER_DEVICE:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="too_many_timers",
                translation_placeholders={"limit": str(MAX_TIMERS_PER_DEVICE)},
            )
        timer = Timer(ulid_now(), device_id, kind, name, now, expires, expires)
        self._timers[timer.id] = timer
        self._schedule(timer)
        self._changed(device_id)
        return timer

    def ring(
        self, device_id: str, name: str, started: int, origin: str, timer_id: str = ""
    ) -> Timer:
        """A timer of another system just ended: it rings now (`started` = its length in s)."""
        now = dt_util.utcnow()
        timer = Timer(
            timer_id or ulid_now(),
            device_id,
            Kind.TIMER,
            name,
            now - timedelta(seconds=started),
            now,
            now,
            origin=origin,
        )
        self._timers[timer.id] = timer
        self._expire(timer)
        return timer

    def list(self, device_id: str | None = None) -> list[Timer]:
        timers = (t for t in self._timers.values() if device_id in (None, t.device_id))
        return sorted(timers, key=lambda t: t.expires)

    def ringing(self, device_id: str) -> builtins.list[Timer]:
        return [t for t in self.list(device_id) if t.status is Status.RINGING]

    def pending(self, device_id: str) -> builtins.list[Timer]:
        """Fired reminders not confirmed yet."""
        return [t for t in self.list(device_id) if t.status is Status.PENDING]

    def mark(self, timer_id: str, *, announced: bool = False, mentioned: bool = False) -> None:
        """Note on a pending reminder that it was announced now / mentioned by the assistant."""
        if (timer := self._timers.get(timer_id)) is None:
            return
        if announced:
            timer.announced = dt_util.utcnow()
        if mentioned:
            timer.mentioned = True
        self._changed(timer.device_id)

    def unmark_announced(self, timer_id: str) -> None:
        """The announcement was not heard (or the assistant took over): no confirming by voice."""
        if (timer := self._timers.get(timer_id)) is not None and timer.announced is not None:
            timer.announced = None
            self._changed(timer.device_id)

    def drop_pending_at(self, timer_id: str, when: datetime) -> None:
        """Drop a pending reminder at `when` instead of a day after firing."""
        if (timer := self._timers.get(timer_id)) is not None:
            timer.drop_at = when
            self._schedule(timer)
            self._changed(timer.device_id)

    def cancel(self, timer_id: str) -> bool:
        timer = self._timers.pop(timer_id, None)
        if timer is None:
            return False
        self._unschedule(timer_id)
        self._changed(timer.device_id)
        return True

    def snooze(self, timer_id: str, minutes: int) -> bool:
        """Ring again in `minutes`: a timer runs on as a new timer of that length, others snooze."""
        timer = self._timers.get(timer_id)
        if timer is None:
            return False
        now = dt_util.utcnow()
        timer.expires = now + timedelta(minutes=minutes)
        if timer.kind is Kind.TIMER:
            timer.status, timer.created, timer.original_expires = Status.RUNNING, now, timer.expires
        else:
            timer.status = Status.SNOOZED
        self._schedule(timer)
        self.hass.bus.async_fire(EVENT_TIMER_SNOOZED, self._event_data(timer))
        self._changed(timer.device_id)
        return True

    @callback
    def async_shutdown(self) -> None:
        """Cancel scheduled callbacks (HA stop, tests)."""
        for timer_id in list(self._scheduled):
            self._unschedule(timer_id)

    def remove_device(self, device_id: str) -> None:
        """Forget all timers of a device that was removed from openvoicedisplay."""
        for timer in self.list(device_id):
            self.cancel(timer.id)

    async def async_remove_store(self) -> None:
        """Delete the stored timers together with a pending save."""
        await self._store.async_remove()

    def add_listener(self, listener: Callable[[str], None]) -> Callable[[], None]:
        return self._listeners.add(listener)

    # --- internals ----------------------------------------------------------------------------

    def _schedule(self, timer: Timer) -> None:
        self._unschedule(timer.id)
        now = dt_util.utcnow()
        if timer.status is Status.PENDING:
            if (drop := timer.drop_at or timer.expires + PENDING_FOR) <= now:
                self.cancel(timer.id)
                return
            self._scheduled[timer.id] = [
                async_track_point_in_utc_time(self.hass, partial(self._on_drop, timer.id), drop)
            ]
            return
        if timer.expires <= now:
            if timer.kind is not Kind.REMINDER and now - timer.expires > self._ring_timeout():
                self.cancel(timer.id)  # missed for longer than it would have rung: stays silent
            else:
                self._expire(timer)
            return
        handles = [
            async_track_point_in_utc_time(
                self.hass, partial(self._on_expire, timer.id), timer.expires
            )
        ]
        warning = self._warning_seconds(timer.device_id)
        warn_at = timer.expires - timedelta(seconds=warning)
        if warning and timer.status is Status.RUNNING and warn_at > now:
            handles.append(
                async_track_point_in_utc_time(
                    self.hass, partial(self._on_warning, timer.id), warn_at
                )
            )
        self._scheduled[timer.id] = handles

    def _unschedule(self, timer_id: str) -> None:
        for unsub in self._scheduled.pop(timer_id, []):
            unsub()

    @callback
    def _on_warning(self, timer_id: str, _now: datetime) -> None:
        if timer := self._timers.get(timer_id):
            self.hass.bus.async_fire(EVENT_TIMER_WARNING, self._event_data(timer))

    @callback
    def _on_expire(self, timer_id: str, _now: datetime) -> None:
        self._scheduled.pop(timer_id, None)
        if timer := self._timers.get(timer_id):
            self._expire(timer)

    @callback
    def _on_drop(self, timer_id: str, _now: datetime) -> None:
        self._scheduled.pop(timer_id, None)
        self.cancel(timer_id)

    def _expire(self, timer: Timer) -> None:
        self.hass.bus.async_fire(EVENT_TIMER_EXPIRED, self._event_data(timer))
        if timer.kind is Kind.REMINDER:
            timer.status = Status.PENDING  # until confirmed (reminders.py) or a day later
            self._schedule(timer)
        else:
            timer.status = Status.RINGING
            self._limit_unattended(timer)
        self._changed(timer.device_id)

    def _limit_unattended(self, timer: Timer) -> None:
        """A ringing entry of a device without a ringer (entry disabled or gone) ends after the
        normal ring timeout; the ringer of a loaded device ends it itself."""
        entry = entry_for_device(self.hass, timer.device_id)
        if entry is not None and entry.runtime_data.ringer is not None:
            return
        self._unschedule(timer.id)
        self._scheduled[timer.id] = [
            async_call_later(
                self.hass,
                self._ring_timeout().total_seconds(),
                partial(self._on_unattended, timer.id),
            )
        ]

    def _ring_timeout(self) -> timedelta:
        minutes = household(self.hass).ring_timeout_minutes or DEFAULT_RING_TIMEOUT_MINUTES
        return timedelta(minutes=minutes)

    @callback
    def _on_unattended(self, timer_id: str, _now: datetime) -> None:
        self._scheduled.pop(timer_id, None)
        timer = self._timers.get(timer_id)
        if timer is None or timer.status is not Status.RINGING:
            return
        entry = entry_for_device(self.hass, timer.device_id)
        if entry is None or entry.runtime_data.ringer is None:
            self.cancel(timer_id)

    @staticmethod
    def _event_data(timer: Timer) -> dict[str, str]:
        return {
            "timer_id": timer.id,
            "device_id": timer.device_id,
            "kind": timer.kind.value,
            "name": timer.name,
        }

    def _changed(self, device_id: str) -> None:
        self._store.async_delay_save(
            lambda: {"timers": [t.as_dict() for t in self._timers.values()]}, SAVE_DELAY
        )
        self._listeners.notify(device_id)
