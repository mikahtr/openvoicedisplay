"""Tools from the rows of the option assistant_tools: validation, order, derived parameters."""

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm, service
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.assistant.modules import modules
from custom_components.openvoicedisplay.assistant.tools import (
    ToolConfig,
    derive_parameters,
    tool_from_data,
    tools_from_entry,
)
from custom_components.openvoicedisplay.const import DOMAIN

PARAMS = {"type": "object", "properties": {"action": {"type": "string"}}}


def tool(name: str, **data) -> dict:
    return {"name": name, "description": f"{name} tool", **data}


OWNER_TOOLS = [
    *(tool(n, script=f"script.{n}", parameters=PARAMS) for n in ("execute_services", "lookup")),
    *(tool(n, builtin=n, parameters=PARAMS) for n in ("memory", "music", "web_search", "calendar")),
]


def main_entry(hass: HomeAssistant, *rows: dict) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", options={"assistant_tools": list(rows)}
    )
    entry.add_to_hass(hass)
    return entry


def test_tools_in_row_order(hass: HomeAssistant) -> None:
    entry = main_entry(
        hass,
        tool("b", script="script.b", parameters=PARAMS),
        tool("a", builtin="memory", parameters=PARAMS),
    )
    assert tools_from_entry(hass, entry) == [
        ToolConfig("b", "b tool", PARAMS, "script.b"),
        ToolConfig("a", "a tool", PARAMS, builtin="memory"),
    ]


def test_script_tool_without_parameters_is_derived_later(hass: HomeAssistant) -> None:
    entry = main_entry(hass, tool("t", script="script.t"))
    assert tools_from_entry(hass, entry)[0].parameters == {}


@pytest.mark.parametrize(
    "data",
    [
        {"name": "bad name", "description": "d", "script": "script.x"},
        {"name": "x", "description": "d"},  # neither
        {"name": "x", "description": "d", "script": "script.x", "builtin": "memory"},  # both
        {"name": "x", "description": "d", "script": "light.x"},
        {"name": "x", "description": "d", "builtin": "mail", "parameters": PARAMS},
        {"name": "x", "description": "d", "builtin": "memory"},  # builtin needs parameters
        {"name": "x", "description": "d", "script": "script.x", "parameters": {"type": "string"}},
    ],
)
def test_invalid_tool_data_is_rejected(hass: HomeAssistant, data) -> None:
    with pytest.raises(vol.Invalid):
        tool_from_data(hass, data)


def test_duplicate_names_are_rejected(hass: HomeAssistant) -> None:
    entry = main_entry(hass, tool("a", script="script.a"), tool("a", script="script.b"))
    with pytest.raises(vol.Invalid):
        tools_from_entry(hass, entry)


def test_parameters_are_derived_like_the_llm_api_does(hass: HomeAssistant) -> None:
    hass.data[service.SERVICE_DESCRIPTION_CACHE] = {
        ("script", "timer"): {
            "description": "Timer",
            "fields": {
                "minutes": {
                    "required": True,
                    "description": "How long",
                    "selector": {"number": {"min": 1, "max": 60}},
                },
                "label": {"name": "Label", "selector": {"text": {}}},
                "plain": {},
            },
        }
    }
    assert derive_parameters(hass, "script.timer") == {
        "type": "object",
        "properties": {
            "minutes": {"type": "number", "minimum": 1, "maximum": 60, "description": "How long"},
            "label": {"type": "string", "description": "Label"},
            "plain": {"type": "string"},
        },
        "required": ["minutes"],
    }


def test_script_without_fields_gets_an_empty_object(hass: HomeAssistant) -> None:
    assert derive_parameters(hass, "script.unknown") == {"type": "object", "properties": {}}


def test_renamed_private_ha_helper_falls_back_to_an_empty_object(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(llm, "_get_cached_action_parameters")
    assert derive_parameters(hass, "script.timer") == {"type": "object", "properties": {}}


def test_failing_private_ha_helper_falls_back_to_an_empty_object(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args, **kwargs):
        raise TypeError("changed signature")

    monkeypatch.setattr(llm, "_get_cached_action_parameters", broken)
    assert derive_parameters(hass, "script.timer") == {"type": "object", "properties": {}}


def test_trivial_tools_are_the_flagged_rows(hass: HomeAssistant) -> None:
    from custom_components.openvoicedisplay.assistant.tools import trivial_tools

    entry = main_entry(
        hass, tool("a", script="script.a", trivial=True), tool("b", script="script.b")
    )
    assert trivial_tools(entry) == ["a"]
    assert tools_from_entry(hass, entry)[0] == ToolConfig("a", "a tool", {}, "script.a")


ALL_MODULES = {
    "memory": True,
    "music": True,
    "web_search": True,
    "calendar": True,
    "good_night": True,
}


def entry_with(hass: HomeAssistant, rows: list[dict], **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", options={"assistant_tools": rows, **options}
    )
    entry.add_to_hass(hass)
    return entry


BUILTIN_KEYS = ["memory", "music", "web_search", "calendar", "good_night"]


def test_every_builtin_has_valid_parameters(hass: HomeAssistant) -> None:
    for module in modules(hass):
        if module.tool:
            key = module.tool.key
            data = {
                "name": key,
                "builtin": key,
                "description": "d",
                "parameters": module.tool.parameters,
            }
            assert tool_from_data(hass, data).builtin == key


def test_enabled_modules_provide_their_builtin_tools(hass: HomeAssistant) -> None:
    tools = tools_from_entry(hass, entry_with(hass, [], **ALL_MODULES))
    assert [(t.name, t.builtin) for t in tools] == [(k, k) for k in BUILTIN_KEYS]
    assert all(t.description and t.parameters["type"] == "object" for t in tools)
    assert [t.name for t in tools_from_entry(hass, entry_with(hass, [], music=True))] == ["music"]
    assert tools_from_entry(hass, entry_with(hass, [])) == []


def test_a_row_of_the_builtin_replaces_it(hass: HomeAssistant) -> None:
    row = tool("search_google", builtin="web_search", parameters=PARAMS)
    tools = tools_from_entry(hass, entry_with(hass, [row], web_search=True, music=True))
    assert [(t.name, t.builtin) for t in tools] == [
        ("search_google", "web_search"),
        ("music", "music"),
    ]


def test_a_script_tool_with_the_name_wins(hass: HomeAssistant) -> None:
    row = tool("music", script="script.music", parameters=PARAMS)
    tools = tools_from_entry(hass, entry_with(hass, [row], music=True))
    assert tools == [ToolConfig("music", "music tool", PARAMS, "script.music")]


def test_owner_rows_give_the_same_tools_as_before(hass: HomeAssistant) -> None:
    """Rows with four builtins and four scripts and the modules on: the tools are the rows,
    nothing is added for the builtins that have a row."""
    entry = entry_with(hass, OWNER_TOOLS, memory=True, music=True, web_search=True, calendar=True)
    assert [t.name for t in tools_from_entry(hass, entry)] == [t["name"] for t in OWNER_TOOLS]
    assert tools_from_entry(hass, entry) == [tool_from_data(hass, t) for t in OWNER_TOOLS]
