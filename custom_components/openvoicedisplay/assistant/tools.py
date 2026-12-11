"""Tool configuration: name, description, JSON-schema parameters, implementing script or
openvoicedisplay builtin (e.g. memory). The tools are the rows of the option `assistant_tools`."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm, selector

from ..const import CONF_ASSISTANT_TOOLS
from ..prompts import prompt
from .modules import is_enabled, modules

_LOGGER = logging.getLogger(__name__)


def builtin_keys(hass: HomeAssistant) -> list[str]:
    return [m.tool.key for m in modules(hass) if m.tool]


def _tool_schema(hass: HomeAssistant) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required("name"): vol.All(str, vol.Match(r"^[a-zA-Z0-9_-]{1,64}$")),
            vol.Required("description"): str,
            vol.Required("parameters"): vol.Schema(
                {vol.Required("type"): "object"}, extra=vol.ALLOW_EXTRA
            ),
            vol.Exclusive("script", "impl"): vol.All(str, vol.Match(r"^script\.[a-z0-9_]+$")),
            vol.Exclusive("builtin", "impl"): vol.In(builtin_keys(hass)),
        }
    )


@dataclass(frozen=True)
class ToolConfig:
    name: str
    description: str
    parameters: dict[str, Any]
    script: str | None = None
    builtin: str | None = None


EMPTY_PARAMETERS: dict[str, Any] = {"type": "object", "properties": {}}


def tool_from_data(hass: HomeAssistant, data: Mapping[str, Any]) -> ToolConfig:
    """Validate one tool row. A script tool without parameters gets `{}`: its
    schema is derived from the script's fields when the model asks for the tools."""
    params = data.get("parameters") or {}
    item = {k: data[k] for k in ("name", "description", "script", "builtin") if data.get(k)}
    tool = _tool_schema(hass)({**item, "parameters": params or EMPTY_PARAMETERS})
    if "script" not in tool and "builtin" not in tool:
        raise vol.Invalid("each tool needs a script or a builtin")
    if "builtin" in tool and not params:  # the builtins work from the arguments the model sends
        raise vol.Invalid("a builtin tool needs parameters")
    return ToolConfig(
        tool["name"], tool["description"], params, tool.get("script"), tool.get("builtin")
    )


def tool_rows(entry: ConfigEntry) -> list[Mapping[str, Any]]:
    return [row for row in entry.options.get(CONF_ASSISTANT_TOOLS) or [] if isinstance(row, dict)]


def tools_from_entry(hass: HomeAssistant, entry: ConfigEntry) -> list[ToolConfig]:
    """The tools of the main entry: one per row, in row order, then the built-in function of
    every enabled module that has no row (a row of the same built-in or the same name wins)."""
    tools = [tool_from_data(hass, row) for row in tool_rows(entry)]
    if len({t.name for t in tools}) != len(tools):
        raise vol.Invalid("tool names must be unique")
    taken = {t.builtin for t in tools} | {t.name for t in tools}
    for module in modules(hass):
        builtin = module.tool
        if builtin and builtin.key not in taken and is_enabled(hass, entry, module):
            description = prompt(hass.config.language, f"tool_{builtin.key}")
            tools.append(
                ToolConfig(builtin.key, description, builtin.parameters, builtin=builtin.key)
            )
    return tools


def trivial_tools(entry: ConfigEntry) -> list[str]:
    """Tools that only act: the short confirmation of such a tool is not remembered or shown."""
    return [str(row["name"]) for row in tool_rows(entry) if row.get("trivial")]


def derive_parameters(hass: HomeAssistant, script: str) -> dict[str, Any]:
    """JSON schema of a script's fields: HA's own field → selector schema for exposed scripts
    (the selectors become JSON with HA's serializer, the object around them is built here)."""
    try:  # private HA helper: if HA renames or changes it, only this script loses its fields
        _, schema = llm._get_cached_action_parameters(
            hass, "script", script.removeprefix("script.")
        )
    except Exception:
        _LOGGER.warning("Cannot read the fields of %s from Home Assistant", script, exc_info=True)
        return {"type": "object", "properties": {}}
    properties: dict[str, Any] = {}
    required: list[str] = []
    for key, validator in schema.schema.items():
        prop = (
            llm.selector_serializer(validator)
            if isinstance(validator, selector.Selector)
            else {"type": "string"}
        )
        if key.description:
            prop = {**prop, "description": key.description}
        properties[str(key)] = prop
        if isinstance(key, vol.Required):
            required.append(str(key))
    return {
        "type": "object",
        "properties": properties,
        **({"required": required} if required else {}),
    }
