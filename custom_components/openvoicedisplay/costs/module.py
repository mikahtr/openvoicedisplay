"""The costs module of the assistant entry."""

from homeassistant.core import HomeAssistant

from ..assistant.brake import async_restore as async_restore_brake
from ..assistant.modules import AssistantModule, ModuleContext, Started
from ..const import DOMAIN
from ..store import VersionedStore
from .const import CONF_COSTS
from .ledger import Ledger
from .options import OPTIONS
from .sensor import BudgetSensor, BudgetUsedSensor, CostsSensor
from .setup import Costs


async def _start(ctx: ModuleContext) -> Started:
    brake = ctx.entry.runtime_data.brake
    costs = Costs(ctx.hass, ctx.entry, brake)
    await costs.async_setup()
    brake.saving = lambda: costs.saving
    return Started(
        costs, sensors=lambda: [CostsSensor(costs), BudgetSensor(costs), BudgetUsedSensor(costs)]
    )


async def _off(hass: HomeAssistant) -> None:
    """Switched off or removed: a brake the cost level set goes off with it (one set by hand
    stays, except when the entry is removed)."""
    store = VersionedStore(hass, 1, f"{DOMAIN}.costs")
    ledger = Ledger(await store.async_load())
    if ledger.braked:
        await async_restore_brake(hass)
        ledger.braked = False
        await store.async_save(ledger.as_dict())


MODULE = AssistantModule("costs", CONF_COSTS, _start, on_disabled=_off, options=OPTIONS)
