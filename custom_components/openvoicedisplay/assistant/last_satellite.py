"""sensor.openvoicedisplay_last_satellite: the satellite that listened last."""

from typing import Any

from homeassistant.components.sensor import RestoreSensor
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.start import async_at_started

from ..areas import entity_area
from ..const import ASSISTANT_ID, DOMAIN, EVENT_SATELLITE
from ..data import device_entries
from ..entity import MAIN_DEVICE
from ..satellite import LAST_DEVICE_KEY


class LastSatelliteSensor(RestoreSensor):
    _attr_has_entity_name = True
    _attr_entity_registry_visible_default = False  # data for cards and templates
    _attr_translation_key = "last_satellite"
    _attr_icon = "mdi:account-voice"
    _attr_unique_id = f"{ASSISTANT_ID}_last_satellite"
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant) -> None:
        self.entity_id = f"sensor.{DOMAIN}_last_satellite"
        self._attr_device_info = MAIN_DEVICE
        self._device_id = ""
        self._since = ""
        self._area_id = ""  # restored value only; live values are looked up

    async def async_added_to_hass(self) -> None:
        if (last := await self.async_get_last_state()) is not None and self._exists(last.state):
            self._device_id = last.state
            self._since = str(last.attributes.get("since") or "")
            self._area_id = str(last.attributes.get("area_id") or "")
            self.hass.data.setdefault(LAST_DEVICE_KEY, self._device_id)
        self.async_on_remove(self.hass.bus.async_listen(EVENT_SATELLITE, self._on_event))
        # openvoicedisplay devices may still be loading: look for the fallback again once HA runs
        self.async_on_remove(async_at_started(self.hass, self._on_started))

    @callback
    def _on_started(self, _hass: HomeAssistant) -> None:
        self.async_write_ha_state()

    def _exists(self, device_id: str) -> bool:
        return bool(device_id) and dr.async_get(self.hass).async_get(device_id) is not None

    @callback
    def _on_event(self, event: Event) -> None:
        if event.data["kind"] != "listening":
            return
        self._device_id = event.data["device_id"]
        self._since = event.time_fired.isoformat()
        self._area_id = ""
        self.async_write_ha_state()

    def _satellite(self) -> str:
        """Satellite entity of the device: the one a openvoicedisplay entry of it is linked to."""
        device_id = self.native_value
        for entry in device_entries(self.hass, loaded=True):
            if entry.unique_id == device_id:
                return str(entry.runtime_data.links.satellite)
        return ""

    def _fallback(self) -> str:
        """Satellite device of the first openvoicedisplay device with a display."""
        for entry in device_entries(self.hass, loaded=True):
            if entry.runtime_data.display is not None:
                return str(entry.runtime_data.device_id)
        return ""

    @property
    def native_value(self) -> str:
        return self._device_id or self._fallback()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        satellite = self._satellite()
        area_id = self._area_id
        if satellite:
            area_id = entity_area(self.hass, satellite)
        return {"satellite": satellite, "area_id": area_id, "since": self._since}
