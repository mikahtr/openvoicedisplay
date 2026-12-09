"""The good-night module of the assistant entry; it needs no calendar module."""

from ...data_sources.calendar import EVENING_PLAN, calendars_from_entry
from ...texts import user_name
from ..modules import AssistantModule, ModuleContext, Started
from .const import CONF_GOOD_NIGHT
from .options import OPTIONS
from .sensor import EveningDoneSensor
from .setup import GoodNightModule, async_register_services
from .tool import TOOL, GoodNightTool


async def _start(ctx: ModuleContext) -> Started:
    hass, entry = ctx.hass, ctx.entry
    plan = hass.data.get(EVENING_PLAN)  # from an extension that offers it
    routine = GoodNightModule(
        hass,
        entry,
        lambda: [c["entity"] for c in calendars_from_entry(hass, entry)],
        user_name(hass, entry, hass.config.language),
        plan.items if plan else None,
        assistant_calendar=plan.assistant_calendar or None if plan else None,
    )
    await routine.async_setup()
    return Started(
        routine,
        {"good_night": lambda t: GoodNightTool(routine, t)},
        binary_sensors=lambda: [EveningDoneSensor(routine)],
    )


MODULE = AssistantModule(
    "good_night", CONF_GOOD_NIGHT, _start, TOOL, options=OPTIONS, services=async_register_services
)
