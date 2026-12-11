"""The local commands module of the assistant entry (off by default)."""

from ..modules import AssistantModule, ModuleContext, Started
from .const import CONF_LOCAL_COMMANDS
from .options import OPTIONS
from .setup import LocalCommands, async_register_services, async_remove_files


async def _start(ctx: ModuleContext) -> Started:
    local = LocalCommands(ctx.hass)
    await local.async_setup()
    local.register_undo(ctx.entry, ctx.entry.runtime_data.command_history)
    return Started(local)


MODULE = AssistantModule(
    "local_commands",
    CONF_LOCAL_COMMANDS,
    _start,
    on_disabled=async_remove_files,
    options=OPTIONS,
    services=async_register_services,
)
