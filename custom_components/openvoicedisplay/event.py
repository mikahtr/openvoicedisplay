"""One event entity per device: what happened to its timers, alarms and reminders."""

from collections.abc import Mapping
from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    EVENT_REMINDER_MISSED,
    EVENT_RINGING_STOPPED,
    EVENT_TIMER_EXPIRED,
    EVENT_TIMER_SNOOZED,
    EVENT_TIMER_WARNING,
)
from .data import OpenVoiceDisplayConfigEntry
from .entity import OpenVoiceDisplayEntity

PARALLEL_UPDATES = 0  # push entities, nothing polled

OPENVOICEDISPLAY_EVENT_TYPES = [
    "timer_finished",
    "timer_warning",
    "alarm_ringing",
    "alarm_stopped",
    "alarm_snoozed",
    "reminder_due",
    "reminder_missed",
]
FINISHED = {"timer": "timer_finished", "alarm": "alarm_ringing", "reminder": "reminder_due"}


def event_type(bus_event: str, data: Mapping[str, Any]) -> str | None:
    """Entity event type of a bus event of the engine, ringer or reminders (None: not shown)."""
    kind = data.get("kind")
    if bus_event == EVENT_TIMER_EXPIRED:
        return FINISHED.get(str(kind))
    if bus_event == EVENT_TIMER_WARNING:
        return "timer_warning"
    if bus_event == EVENT_TIMER_SNOOZED:
        return "alarm_snoozed" if kind == "alarm" else None
    if bus_event == EVENT_RINGING_STOPPED:
        return "alarm_stopped" if data.get("alarm") else None
    return "reminder_missed" if bus_event == EVENT_REMINDER_MISSED else None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OpenVoiceDisplayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([OpenVoiceDisplayEvent(hass, entry)])


class OpenVoiceDisplayEvent(OpenVoiceDisplayEntity, EventEntity):
    _attr_event_types = OPENVOICEDISPLAY_EVENT_TYPES
    _attr_icon = "mdi:bell-ring-outline"
    _unrecorded_attributes = frozenset({"name"})  # reminder names stay out of the recorder

    def __init__(self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
        super().__init__(hass, entry, "events")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        for bus_event in (
            EVENT_TIMER_EXPIRED,
            EVENT_TIMER_WARNING,
            EVENT_TIMER_SNOOZED,
            EVENT_RINGING_STOPPED,
            EVENT_REMINDER_MISSED,
        ):
            self.async_on_remove(self.hass.bus.async_listen(bus_event, self._on_bus_event))

    @callback
    def _on_bus_event(self, event: Event) -> None:
        if event.data.get("device_id") != self._entry.runtime_data.device_id:
            return
        if (kind := event_type(str(event.event_type), event.data)) is None:
            return
        attributes = {"kind": kind.split("_")[0]}
        if "name" in event.data:
            attributes["name"] = event.data["name"]
        if "timer_id" in event.data:
            attributes["id"] = event.data["timer_id"]
        self._trigger_event(kind, attributes)
        self.async_write_ha_state()
