"""Music in the assistant entry: speaker list (sensor.openvoicedisplay_speakers, kept current from
the
registries) and the builtin tool music."""

import contextlib
from collections.abc import Callable
from typing import Any

import probatio as vol
from homeassistant.components.homeassistant.exposed_entities import async_listen_entity_updates
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import llm

from ...const import DOMAIN
from ...data import device_entries
from ...listeners import Listeners
from ...timers.speech import text
from ...timers.stop import async_register_stop_fallback
from ..builtin_tools import TEXT, enum, object_schema
from ..llm_api import RawJsonSchema
from ..modules import BuiltinTool
from ..tools import ToolConfig
from .speakers import running, speakers
from .tool import MusicTool

TOOL = BuiltinTool(
    "music",
    object_schema(
        {
            "action": enum(
                "play",
                "radio",
                "pause",
                "resume",
                "stop",
                "next",
                "previous",
                "volume",
                "move",
                "add",
                "remove",
                "now_playing",
            ),
            "type": enum("track", "artist", "album", "playlist"),
            "query": TEXT,
            "speaker": TEXT,
            "value": TEXT,
        },
        ["action"],
    ),
)


class MusicModule:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.speaker_list: list[dict[str, Any]] = []
        self.tool = MusicTool(hass, lambda: self.speaker_list)
        self._listeners: Listeners[[]] = Listeners()

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        return self._listeners.add(listener)

    async def async_setup(self) -> None:
        self._refresh()
        for event in (
            er.EVENT_ENTITY_REGISTRY_UPDATED,
            dr.EVENT_DEVICE_REGISTRY_UPDATED,
            ar.EVENT_AREA_REGISTRY_UPDATED,
        ):
            self.entry.async_on_unload(self.hass.bus.async_listen(event, self._on_change))
        self.entry.async_on_unload(async_register_stop_fallback(self.hass, self._pause_running))
        with contextlib.suppress(KeyError):  # exposure settings exist once HA's core is up
            self.entry.async_on_unload(
                async_listen_entity_updates(self.hass, "conversation", self._refresh)
            )

    async def _pause_running(self, _device_id: str | None) -> str | None:
        """Stop with nothing ringing: pause the running player, any room."""
        if not (player := running(self.hass, self.speaker_list)):
            return None
        with contextlib.suppress(HomeAssistantError):
            await self.hass.services.async_call(
                "media_player", "media_pause", {"entity_id": player}, blocking=True
            )
        return text(self.hass.config.language, "paused")

    @callback
    def _on_change(self, _event: Event[Any]) -> None:
        self._refresh()

    @callback
    def _refresh(self) -> None:
        speaker_list = speakers(self.hass)
        if speaker_list != self.speaker_list:
            self.speaker_list = speaker_list
            self._listeners.notify()

    def asking_device(self, device_id: str | None) -> str | None:
        """The asking satellite; without one (typed in the app) the first openvoicedisplay device,
        as
        before."""
        if device_id:
            return device_id
        for entry in device_entries(self.hass, loaded=True):
            if entry.runtime_data.display:
                return entry.runtime_data.device_id
        return None


class MusicLLMTool(llm.Tool):
    integration = DOMAIN
    annotations = llm.ToolAnnotations(destructive=False)

    def __init__(self, module: MusicModule, config: ToolConfig) -> None:
        self.name = config.name
        self.description = config.description
        self.parameters = vol.Schema(RawJsonSchema(config.parameters))
        self._module = module

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        device = self._module.asking_device(llm_context.device_id)
        context = llm_context.context
        language = llm_context.language or hass.config.language
        answer = await self._module.tool.run(tool_input.tool_args, device, context, language)
        return llm.ToolResult({"r": answer})
