"""Turns a device's ringing on and off while any of its timers rings.

All switching runs in `_sync()` under one lock, so quick ring/stop sequences end in the
state the timers ask for. Service calls never raise: an offline device must not break
setup, stopping or the threshold restore.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.intent import IntentError
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .. import satellite as sat
from ..const import (
    ALARM_REPEAT_SECONDS,
    ALARM_SOUND_SECONDS,
    ALARM_SOUND_URL,
    CONF_ALARM_SOUND,
    DOMAIN,
    EVENT_RINGING_STOPPED,
)
from ..data import OpenVoiceDisplayConfigEntry, household
from ..store import VersionedStore
from .engine import TimerEngine
from .ha_timers import async_start_timer
from .models import Kind, Timer

_LOGGER = logging.getLogger(__name__)
OWN_OFF_WINDOW = timedelta(seconds=5)  # an "off" this soon after our turn_off is our own
_GONE = (None, STATE_UNAVAILABLE, STATE_UNKNOWN)


class Ringer:
    """One per device: alarm switch or sound loop, plus the wake-word threshold."""

    def __init__(
        self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry, engine: TimerEngine
    ) -> None:
        self.hass = hass
        self._entry = entry
        self._engine = engine
        self._data = entry.runtime_data
        self._store = VersionedStore(hass, 1, f"{DOMAIN}.ringer.{entry.entry_id}")
        self._lock = asyncio.Lock()
        self._previous_threshold: float | None = None
        self._previous_volume: float | None = None
        self._wanted = False  # timers ask for ringing
        self._alarm_rang = False  # an alarm was among the ringing timers
        self._snoozed = False  # the ringing alarm was snoozed, not stopped
        self._sounding = False  # ringing was switched on
        self._stop_source = "service"
        self._next_stop_source = "service"
        self._own_off_until: datetime | None = None
        self._sound_unsub: Callable[[], None] | None = None
        self._timeout_unsub: Callable[[], None] | None = None
        self._unsubs: list[Callable[[], None]] = []

    async def async_start(self) -> None:
        stored = await self._store.async_load() or {}
        self._previous_threshold = stored.get("previous_threshold")
        links = self._data.links
        self._unsubs.append(self._engine.add_listener(self._on_timers))
        if links.alarm:
            self._unsubs.append(
                async_track_state_change_event(self.hass, links.alarm, self._on_alarm_switch)
            )
        if links.wake_threshold:
            self._unsubs.append(
                async_track_state_change_event(self.hass, links.wake_threshold, self._on_threshold)
            )
        # device entities are only reliable once HA has started
        self._unsubs.append(async_at_started(self.hass, self._on_started))

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._wanted = False
        async with self._lock:
            if self._sounding:
                await self._stop_ringing(fire_event=False)

    def stop_ringing(self, timer_ids: list[str] | None, snooze: bool) -> dict[str, Any]:
        """Snooze or end ringing timers (all ringing ones if no ids are given)."""
        ringing = self._engine.ringing(self._data.device_id)
        chosen = [t for t in ringing if timer_ids is None or t.id in timer_ids]
        for timer in chosen:
            if snooze:
                home = household(self.hass)
                minutes = home.extend_minutes if timer.kind is Kind.TIMER else home.snooze_minutes
                self._snoozed |= timer.kind is Kind.ALARM  # before: the stop may run at once
                if timer.origin == "ha":
                    self._extend_ha_timer(timer, minutes)
                else:
                    self._engine.snooze(timer.id, minutes)
            else:
                self._engine.cancel(timer.id)
        return {"count": len(chosen), "alarm": any(t.kind is Kind.ALARM for t in chosen)}

    def _extend_ha_timer(self, timer: Timer, minutes: int) -> None:
        """A finished HA timer runs on as a new HA timer; the ringing entry ends."""
        self._engine.cancel(timer.id)
        self.hass.async_create_task(self._start_ha_timer(timer.name, minutes))

    async def _start_ha_timer(self, name: str, minutes: int) -> None:
        try:
            await async_start_timer(self.hass, self._data.device_id, minutes * 60, name)
        except IntentError as err:
            _LOGGER.warning("%s: the timer could not run on: %s", self._entry.title, err)

    # --- reacting -----------------------------------------------------------------------------

    @callback
    def _on_started(self, _hass: HomeAssistant) -> None:
        self._wanted = bool(self._engine.ringing(self._data.device_id))
        self._schedule_sync()

    @callback
    def _on_timers(self, device_id: str) -> None:
        if device_id != self._data.device_id:
            return
        ringing = self._engine.ringing(device_id)
        wanted = bool(ringing)
        self._alarm_rang |= any(t.kind is Kind.ALARM for t in ringing)
        if wanted == self._wanted:
            return
        self._wanted = wanted
        if not wanted:
            self._stop_source, self._next_stop_source = self._next_stop_source, "service"
        self._schedule_sync()

    @callback
    def _on_alarm_switch(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        old_state = old.state if old else None
        new_state = new.state if new else None
        if new_state != "off":
            return
        if old_state == STATE_ON:
            own = self._own_off_until is not None and dt_util.utcnow() < self._own_off_until
            if self._wanted and not own:  # stopped on the device
                self._next_stop_source = "device"
                self.stop_ringing(None, snooze=False)
        elif old_state in _GONE and self._wanted and self._sounding:
            # device came back while ringing: the earlier turn_on was skipped
            self.hass.async_create_task(
                self._call("switch", "turn_on", {"entity_id": self._data.links.alarm})
            )

    @callback
    def _on_timeout(self, _now: datetime) -> None:
        """Nobody stopped it: end all ringing timers of the device."""
        self._timeout_unsub = None
        self._next_stop_source = "timeout"
        self.stop_ringing(None, snooze=False)

    @callback
    def _on_threshold(self, event: Event[EventStateChangedData]) -> None:
        new = event.data["new_state"]
        if new and new.state not in _GONE and not self._wanted and self._previous_threshold:
            self._schedule_sync()

    @callback
    def _schedule_sync(self) -> None:
        self.hass.async_create_task(self._sync())

    async def _sync(self) -> None:
        async with self._lock:
            if self._wanted and not self._sounding:
                self._sounding = True
                await self._start_ringing()
            elif not self._wanted and self._sounding:
                self._sounding = False
                await self._stop_ringing()
            elif not self._wanted and self._previous_threshold is not None:
                await self._restore_threshold()  # left over from a restart or offline device

    # --- ringing ------------------------------------------------------------------------------

    async def _start_ringing(self) -> None:
        if minutes := household(self.hass).ring_timeout_minutes:
            self._timeout_unsub = async_call_later(self.hass, minutes * 60, self._on_timeout)
        links = self._data.links
        await self._raise_volume()
        own_sound = self._entry.options.get(CONF_ALARM_SOUND)
        if links.alarm:
            await self._call("switch", "turn_on", {"entity_id": links.alarm})
        elif not own_sound and sat.can_announce(self.hass, links.satellite):
            self._sound_unsub = self._announce_loop(links.satellite)
        elif links.media_player:
            player = links.media_player
            sound = own_sound or ALARM_SOUND_URL
            repeat = ALARM_REPEAT_SECONDS if own_sound else ALARM_SOUND_SECONDS

            @callback
            def play(_now: object = None) -> None:
                self.hass.async_create_task(self._play(player, sound))

            play()
            self._sound_unsub = async_track_time_interval(
                self.hass, play, timedelta(seconds=repeat)
            )
        await self._lower_threshold()

    async def _stop_ringing(self, fire_event: bool = True) -> None:
        if self._timeout_unsub:
            self._timeout_unsub()
            self._timeout_unsub = None
        links = self._data.links
        if links.alarm:
            self._own_off_until = dt_util.utcnow() + OWN_OFF_WINDOW
            await self._call("switch", "turn_off", {"entity_id": links.alarm})
        if self._sound_unsub:
            self._sound_unsub()
            self._sound_unsub = None
        await self._restore_threshold()
        await self._restore_volume()
        if fire_event:
            self.hass.bus.async_fire(
                EVENT_RINGING_STOPPED,
                {
                    "device_id": self._data.device_id,
                    "source": self._stop_source,
                    "alarm": self._alarm_rang and not self._snoozed,
                },
            )
        self._alarm_rang = self._snoozed = False

    def _announce_loop(self, satellite: str) -> CALLBACK_TYPE:
        """Built-in sound on the satellite, again and again. Only while idle: an announcement
        cancels a running voice command, which would swallow the user's "stop"."""
        next_at = dt_util.utcnow()

        @callback
        def tick(_now: object = None) -> None:
            nonlocal next_at
            now = dt_util.utcnow()
            if now < next_at or not self.hass.states.is_state(satellite, "idle"):
                return
            next_at = now + timedelta(seconds=ALARM_SOUND_SECONDS)
            self.hass.async_create_task(
                self._call(
                    "assist_satellite",
                    "announce",
                    {"entity_id": satellite, "media_id": ALARM_SOUND_URL, "preannounce": False},
                )
            )

        tick()
        return async_track_time_interval(self.hass, tick, timedelta(seconds=1))

    async def _play(self, media_player: str, sound: str) -> None:
        await self._call(
            "media_player",
            "play_media",
            {"entity_id": media_player, "media_content_id": sound, "media_content_type": "music"},
        )

    async def _raise_volume(self) -> None:
        """Alarm volume on the media player while ringing (0 = leave as is); the old one returns."""
        player = self._data.links.media_player
        percent = self._data.settings.alarm_volume
        state = self.hass.states.get(player) if player else None
        if not percent or state is None:
            return
        level = state.attributes.get("volume_level")
        if isinstance(level, int | float):
            self._previous_volume = float(level)
        await self._call(
            "media_player", "volume_set", {"entity_id": player, "volume_level": percent / 100}
        )

    async def _restore_volume(self) -> None:
        player = self._data.links.media_player
        if self._previous_volume is None or not player:
            return
        level, self._previous_volume = self._previous_volume, None
        await self._call("media_player", "volume_set", {"entity_id": player, "volume_level": level})

    async def _lower_threshold(self) -> None:
        target = self._data.settings.alarm_wake_threshold
        entity = self._data.links.wake_threshold
        state = self.hass.states.get(entity) if entity else None
        if not target or state is None:
            return
        try:
            current = float(state.state)
        except ValueError:
            return
        if self._previous_threshold is None:  # keep the original across restarts
            self._previous_threshold = current
            await self._save()  # stored before the device changes
        if target < current:
            await self._call("number", "set_value", {"entity_id": entity, "value": target})

    async def _restore_threshold(self) -> None:
        entity = self._data.links.wake_threshold
        if self._previous_threshold is None or not entity:
            return
        state = self.hass.states.get(entity)
        if state is None or state.state in _GONE:
            return  # device offline: keep the value, _on_threshold retries
        value, self._previous_threshold = self._previous_threshold, None
        await self._save()
        await self._call("number", "set_value", {"entity_id": entity, "value": value})

    async def _save(self) -> None:
        await self._store.async_save({"previous_threshold": self._previous_threshold})

    async def _call(self, domain: str, service: str, data: dict[str, Any]) -> None:
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except HomeAssistantError as err:
            _LOGGER.warning("%s.%s for %s failed: %s", domain, service, data.get("entity_id"), err)
