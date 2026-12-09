"""The memory module of the assistant entry."""

from ..modules import AssistantModule, ModuleContext, Started
from .const import CONF_MEMORY
from .options import OPTIONS
from .sensor import MemorySensor
from .setup import TOOL, MemoryModule, MemoryTool, async_register_services


async def _start(ctx: ModuleContext) -> Started:
    memory = MemoryModule(ctx.hass, ctx.entry, ctx.tool_names("memory"))
    await memory.async_setup()
    return Started(
        memory, {"memory": lambda t: MemoryTool(memory, t)}, lambda: [MemorySensor(memory)]
    )


MODULE = AssistantModule(
    "memory", CONF_MEMORY, _start, TOOL, options=OPTIONS, services=async_register_services
)
