"""Memory in the assistant entry: remember after answers of the main agent, consolidate at night,
builtin tool "forget", sensor with the prompt state."""

import logging
from collections.abc import Callable
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import llm
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from ... import settings
from ...ai.provider import chosen_task, entity_config, task_for
from ...const import CONF_DEBUG, CONF_MAIN_AGENT, CONF_PROMPTS, DOMAIN, SIGNAL_ANSWER
from ...listeners import Listeners
from ...services_helpers import not_available, register_service
from ...texts import text, user_name
from ..builtin_tools import TEXT, enum, object_schema
from ..llm_api import RawJsonSchema
from ..modules import BuiltinTool, running_instance
from ..tools import ToolConfig, trivial_tools
from ..util import is_trivial, paused
from .client import MemoryClient
from .const import (
    CONF_CONSOLIDATE_AT,
    CONF_EMBEDDINGS,
    CONF_MEMORY_NOTES,
    CONF_MEMORY_TASK,
    CONF_OLLAMA_MODEL,
)
from .embeddings import embedder
from .logic import Client, Memory
from .prompts import prompts

_LOGGER = logging.getLogger(__name__)
# timeout (s) per command
LIMITS = {"remember": 20.0, "forget": 8.0, "consolidate": 50.0}


async def make_client(hass: HomeAssistant, entry: ConfigEntry, timeout: float) -> Client:
    """Structured calls through the provider layer; embeddings from embeddings.py."""
    task_entity = task_for(hass, entry.options, CONF_MEMORY_TASK)
    task_entry = entity_config(hass, task_entity)[0] if task_entity else None
    return MemoryClient(
        hass,
        await embedder(
            hass,
            timeout,
            settings.get(hass, entry.options, CONF_EMBEDDINGS),
            settings.get(hass, entry.options, CONF_OLLAMA_MODEL),
            task_entry.domain if task_entry else None,
        ),
        prompts(
            user_name(hass, entry, hass.config.language),
            hass.config.language,
            entry.options.get(CONF_PROMPTS),
            str(entry.options.get(CONF_MEMORY_NOTES) or ""),
        ),
        timeout,
        chosen_task(entry.options, CONF_MEMORY_TASK),
        hass.config.language,
    )


def today() -> str:
    return dt_util.now().date().isoformat()


TOOL = BuiltinTool(
    "memory", object_schema({"action": enum("forget"), "topic": TEXT}, ["action", "topic"])
)


class MemoryModule:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, tool_names: set[str]) -> None:
        self.hass = hass
        self.entry = entry
        self.tool_names = tool_names  # names under which the forget tool is offered
        self.memory = Memory(hass, "assistant")
        self._listeners: Listeners[[]] = Listeners()

    async def client(self, command: str) -> Client:
        return await make_client(self.hass, self.entry, LIMITS[command])

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        return self._listeners.add(listener)

    def _changed(self) -> None:
        self._listeners.notify()

    async def async_setup(self) -> None:
        await self.memory.async_load()
        entry, hass = self.entry, self.hass
        if agent := entry.options.get(CONF_MAIN_AGENT):

            @callback
            def main_agent(data: dict[str, Any]) -> None:
                if data.get("agent_id") == agent:
                    self._on_answer(data)

            entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_ANSWER, main_agent))
        at = dt_util.parse_time(settings.get(hass, entry.options, CONF_CONSOLIDATE_AT))
        if at is not None:
            entry.async_on_unload(
                async_track_time_change(
                    hass, self._nightly, hour=at.hour, minute=at.minute, second=at.second
                )
            )
        entry.async_on_unload(self._on_unload)

    async def async_consolidate(self, call: ServiceCall) -> None:
        if not settings.get(self.hass, self.entry.options, CONF_DEBUG):  # costs money: by hand only
            raise not_available("debug_off", service="memory_consolidate")
        try:
            await self.memory.consolidate(
                await self.client("consolidate"), today(), cleanup=call.data["cleanup"]
            )
        except RuntimeError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="consolidation_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self._changed()

    async def async_clear(self, call: ServiceCall) -> None:
        await self.memory.clear()
        self._changed()

    async def _on_unload(self) -> None:
        await self.memory.async_save_now()

    @callback
    def _on_answer(self, d: dict[str, Any]) -> None:
        question = str(d.get("question") or "")
        answer = str(d.get("answer") or "").strip()
        calls = d.get("tool_calls") or []
        tools = trivial_tools(self.entry)
        forgot = any(
            c.get("name") in self.tool_names and (c.get("args") or {}).get("action") == "forget"
            for c in calls
        )
        if not question.strip() or answer in ("", "*") or forgot:
            return
        if is_trivial(calls, answer, tools) or paused(self.hass, self.entry):
            return
        self.entry.async_create_background_task(
            self.hass, self._remember(question, answer), f"{DOMAIN} memory remember"
        )

    async def _remember(self, question: str, answer: str) -> None:
        try:
            await self.memory.remember(await self.client("remember"), question, answer, today())
        except Exception as err:
            _LOGGER.warning("Remembering failed: %s", err)
            return
        self._changed()

    async def _nightly(self, _now: Any) -> None:
        if paused(self.hass, self.entry):
            return
        try:
            await self.memory.consolidate(await self.client("consolidate"), today())
        except Exception as err:
            _LOGGER.warning("Consolidating failed: %s", err)
            return
        self._changed()

    async def forget(self, args: dict[str, Any], language: str | None = None) -> str:
        language = language or self.hass.config.language
        topic = str(args.get("topic") or "").strip()
        if args.get("action") != "forget" or not topic:
            return text(language, "memory.invalid_request")
        try:
            result = await self.memory.forget(await self.client("forget"), topic, today(), language)
        except Exception as err:
            _LOGGER.warning("Forgetting failed: %s", err)
            return text(language, "memory.unavailable")
        self._changed()
        return result


class MemoryTool(llm.Tool):
    integration = DOMAIN
    annotations = llm.ToolAnnotations(open_world=False)

    def __init__(self, module: MemoryModule, config: ToolConfig) -> None:
        self.name = config.name
        self.description = config.description
        self.parameters = vol.Schema(RawJsonSchema(config.parameters))
        self._module = module

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        answer = await self._module.forget(tool_input.tool_args, llm_context.language)
        return llm.ToolResult({"r": answer})


def async_register_services(hass: HomeAssistant) -> None:
    async def consolidate(call: ServiceCall) -> None:
        module: MemoryModule = running_instance(hass, "memory")
        await module.async_consolidate(call)

    register_service(
        hass,
        "memory_consolidate",
        consolidate,
        vol.Schema({vol.Optional("cleanup", default=False): cv.boolean}),
        admin=True,
    )

    async def clear(call: ServiceCall) -> None:
        module: MemoryModule = running_instance(hass, "memory")
        await module.async_clear(call)

    register_service(hass, "memory_clear", clear, vol.Schema({}), admin=True)
