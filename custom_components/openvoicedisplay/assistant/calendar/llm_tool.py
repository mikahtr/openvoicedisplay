"""Builtin tool "calendar" of the main agent (name, description and schema from the
options, arguments normalised): the actions other modules registered (CALENDAR_ACTIONS) →
their handlers, everything else → the calendar module's logic (CalendarModule.async_execute,
which fires the change event and refreshes the calendar itself)."""

import logging
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

import probatio as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm

from ...const import DOMAIN
from ...data_sources.calendar_port import announce_change, calendar_actions
from ...texts import text
from ..builtin_tools import TEXT, enum, object_schema
from ..llm_api import RawJsonSchema
from ..modules import BuiltinTool
from ..tools import ToolConfig
from .tool import is_error

_LOGGER = logging.getLogger(__name__)

TOOL_KEYS = frozenset(
    {"action", "day", "until", "new_day", "query", "title", "time", "end", "location"}
    | {"notes", "calendar", "id"}
)  # the tool args the calendar logic reads

Execute = Callable[[dict[str, str], str | None], Awaitable[str]]


def normalized(a: dict[str, Any]) -> dict[str, str]:
    """Input normalisation: strings, stripped, empty/None dropped."""
    return {k: str(v).strip() for k, v in a.items() if v not in (None, "", "None")}


TOOL = BuiltinTool(
    "calendar",
    object_schema(
        {
            "action": enum("read", "search", "add", "change", "delete", "undo"),
            **dict.fromkeys(
                (
                    "day",
                    "until",
                    "new_day",
                    "query",
                    "title",
                    "time",
                    "end",
                    "location",
                    "notes",
                    "calendar",
                    "id",
                ),
                TEXT,
            ),
        },
        ["action"],
    ),
)


def with_actions(parameters: dict[str, Any], names: Iterable[str]) -> dict[str, Any]:
    """The tool schema with the registered actions added to the `action` enum."""
    action = parameters.get("properties", {}).get("action")
    if not action or "enum" not in action:
        return parameters
    enum = [*action["enum"], *(n for n in names if n not in action["enum"])]
    properties = {**parameters["properties"], "action": {**action, "enum": enum}}
    return {**parameters, "properties": properties}


class CalendarLLMTool(llm.Tool):
    integration = DOMAIN

    def __init__(
        self,
        hass: HomeAssistant,
        config: ToolConfig,
        execute: Execute,  # CalendarModule.async_execute
    ) -> None:
        self.name = config.name
        self.description = config.description
        parameters = with_actions(config.parameters, calendar_actions(hass))
        self.parameters = vol.Schema(RawJsonSchema(parameters))
        self._hass = hass
        self._execute = execute

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        a = normalized(tool_input.tool_args)
        language = llm_context.language or hass.config.language
        try:
            return llm.ToolResult({"r": await self._call(a, language)})
        except Exception:  # the script's fallback (crash/timeout)
            _LOGGER.warning("Calendar tool failed", exc_info=True)
            return llm.ToolResult({"r": text(language, "calendar.unreachable")}, error=True)

    async def _call(self, a: dict[str, str], language: str | None) -> str:
        if action := calendar_actions(self._hass).get(a.get("action", "")):
            answer = await action.handler(a)
            if action.changes_calendar and not is_error(answer):
                await announce_change(self._hass)
            return answer
        return await self._execute({k: v for k, v in a.items() if k in TOOL_KEYS}, language)
