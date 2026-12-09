"""sensor.openvoicedisplay_memory: prompt state of the memory (facts, new_facts, history)."""

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.util import dt as dt_util

from ...const import ASSISTANT_ID, DOMAIN
from ...entity import MAIN_DEVICE
from .setup import MemoryModule


class MemorySensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_entity_registry_visible_default = False  # data for cards and templates
    _attr_translation_key = "memory"
    _attr_icon = "mdi:account-details"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_unique_id = f"{ASSISTANT_ID}_memory"
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"facts", "new_facts", "history"})

    def __init__(self, module: MemoryModule) -> None:
        self.entity_id = f"sensor.{DOMAIN}_memory"
        self._module = module
        self._attr_device_info = MAIN_DEVICE
        self._update()

    def _update(self) -> None:
        self._attr_native_value = dt_util.now()
        s = self._module.memory.state(self._module.hass.config.language)
        self._attr_extra_state_attributes: dict[str, Any] = {
            "facts": s["facts"],
            "new_facts": s["new"],
            "history": s["history"],
        }

    async def async_added_to_hass(self) -> None:
        def changed() -> None:
            self._update()
            self.async_write_ha_state()

        self.async_on_remove(self._module.add_listener(changed))
