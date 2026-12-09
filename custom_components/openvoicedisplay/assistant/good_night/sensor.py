"""binary_sensor.openvoicedisplay_evening_done: the evening routine ran for the current evening."""

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_change

from ...const import ASSISTANT_ID, DOMAIN
from ...entity import MAIN_DEVICE
from ...timeutil import EVENING_ROLLOVER_HOURS
from .setup import GoodNightModule


class EveningDoneSensor(BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "evening_done"
    _attr_entity_registry_enabled_default = False
    _attr_icon = "mdi:weather-night"
    _attr_unique_id = f"{ASSISTANT_ID}_evening_done"
    _attr_should_poll = False
    _attr_device_info = MAIN_DEVICE

    def __init__(self, routine: GoodNightModule) -> None:
        self.entity_id = f"binary_sensor.{DOMAIN}_evening_done"
        self._routine = routine

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._routine.add_listener(self.async_write_ha_state))
        # a new evening starts at the rollover: the flag falls without a write of the store
        self.async_on_remove(
            async_track_time_change(
                self.hass, self._rollover, hour=EVENING_ROLLOVER_HOURS, minute=0, second=0
            )
        )

    @callback
    def _rollover(self, _now: object) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return self._routine.done_today()
