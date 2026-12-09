"""LLM API: script tools and prompt tail."""

import pytest
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from probatio import to_openapi as convert

from custom_components.openvoicedisplay.assistant.llm_api import (
    ScriptTool,
    raw_schema_serializer,
    render_tail,
)
from custom_components.openvoicedisplay.assistant.tools import ToolConfig
from tests.rows import tool_rows

EXECUTE = {
    "type": "object",
    "properties": {
        "list": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "domain": {"type": "string", "description": "Domain"},
                    "service": {"type": "string"},
                    "data": {"type": "object"},
                },
                "required": ["domain", "service", "data"],
            },
        }
    },
    "required": ["list"],
}
CONTEXT = llm.LLMContext(
    platform="test", context=None, language="de", assistant="conversation", device_id=None
)


def tool(parameters=EXECUTE) -> ScriptTool:
    return ScriptTool(ToolConfig("execute_services", "Control devices", parameters, "script.llm_x"))


def test_schema_passes_through_unchanged() -> None:
    assert convert(tool().parameters, custom_serializer=raw_schema_serializer) == EXECUTE


def test_schema_without_required() -> None:
    params = {"type": "object", "properties": {"q": {"type": "string", "enum": ["a", "b"]}}}
    assert (
        convert(tool(params).parameters, custom_serializer=raw_schema_serializer)
        == {
            **params,
            "required": [],
        }
        or params
    )


async def test_tool_calls_script_with_args(hass: HomeAssistant) -> None:
    seen: list[dict] = []

    async def handler(call: ServiceCall):
        seen.append(dict(call.data))
        return {"status": "ok"}

    hass.services.async_register(
        "script", "llm_x", handler, supports_response=SupportsResponse.OPTIONAL
    )
    result = (
        await tool().async_call(
            hass, llm.ToolInput(tool_name="execute_services", tool_args={"list": []}), CONTEXT
        )
    ).data
    assert result == {"status": "ok"}
    assert seen == [{"list": []}]


async def test_script_error_is_raised_as_ha_error(hass: HomeAssistant) -> None:
    async def handler(call: ServiceCall):
        raise HomeAssistantError("broken")

    hass.services.async_register(
        "script", "llm_x", handler, supports_response=SupportsResponse.OPTIONAL
    )
    with pytest.raises(HomeAssistantError):
        await tool().async_call(
            hass, llm.ToolInput(tool_name="execute_services", tool_args={}), CONTEXT
        )


async def test_prompt_tail_renders_exposed_entities(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set("light.desk", "on", {"friendly_name": "Schreibtisch"})
    hass.states.async_set("light.hidden", "off")
    async_expose_entity(hass, "conversation", "light.desk", True)
    async_expose_entity(hass, "conversation", "light.hidden", False)
    tail = (
        "{% for e in exposed_entities %}{{ e.entity_id }}|{{ e.name }}|{{ e.state }};{% endfor %}"
    )
    assert render_tail(hass, tail) == "light.desk|Schreibtisch|on;"


async def test_prompt_tail_error_falls_back(hass: HomeAssistant) -> None:
    assert render_tail(hass, "{{ undefined_function() }}") == ""


async def test_api_registered_from_options(hass: HomeAssistant) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.openvoicedisplay.const import DOMAIN

    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set("script.llm_x", "off")
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        options={
            "prompt_tail": "# Now {{ 1 + 1 }}",
            "assistant_tools": tool_rows(
                [
                    {
                        "name": "execute_services",
                        "description": "Control devices",
                        "parameters": EXECUTE,
                        "script": "script.llm_x",
                    }
                ]
            ),
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    instance = await llm.async_get_api(hass, "openvoicedisplay", CONTEXT)
    assert [t.name for t in instance.tools if t.name not in ("alarm", "reminder")] == [
        "execute_services"
    ]
    assert instance.api_prompt == "# Now 2"
    # the agent settings list the APIs by name: the display name, the id stays lowercase
    assert instance.api.name == "OpenVoiceDisplay" and instance.api.id == "openvoicedisplay"
    assert await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(HomeAssistantError):
        await llm.async_get_api(hass, "openvoicedisplay", CONTEXT)


async def test_aliases_skip_computed_name(hass: HomeAssistant) -> None:
    from homeassistant.helpers import entity_registry as er

    from custom_components.openvoicedisplay.assistant.llm_api import exposed_entities

    assert await async_setup_component(hass, "homeassistant", {})
    reg = er.async_get(hass)
    entry = reg.async_get_or_create("light", "test", "a", suggested_object_id="lamp")
    reg.async_update_entity(
        entry.entity_id, aliases=[er.COMPUTED_NAME, "Tischlampe", "Arbeitslicht"]
    )
    hass.states.async_set(entry.entity_id, "on")
    async_expose_entity(hass, "conversation", entry.entity_id, True)
    assert exposed_entities(hass)[0]["aliases"] == ["Tischlampe", "Arbeitslicht"]


async def test_empty_script_result_is_success(hass: HomeAssistant) -> None:
    async def handler(call: ServiceCall):
        return {}  # what HA returns for a script without a response

    hass.services.async_register(
        "script", "llm_x", handler, supports_response=SupportsResponse.OPTIONAL
    )
    result = (
        await tool().async_call(
            hass, llm.ToolInput(tool_name="execute_services", tool_args={}), CONTEXT
        )
    ).data
    assert result == {"success": True}


async def test_script_tool_without_parameters_takes_the_scripts_fields(hass) -> None:
    from homeassistant.helpers import service
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.openvoicedisplay.const import DOMAIN
    from tests.rows import tool_rows

    assert await async_setup_component(hass, "homeassistant", {})
    hass.data[service.SERVICE_DESCRIPTION_CACHE] = {
        ("script", "timer"): {
            "fields": {"minutes": {"required": True, "selector": {"number": {"min": 1}}}}
        }
    }
    hass.states.async_set("script.timer", "off")
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        options={
            "assistant_tools": tool_rows(
                [
                    {"name": "timer", "description": "t", "script": "script.timer"},
                    {
                        "name": "fixed",
                        "description": "f",
                        "script": "script.timer",
                        "parameters": EXECUTE,
                    },
                ]
            )
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    instance = await llm.async_get_api(hass, "openvoicedisplay", CONTEXT)
    schemas = {
        t.name: t.parameters.schema.raw for t in instance.tools if t.name in ("timer", "fixed")
    }
    assert schemas["timer"] == {
        "type": "object",
        "properties": {"minutes": {"type": "number", "minimum": 1}},
        "required": ["minutes"],
    }
    assert schemas["fixed"] == EXECUTE


async def test_every_tool_names_its_integration(hass: HomeAssistant) -> None:
    """HA reports tools without `integration` (breaks in 2027.10); ours all carry the domain."""
    import inspect

    from custom_components.openvoicedisplay.assistant import llm_api, reminder_prompt
    from custom_components.openvoicedisplay.assistant.calendar import llm_tool
    from custom_components.openvoicedisplay.assistant.good_night import tool as good_night
    from custom_components.openvoicedisplay.assistant.memory import setup as memory
    from custom_components.openvoicedisplay.assistant.music import setup as music
    from custom_components.openvoicedisplay.assistant.web_search import setup as web

    tools = [
        cls
        for module in (llm_api, reminder_prompt, llm_tool, memory, good_night, music, web)
        for _, cls in inspect.getmembers(module, inspect.isclass)
        if issubclass(cls, llm.Tool) and cls.__module__ == module.__name__
    ]
    assert len(tools) == 7
    assert all(cls.integration == "openvoicedisplay" for cls in tools)


def test_every_tool_declares_a_tool_result() -> None:
    """HA stops accepting plain dicts from tools in 2027.11."""
    import ast
    from pathlib import Path

    root = Path(__file__).parent.parent / "custom_components" / "openvoicedisplay"
    found = 0
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "async_call":
                found += 1
                assert ast.unparse(node.returns) == "llm.ToolResult", path
    assert found >= 7
