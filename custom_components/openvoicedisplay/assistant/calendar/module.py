"""The calendar module of the assistant entry."""

from ..modules import AssistantModule, ModuleContext, Started
from .const import CONF_CALENDAR
from .llm_tool import TOOL, CalendarLLMTool
from .setup import CalendarModule, async_register_services


async def _start(ctx: ModuleContext) -> Started:
    calendar = CalendarModule(ctx.hass, ctx.entry)
    return Started(
        calendar, {"calendar": lambda t: CalendarLLMTool(ctx.hass, t, calendar.async_execute)}
    )


MODULE = AssistantModule("calendar", CONF_CALENDAR, _start, TOOL, services=async_register_services)
