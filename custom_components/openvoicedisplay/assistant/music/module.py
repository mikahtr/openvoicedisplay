"""The music module of the assistant entry."""

from ..modules import AssistantModule, ModuleContext, Started
from .const import CONF_MUSIC
from .options import OPTIONS
from .sensor import SpeakersSensor
from .setup import TOOL, MusicLLMTool, MusicModule


async def _start(ctx: ModuleContext) -> Started:
    music = MusicModule(ctx.hass, ctx.entry)
    await music.async_setup()
    return Started(
        music, {"music": lambda t: MusicLLMTool(music, t)}, lambda: [SpeakersSensor(music)]
    )


MODULE = AssistantModule("music", CONF_MUSIC, _start, TOOL, options=OPTIONS)
