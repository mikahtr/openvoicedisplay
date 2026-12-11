"""Assistant brake state (assistant entry only)."""

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import quiet
from .assistant.brake import Brake
from .assistant.modules import started_modules
from .const import ASSISTANT_ID, DOMAIN
from .data import OpenVoiceDisplayConfigEntry
from .entity import MAIN_DEVICE, OpenVoiceDisplayEntity

PARALLEL_UPDATES = 0  # push entities, nothing polled


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    if entry.unique_id == ASSISTANT_ID:
        async_add_entities(
            [
                BrakeSensor(entry.runtime_data.brake),
                *(e for s in started_modules(hass) if s.binary_sensors for e in s.binary_sensors()),
            ]
        )
    else:
        async_add_entities([QuietSensor(hass, entry)])


class BrakeSensor(BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "brake"
    _attr_unique_id = f"{ASSISTANT_ID}_brake"
    _attr_icon = "mdi:car-brake-alert"
    _attr_device_info = MAIN_DEVICE

    def __init__(self, brake: Brake) -> None:
        self._brake = brake
        self.entity_id = f"binary_sensor.{DOMAIN}_brake"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._brake.add_listener(self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        return self._brake.active


class QuietSensor(OpenVoiceDisplayEntity, BinarySensorEntity):
    _attr_should_poll = False
    follows_satellite = True

    def __init__(self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
        super().__init__(hass, entry, "quiet")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(quiet.async_track(self.hass, self._entry, self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        return bool(quiet.reasons(self.hass, self._entry))

    @property
    def extra_state_attributes(self) -> dict[str, list[str]]:
        return {"reasons": quiet.reasons(self.hass, self._entry)}
