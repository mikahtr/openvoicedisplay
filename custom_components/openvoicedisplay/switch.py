"""On/off settings of a device (restored after restart)."""

import logging
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .data import OpenVoiceDisplayConfigEntry
from .entity import OpenVoiceDisplayEntity

PARALLEL_UPDATES = 0  # actions change openvoicedisplay's own state, no device call to throttle

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class SettingSwitchDescription(SwitchEntityDescription):
    display_only: bool = False


DESCRIPTIONS = (
    SettingSwitchDescription(key="announce_reminders"),
    SettingSwitchDescription(key="night_auto", display_only=True),
    SettingSwitchDescription(key="local_answers", display_only=True),
    SettingSwitchDescription(key="auto_brightness", display_only=True),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OpenVoiceDisplayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    has_display = entry.runtime_data.display is not None
    async_add_entities(
        SettingSwitch(hass, entry, d) for d in DESCRIPTIONS if has_display or not d.display_only
    )


class SettingSwitch(OpenVoiceDisplayEntity, SwitchEntity, RestoreEntity):
    """The switch is the setting: the features read `settings.<key>` when they act."""

    _attr_entity_category = EntityCategory.CONFIG
    entity_description: SettingSwitchDescription

    def __init__(
        self,
        hass: HomeAssistant,
        entry: OpenVoiceDisplayConfigEntry,
        description: SettingSwitchDescription,
    ) -> None:
        super().__init__(hass, entry, description.key)
        self.entity_description = description

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) and last.state in (STATE_ON, "off"):
            self._store(last.state == STATE_ON)

    @property
    def is_on(self) -> bool:
        return bool(getattr(self._entry.runtime_data.settings, self.entity_description.key))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._store(True)
        self.async_write_ha_state()
        if self.entity_description.key == "auto_brightness":
            await self._app_switch_off()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._store(False)
        self.async_write_ha_state()

    def _store(self, value: bool) -> None:
        setattr(self._entry.runtime_data.settings, self.entity_description.key, value)

    async def _app_switch_off(self) -> None:
        """The app's own automatic brightness would fight OpenVoiceDisplay's curve."""
        if not (app_switch := self._entry.runtime_data.links.auto_brightness):
            return
        try:
            await self.hass.services.async_call(
                "switch", "turn_off", {"entity_id": app_switch}, blocking=True
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Switching off %s failed: %s", app_switch, err)
