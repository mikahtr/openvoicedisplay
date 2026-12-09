"""sensor.openvoicedisplay_speakers: Music Assistant players exposed to Assist (for cards and
templates)."""

from homeassistant.components.sensor import SensorEntity

from ...const import ASSISTANT_ID, DOMAIN
from ...entity import MAIN_DEVICE
from .setup import MusicModule


class SpeakersSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_entity_registry_visible_default = False  # data for cards and templates
    _attr_translation_key = "speakers"
    _attr_icon = "mdi:speaker-multiple"
    _attr_unique_id = f"{ASSISTANT_ID}_speakers"
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"speakers"})

    def __init__(self, module: MusicModule) -> None:
        self.entity_id = f"sensor.{DOMAIN}_speakers"
        self._module = module
        self._attr_device_info = MAIN_DEVICE

    @property
    def native_value(self) -> int:
        return len(self._module.speaker_list)

    @property
    def extra_state_attributes(self) -> dict[str, list]:
        return {"speakers": self._module.speaker_list}

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._module.add_listener(self.async_write_ha_state))
