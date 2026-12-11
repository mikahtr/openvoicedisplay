"""The AI costs of today: the amount (sensor.openvoicedisplay_costs_today), the level and the share
of the
daily limit."""

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE

from ..const import ASSISTANT_ID, DOMAIN
from ..entity import MAIN_DEVICE
from .const import COST_CURRENCY
from .setup import Costs

# ledger level → state of the budget sensor
BUDGET_STATES = {"ok": "normal", "notice": "notice", "save": "saving", "stop": "stopped"}


class _CostsEntity(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, costs: Costs, key: str) -> None:
        self.entity_id = f"sensor.{DOMAIN}_{key}"
        self._attr_translation_key = key
        self._attr_unique_id = f"{ASSISTANT_ID}_{key}"
        self._costs = costs
        self._attr_device_info = MAIN_DEVICE

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._costs.add_listener(self.async_write_ha_state))


class CostsSensor(_CostsEntity):
    _attr_icon = "mdi:currency-usd"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = COST_CURRENCY
    _attr_state_class = SensorStateClass.TOTAL  # starts at 0 every day
    _attr_suggested_display_precision = 2
    _unrecorded_attributes = frozenset({"sources", "unpriced_models", "history", "limit"})

    def __init__(self, costs: Costs) -> None:
        super().__init__(costs, "costs_today")

    @property
    def native_value(self) -> float:
        return round(self._costs.usd, 4)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._costs.state()


class BudgetSensor(_CostsEntity):
    """normal, notice, saving or stopped, from the share of the daily limit."""

    _attr_icon = "mdi:piggy-bank-outline"
    _attr_device_class = SensorDeviceClass.ENUM

    def __init__(self, costs: Costs) -> None:
        super().__init__(costs, "budget")
        self._attr_options = list(BUDGET_STATES.values())

    @property
    def native_value(self) -> str:
        return BUDGET_STATES[self._costs.level]


class BudgetUsedSensor(_CostsEntity):
    _attr_icon = "mdi:gauge"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_suggested_display_precision = 0

    def __init__(self, costs: Costs) -> None:
        super().__init__(costs, "budget_used")

    @property
    def native_value(self) -> float | None:
        limit = self._costs.state()["limit"]
        return round(self._costs.usd / limit * 100, 1) if limit else None
