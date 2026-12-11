"""Tunable settings per device (restored after restart)."""

from dataclasses import dataclass

from homeassistant.components.number import (
    NumberEntityDescription,
    NumberMode,
    RestoreNumber,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import ASSISTANT_ID, CONF_BROWSER_ID
from .data import OpenVoiceDisplayConfigEntry, household
from .entity import MAIN_DEVICE, OpenVoiceDisplayEntity

PARALLEL_UPDATES = 0  # actions change openvoicedisplay's own state, no device call to throttle


@dataclass(frozen=True, kw_only=True)
class SettingDescription(NumberEntityDescription):
    setting: str  # attribute name in DeviceSettings or Household
    cast: type = int


HOUSEHOLD_DESCRIPTIONS = (
    SettingDescription(
        key="snooze_minutes",
        setting="snooze_minutes",
        native_min_value=1,
        native_max_value=60,
        native_step=1,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    SettingDescription(
        key="warning_seconds",
        setting="warning_seconds",
        native_min_value=0,
        native_max_value=60,
        native_step=1,
        native_unit_of_measurement=UnitOfTime.SECONDS,
    ),
    SettingDescription(
        key="ring_timeout_minutes",
        setting="ring_timeout_minutes",
        native_min_value=0,
        native_max_value=240,
        native_step=1,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    SettingDescription(
        key="extend_minutes",
        setting="extend_minutes",
        native_min_value=1,
        native_max_value=60,
        native_step=1,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    SettingDescription(
        key="return_seconds",
        setting="return_seconds",
        native_min_value=5,
        native_max_value=120,
        native_step=1,
        native_unit_of_measurement=UnitOfTime.SECONDS,
    ),
)

DESCRIPTIONS = (
    SettingDescription(
        key="alarm_volume",
        setting="alarm_volume",
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
    ),
    SettingDescription(
        key="alarm_wake_threshold",
        setting="alarm_wake_threshold",
        cast=float,
        native_min_value=0,
        native_max_value=10,
        native_step=0.1,
    ),
)

DISPLAY_DESCRIPTIONS = (
    SettingDescription(
        key="night_brightness",
        setting="night_brightness",
        native_min_value=1,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
    ),
    SettingDescription(
        key="display_size",
        setting="display_size",
        native_min_value=50,
        native_max_value=200,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OpenVoiceDisplayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    if entry.unique_id == ASSISTANT_ID:
        async_add_entities(HouseholdNumber(entry, d) for d in HOUSEHOLD_DESCRIPTIONS)
        return
    display = DISPLAY_DESCRIPTIONS if entry.options.get(CONF_BROWSER_ID) else ()
    async_add_entities(SettingNumber(hass, entry, d) for d in DESCRIPTIONS + display)


class SettingValue(RestoreNumber):
    """A number that is a field of a settings object (restored after restart)."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    entity_description: SettingDescription

    def _target(self) -> object:
        raise NotImplementedError

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_number_data()) and last.native_value is not None:
            self._store(last.native_value)

    @property
    def native_value(self) -> float:
        return getattr(self._target(), self.entity_description.setting)

    async def async_set_native_value(self, value: float) -> None:
        self._store(value)
        self.async_write_ha_state()

    def _store(self, value: float) -> None:
        setattr(
            self._target(), self.entity_description.setting, self.entity_description.cast(value)
        )


class SettingNumber(OpenVoiceDisplayEntity, SettingValue):
    def __init__(
        self,
        hass: HomeAssistant,
        entry: OpenVoiceDisplayConfigEntry,
        description: SettingDescription,
    ) -> None:
        super().__init__(hass, entry, description.key)
        self.entity_description = description

    def _target(self) -> object:
        return self._entry.runtime_data.settings


class HouseholdNumber(SettingValue):
    """A value of the whole household on the central OpenVoiceDisplay device."""

    _attr_has_entity_name = True
    _attr_device_info = MAIN_DEVICE

    def __init__(self, entry: OpenVoiceDisplayConfigEntry, description: SettingDescription) -> None:
        self.entity_description = description
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{ASSISTANT_ID}_{description.key}"

    def _target(self) -> object:
        return household(self.hass)
