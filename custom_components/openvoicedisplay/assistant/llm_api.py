"""openvoicedisplay LLM API: script-backed tools and a dynamic prompt tail.

Tool parameter schemas are passed through unchanged: the parameters are a RawParameters schema
that HA's schema conversion turns back into exactly the configured JSON (via
raw_schema_serializer), so the model sees the same schema as before.
"""

import logging
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import probatio as vol
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import TemplateError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import llm
from homeassistant.helpers.template import Template

from .. import settings
from ..const import CONF_OWN_TIMER_TOOLS, DOMAIN, NAME
from ..data import assistant_data
from ..known_entities import entity_exists
from .alarm_tool import AlarmTool
from .modules import builtin_tool_factory
from .reminder_prompt import ReminderDoneTool, pending_prompt
from .reminder_tool import ReminderTool
from .tools import ToolConfig, derive_parameters

_LOGGER = logging.getLogger(__name__)


class RawJsonSchema:
    """Validator that accepts any arguments (the script validates, like before) and carries
    the original JSON schema for the model."""

    def __init__(self, raw: dict[str, Any]) -> None:
        self.raw = raw

    def __call__(self, value: Any) -> Any:
        return value


def raw_schema_serializer(value: Any) -> Any:
    if isinstance(value, RawJsonSchema):
        return value.raw
    return llm.selector_serializer(value)


class ScriptTool(llm.Tool):
    """Calls a script with the tool arguments; the script's response is the result."""

    integration = DOMAIN

    def __init__(self, config: ToolConfig) -> None:
        self.name = config.name
        self.description = config.description
        self._script = (config.script or "").removeprefix("script.")
        self.parameters = vol.Schema(RawJsonSchema(config.parameters))

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        response = await hass.services.async_call(
            "script",
            self._script,
            tool_input.tool_args,
            blocking=True,
            return_response=True,
            context=llm_context.context,
        )
        return llm.ToolResult(
            response or {"success": True}
        )  # script tools answer "Success" by default too


def exposed_entities(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Entities exposed to the conversation assistant, as entity id, name, state and aliases."""
    registry = er.async_get(hass)
    result = []
    for state in hass.states.async_all():
        if not async_should_expose(hass, "conversation", state.entity_id):
            continue
        entry = registry.async_get(state.entity_id)
        result.append(
            {
                "entity_id": state.entity_id,
                "name": state.name,
                "state": state.state,
                "aliases": [a for a in entry.aliases if isinstance(a, str)] if entry else [],
            }
        )
    return result


def render_tail(hass: HomeAssistant, template: str | Template, device_id: str | None = None) -> str:
    """Render the prompt tail; a broken template must never break the conversation."""
    if not template:
        return ""
    if isinstance(template, str):
        template = Template(template, hass)
    data = assistant_data(hass)
    last_command = data.command_history.render(device_id) if data else ""
    try:
        return template.async_render(
            {
                "exposed_entities": exposed_entities(hass),
                "last_command": last_command,
            },
            parse_result=False,
        )
    except TemplateError as err:
        _LOGGER.error("%s prompt tail failed: %s", DOMAIN, err)
        return ""


class OpenVoiceDisplayAPI(llm.API):
    """Registered once per assistant entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        tools: list[ToolConfig],
        prompt_tail: str,
    ) -> None:
        super().__init__(hass=hass, id=DOMAIN, name=NAME)
        self._tools = tools
        self._prompt_tail = Template(prompt_tail, hass) if prompt_tail else ""  # compiled once
        self._missing: set[str] = set()

    def _with_parameters(self, tool: ToolConfig) -> ToolConfig:
        """A script tool without parameters takes the script's fields, read when asked for."""
        if tool.script and not tool.parameters:
            return replace(tool, parameters=derive_parameters(self.hass, tool.script))
        return tool

    def _factory(self, tool: ToolConfig) -> Callable[[ToolConfig], llm.Tool] | None:
        """The implementation of a tool: a script tool whose script is gone and a built-in whose
        module is not running are left out (logged once), the others stay."""
        if tool.builtin:
            make = builtin_tool_factory(self.hass, tool.builtin)
            gone = f"module {tool.builtin} is off"
        else:
            make = ScriptTool if not tool.script or entity_exists(self.hass, tool.script) else None
            gone = f"{tool.script} does not exist"
        if make:
            self._missing.discard(tool.name)
        elif tool.name not in self._missing:
            self._missing.add(tool.name)
            _LOGGER.warning("Tool %s skipped: %s", tool.name, gone)
        return make

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        prompt = render_tail(self.hass, self._prompt_tail, llm_context.device_id)
        tools = [make(self._with_parameters(t)) for t in self._tools if (make := self._factory(t))]
        # alarms and reminders are OpenVoiceDisplay's own (HA timers are not); a configured tool
        # wins
        main = settings.main_entry(self.hass)
        if settings.get(self.hass, main.options if main else {}, CONF_OWN_TIMER_TOOLS):
            for own in (AlarmTool, ReminderTool):
                if all(t.name != own.name for t in self._tools):
                    tools.append(own())
        language = llm_context.language or self.hass.config.language
        if reminders := pending_prompt(self.hass, llm_context.device_id, language):
            prompt = f"{prompt}\n{reminders}" if prompt else reminders
            tools.append(ReminderDoneTool())
        return llm.APIInstance(
            api=self,
            api_prompt=prompt,
            llm_context=llm_context,
            tools=tools,
            custom_serializer=raw_schema_serializer,
        )
