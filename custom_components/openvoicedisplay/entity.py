"""Base entity: one openvoicedisplay device per satellite, linked to it via `via_device_id`.

HA devices belong to exactly one config entry, so openvoicedisplay cannot add entities to the
satellite's own device; the link keeps them together in the UI.

Availability rule: an entity is unavailable while the linked satellite entity is missing or
unavailable only when its state describes the satellite itself (`follows_satellite`: the quiet
sensors, built from its do-not-disturb switch and area). openvoicedisplay's own state stays
available
without the satellite, because it is kept and used without it: timers and their events (they run
in Home Assistant), the settings (applied when the satellite is back) and the display entities
(the display is a browser, not the satellite).
"""

import logging
from collections.abc import Callable

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.event import async_track_state_change_event

from .const import ASSISTANT_ID, DOMAIN, NAME
from .data import OpenVoiceDisplayConfigEntry, device_name
from .listeners import Listeners

_LOGGER = logging.getLogger(__name__)


def settings_url(entry_id: str | None = None) -> str:
    """Link to the settings in the panel (the main entry's without an id); Home Assistant opens a
    `homeassistant://` link inside its own frontend."""
    return f"homeassistant://{DOMAIN}#settings" + (f"/{entry_id}" if entry_id else "")


# the one device of every entity of the main entry
MAIN_DEVICE = DeviceInfo(
    identifiers={(DOMAIN, ASSISTANT_ID)},
    name=NAME,
    entry_type=DeviceEntryType.SERVICE,
    configuration_url=settings_url(),
)


class SatelliteAvailability:
    """Whether the satellite entity of a device entry exists and is not unavailable. The loss is
    logged once, and the recovery once after a logged loss (not the first appearance at start)."""

    def __init__(self, hass: HomeAssistant, entity_id: str, title: str) -> None:
        self._hass = hass
        self._entity_id = entity_id
        self._title = title
        self._listeners: Listeners[[]] = Listeners()
        self._lost = False
        self.available = self._current()

    def _current(self) -> bool:
        state = self._hass.states.get(self._entity_id)
        return state is not None and state.state != STATE_UNAVAILABLE

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        return self._listeners.add(listener)

    @callback
    def start(self) -> Callable[[], None]:
        return async_track_state_change_event(self._hass, self._entity_id, self._changed)

    @callback
    def _changed(self, _event: Event[EventStateChangedData]) -> None:
        if (available := self._current()) == self.available:
            return
        self.available = available
        if not available:
            self._lost = True
            _LOGGER.info("%s: satellite %s is unavailable", self._title, self._entity_id)
        elif self._lost:
            self._lost = False
            _LOGGER.info("%s: satellite %s is available again", self._title, self._entity_id)
        self._listeners.notify()


class OpenVoiceDisplayEntity(Entity):
    _attr_has_entity_name = True
    follows_satellite = False  # see the availability rule above

    def __init__(self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry, key: str) -> None:
        self._entry = entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.runtime_data.device_id)},
            name=device_name(hass, entry),
            via_device_id=entry.runtime_data.device_id,
            configuration_url=settings_url(entry.entry_id),
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.follows_satellite and (satellite := self._entry.runtime_data.satellite):
            self.async_on_remove(satellite.add_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        satellite = self._entry.runtime_data.satellite
        return not self.follows_satellite or satellite is None or satellite.available
