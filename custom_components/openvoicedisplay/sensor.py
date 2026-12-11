"""Timers of one device."""

from datetime import datetime
from typing import Any, cast

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import quiet, settings
from .assistant.setup import assistant_sensors
from .const import (
    ASSISTANT_ID,
    CONF_CALENDAR_DAYS,
    CONF_DAYS,
    CONF_HOURS,
    CONF_MAX_EVENTS,
    CONF_WEATHER,
)
from .data import AssistantData, OpenVoiceDisplayConfigEntry
from .data_sources.calendar import CalendarSensor
from .data_sources.weather import WeatherSensor
from .entity import OpenVoiceDisplayEntity
from .timers.engine import ENGINE
from .timers.ha_timers import HA_TIMERS, HaTimer
from .timers.models import Kind, Status, Timer

PARALLEL_UPDATES = 0  # push entities, nothing polled


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OpenVoiceDisplayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    if entry.unique_id == ASSISTANT_ID:
        # the assistant entry carries AssistantData, not the device's OpenVoiceDisplayData
        assistant_entry = cast("ConfigEntry[AssistantData]", entry)
        async_add_entities([*assistant_sensors(hass), *_data_sensors(hass, assistant_entry)])
        return
    entities: list[SensorEntity] = [
        TimersSensor(hass, entry),
        NextAlarmSensor(hass, entry, "next_alarm"),
        NextTimerSensor(hass, entry, "next_timer"),
        TimerStatusSensor(hass, entry, "timer_status"),
        QuietReasonSensor(hass, entry),
    ]
    if entry.runtime_data.display:
        entities.append(CurrentViewSensor(hass, entry))
    async_add_entities(entities)


class EngineSensor(OpenVoiceDisplayEntity, SensorEntity):
    """A sensor of the device's timers, pushed by the timer engine."""

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.hass.data[ENGINE].add_listener(self._on_change))
        if watcher := self.hass.data.get(HA_TIMERS):
            self.async_on_remove(watcher.add_listener(self._on_change))

    @callback
    def _on_change(self, device_id: str) -> None:
        if device_id == self._entry.runtime_data.device_id:
            self.async_write_ha_state()

    @property
    def _timers(self) -> list[Timer]:
        return self.hass.data[ENGINE].list(self._entry.runtime_data.device_id)

    @property
    def _ha_timers(self) -> list[HaTimer]:
        """HA timers of the device's satellite (the device's own handler or ours counts them)."""
        watcher = self.hass.data.get(HA_TIMERS)
        return watcher.timers(self._entry.runtime_data.device_id) if watcher else []


class TimersSensor(EngineSensor):
    """State = number of timers; attribute `timers` for cards and templates."""

    _attr_icon = "mdi:timer-outline"
    _unrecorded_attributes = frozenset({"timers"})  # reminder names stay out of the recorder

    def __init__(self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
        super().__init__(hass, entry, "timers")

    @property
    def native_value(self) -> int:
        return sum(t.status is not Status.PENDING for t in self._timers) + len(self._ha_timers)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        timers = self._timers
        now = dt_util.utcnow()
        return {
            "device_id": self._entry.runtime_data.device_id,  # satellite device, for lookups
            "timers": [
                *(t.as_dict() for t in timers),
                *(t.as_dict(now) for t in self._ha_timers),
            ],
            "ringing": any(t.status is Status.RINGING for t in timers),
        }


class _NextSensor(EngineSensor):
    """When the next timer of one kind ends (the frontend counts down)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _unrecorded_attributes = frozenset({"name"})  # reminder names stay out of the recorder
    _kind: Kind
    _statuses: tuple[Status, ...]

    @property
    def _next(self) -> tuple[datetime, str] | None:
        """End and name of the next one."""
        found = [
            (t.expires, t.name)
            for t in self._timers
            if t.kind is self._kind and t.status in self._statuses
        ]
        if self._kind is Kind.TIMER:
            found += [(t.ends_at, t.name) for t in self._ha_timers if t.active]
        return min(found, key=lambda x: x[0]) if found else None

    @property
    def native_value(self) -> datetime | None:
        return nxt[0] if (nxt := self._next) else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        nxt = self._next
        return {"name": nxt[1] if nxt else None}


class NextAlarmSensor(_NextSensor):
    _attr_icon = "mdi:alarm"
    _kind = Kind.ALARM
    _statuses = (Status.RUNNING, Status.SNOOZED)


class NextTimerSensor(_NextSensor):
    _attr_icon = "mdi:timer-sand"
    _kind = Kind.TIMER
    _statuses = (Status.RUNNING,)


class TimerStatusSensor(EngineSensor):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_icon = "mdi:timer-cog-outline"

    def __init__(self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry, key: str) -> None:
        super().__init__(hass, entry, key)
        self._attr_options = ["idle", "running", "ringing"]

    @property
    def native_value(self) -> str:
        timers = self._timers
        if any(t.status is Status.RINGING for t in timers):
            return "ringing"
        if self._ha_timers or any(
            t.kind is Kind.TIMER and t.status is Status.RUNNING for t in timers
        ):
            return "running"
        return "idle"


class CurrentViewSensor(OpenVoiceDisplayEntity, SensorEntity):
    """Name of the view the display shows."""

    _attr_icon = "mdi:monitor-dashboard"

    def __init__(self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
        super().__init__(hass, entry, "current_view")
        assert entry.runtime_data.display is not None
        self._display = entry.runtime_data.display

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._display.add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> str:
        return self._display.view


class QuietReasonSensor(OpenVoiceDisplayEntity, SensorEntity):
    """The first reason why the device stays quiet."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_icon = "mdi:volume-off"
    follows_satellite = True

    def __init__(self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
        super().__init__(hass, entry, "quiet_reason")
        self._attr_options = ["none", *quiet.REASON_STATES.values()]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(quiet.async_track(self.hass, self._entry, self.async_write_ha_state))

    @property
    def native_value(self) -> str:
        reasons = quiet.reasons(self.hass, self._entry)
        return quiet.REASON_STATES[reasons[0]] if reasons else "none"


def _data_sensors(hass: HomeAssistant, entry: ConfigEntry[AssistantData]) -> list[SensorEntity]:
    options = entry.options
    entities: list[SensorEntity] = []
    if weather := settings.get(hass, options, CONF_WEATHER):
        entities.append(
            WeatherSensor(
                weather,
                int(settings.get(hass, options, CONF_HOURS)),
                int(settings.get(hass, options, CONF_DAYS)),
            )
        )
    calendar = CalendarSensor(
        entry,
        int(settings.get(hass, options, CONF_CALENDAR_DAYS)),
        int(settings.get(hass, options, CONF_MAX_EVENTS)),
    )
    entry.runtime_data.calendar_sensor = calendar
    entities.append(calendar)
    return entities
