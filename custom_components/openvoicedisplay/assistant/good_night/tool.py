"""LLM tool `good_night`: the model says good night itself, the evening routine follows."""

import probatio as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm

from ...const import DOMAIN
from ...timers.stop import resolve_device
from ..builtin_tools import object_schema
from ..llm_api import RawJsonSchema
from ..modules import BuiltinTool
from ..tools import ToolConfig
from .setup import GoodNightModule

TOOL = BuiltinTool("good_night", object_schema({}))


class GoodNightTool(llm.Tool):
    integration = DOMAIN
    annotations = llm.ToolAnnotations(destructive=False, idempotent=True, open_world=False)

    def __init__(self, module: GoodNightModule, config: ToolConfig) -> None:
        self.name = config.name
        self.description = config.description
        self.parameters = vol.Schema(RawJsonSchema(config.parameters))
        self._module = module

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        device = resolve_device(hass, llm_context.device_id)
        if device:
            self._module.schedule(device, None, False)  # speaks after the turn
        return llm.ToolResult({"ok": True})
