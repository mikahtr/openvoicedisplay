"""sensor.openvoicedisplay_last_answer (off by default: it holds private texts)."""

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from ..const import ASSISTANT_ID, DOMAIN, SIGNAL_ANSWER
from ..data import entry_for_device
from ..entity import MAIN_DEVICE

MAX_LENGTH = 255  # the longest state Home Assistant stores


class LastAnswerSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "last_answer"
    _attr_entity_registry_enabled_default = False
    _attr_icon = "mdi:comment-text-outline"
    _attr_unique_id = f"{ASSISTANT_ID}_last_answer"
    _attr_should_poll = False
    _attr_device_info = MAIN_DEVICE

    def __init__(self, hass: HomeAssistant) -> None:
        self.entity_id = f"sensor.{DOMAIN}_last_answer"
        self._answer: str | None = None
        self._satellite = ""

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_ANSWER, self._on_answer))

    @callback
    def _on_answer(self, data: dict[str, Any]) -> None:
        self._answer = str(data["answer"])[:MAX_LENGTH]
        entry = entry_for_device(self.hass, str(data.get("device_id") or ""))
        self._satellite = str(entry.runtime_data.links.satellite) if entry else ""
        self.async_write_ha_state()

    @property
    def native_value(self) -> str | None:
        return self._answer

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"satellite": self._satellite}
