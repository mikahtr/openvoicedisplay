"""The display agent module of the assistant entry."""

from ..modules import AssistantModule, ModuleContext, Started
from .const import CONF_DISPLAY_AGENT
from .options import OPTIONS
from .setup import DisplayAgent, async_register_services


async def _start(ctx: ModuleContext) -> Started:
    agent = DisplayAgent(ctx.hass, ctx.entry)
    await agent.async_setup()
    return Started(agent)


MODULE = AssistantModule(
    "display_agent",
    CONF_DISPLAY_AGENT,
    _start,
    options=OPTIONS,
    services=async_register_services,
)
