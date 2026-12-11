"""Display mode."""

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .data import OpenVoiceDisplayConfigEntry
from .display.controller import Mode
from .entity import OpenVoiceDisplayEntity

PARALLEL_UPDATES = 0  # actions change openvoicedisplay's own state, no device call to throttle


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OpenVoiceDisplayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    if entry.runtime_data.display:
        async_add_entities([ModeSelect(hass, entry)])


class ModeSelect(OpenVoiceDisplayEntity, SelectEntity, RestoreEntity):
    def __init__(self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
        super().__init__(hass, entry, "mode")
        self._attr_options = [m.value for m in Mode]
        assert entry.runtime_data.display is not None
        self._display = entry.runtime_data.display

    async def async_added_to_hass(self) -> None:
        if (last := await self.async_get_last_state()) and last.state in self._attr_options:
            self._display.restore_mode(Mode(last.state))
        self.async_on_remove(self._display.add_listener(self.async_write_ha_state))

    @property
    def current_option(self) -> str:
        return self._display.mode.value

    async def async_select_option(self, option: str) -> None:
        self._display.set_mode(Mode(option))
