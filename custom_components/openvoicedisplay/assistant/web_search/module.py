"""The web search module of the assistant entry."""

from ..modules import AssistantModule, ModuleContext, Started
from .const import CONF_WEB_SEARCH
from .options import OPTIONS
from .setup import TOOL, WebSearch, WebSearchTool


async def _start(ctx: ModuleContext) -> Started:
    search = WebSearch(ctx.hass, ctx.entry)
    await search.async_setup()
    return Started(search, {"web_search": lambda t: WebSearchTool(search, t)})


MODULE = AssistantModule("web_search", CONF_WEB_SEARCH, _start, TOOL, options=OPTIONS)
