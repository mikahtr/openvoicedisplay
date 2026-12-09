"""Assistant entry: creation and options."""

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.openvoicedisplay.assistant.bundled import BUNDLED
from custom_components.openvoicedisplay.assistant.options_flow import modules_menu
from custom_components.openvoicedisplay.assistant.tools import ToolConfig, tool_from_data
from custom_components.openvoicedisplay.const import DOMAIN
from tests.rows import tool_rows
from tests.settings_nav import install, open_page

MODULES_MENU = modules_menu(BUNDLED)

TOOL = {
    "name": "manage_timer",
    "description": "Timer",
    "parameters": {
        "type": "object",
        "properties": {"action_type": {"type": "string", "enum": ["set", "list"]}},
        "required": ["action_type"],
    },
    "script": "script.llm_timer_handler",
}


async def create_assistant(hass: HomeAssistant):
    """The main entry, created by the first run of the user flow."""
    return await install(hass)


async def _form(hass, entry, step):
    return await open_page(hass, entry, step)


@pytest.fixture
def pipelines():
    from types import SimpleNamespace
    from unittest.mock import patch

    with patch(
        "custom_components.openvoicedisplay.assistant.options_flow.pipeline_ids",
        lambda hass: {"p1": "Full-OpenAI"},
    ):
        yield SimpleNamespace()


async def test_assistant_options(hass: HomeAssistant, pipelines) -> None:
    entry = (await create_assistant(hass))["result"]
    hass.config_entries.async_update_entry(entry, options={"expert_mode": True})
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert menu["type"] is FlowResultType.MENU
    assert "assistant" in menu["menu_options"]
    result = await open_page(hass, entry, "assistant")
    assert result["step_id"] == "assistant"
    assert not {"tools", "tool_views", "scripts"} & {str(k) for k in result["data_schema"].schema}
    good = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "prompt_tail": "# Jetzt",  # german-ok
            "main_agent": "conversation.openai_conversation",
        },
    )
    assert good["type"] is FlowResultType.MENU
    assert entry.options["main_agent"] == "conversation.openai_conversation"
    again = await open_page(hass, entry, "advanced")
    unknown = await hass.config_entries.options.async_configure(
        again["flow_id"],
        {"pipeline": "gibts-nicht"},  # german-ok
    )
    assert unknown["errors"] == {"pipeline": "unknown_pipeline"}
    good = await hass.config_entries.options.async_configure(
        unknown["flow_id"], {"pipeline": "p1", "fallback_agent": "conversation.other"}
    )
    assert good["type"] is FlowResultType.MENU
    assert entry.options["pipeline"] == "p1" and entry.options["main_agent"]
    assert entry.options["fallback_agent"] == "conversation.other"
    # model and AI task fields: nothing stored unless chosen
    models = ("memory_task", "search_fallback_agent", "display_task")
    assert [k for k in models if k in entry.options] == []


def test_tool_from_data(hass: HomeAssistant) -> None:
    assert tool_from_data(hass, TOOL) == ToolConfig(
        "manage_timer", "Timer", TOOL["parameters"], "script.llm_timer_handler"
    )
    mem = {k: v for k, v in TOOL.items() if k != "script"} | {"builtin": "memory"}
    assert tool_from_data(hass, mem).builtin == "memory"


@pytest.mark.parametrize(
    "row",
    [
        {**TOOL, "script": "light.x"},
        {**TOOL, "parameters": {"type": "string"}},
        {**TOOL, "builtin": "memory"},  # script and builtin
        {k: v for k, v in TOOL.items() if k != "script"},  # neither
        {k: v for k, v in TOOL.items() if k != "script"} | {"builtin": "mail"},
    ],
)
def test_tool_from_data_rejects(hass: HomeAssistant, row) -> None:
    with pytest.raises(vol.Invalid):
        tool_from_data(hass, row)


async def _step(hass, entry, step, data):
    form = await _form(hass, entry, step)
    return await hass.config_entries.options.async_configure(form["flow_id"], data)


async def test_module_steps_keep_the_other_options(hass: HomeAssistant) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", options={"assistant_tools": [TOOL], "memory": True}
    )
    entry.add_to_hass(hass)
    result = await _step(hass, entry, "calendars", {"calendar": True})
    assert result["type"] is FlowResultType.MENU
    assert entry.options["assistant_tools"] == [TOOL] and entry.options["memory"] is True
    assert entry.options["calendar"] is True
    # a field left out of its step is cleared, the rest stays
    await _step(hass, entry, "calendars", {"calendar": False})
    assert not entry.options.get("calendar") and entry.options["assistant_tools"] == [TOOL]


async def test_calendar_wired(hass: HomeAssistant) -> None:
    from homeassistant.helpers import llm
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    tool = {
        "name": "calendar",
        "description": "Calendar",
        "parameters": {"type": "object", "properties": {"action": {"type": "string"}}},
        "builtin": "calendar",
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        options={"calendar": True, "assistant_tools": tool_rows([tool])},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.services.has_service(DOMAIN, "calendar")
    ctx = llm.LLMContext(
        platform="t", context=None, language="de", assistant="conversation", device_id=None
    )
    api = await llm.async_get_api(hass, "openvoicedisplay", ctx)
    assert [t.name for t in api.tools if t.name not in ("alarm", "reminder")] == ["calendar"]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_tavily_key_not_sent_and_kept(hass: HomeAssistant, pipelines) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", options={"tavily_api_key": "tvly-geheim"}
    )
    entry.add_to_hass(hass)
    form = await _form(hass, entry, "web_search")
    assert "tvly-geheim" not in repr(form["data_schema"].schema)
    await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert entry.options["tavily_api_key"] == "tvly-geheim"
    await _step(hass, entry, "web_search", {"tavily_api_key": "tvly-neu"})  # german-ok
    assert entry.options["tavily_api_key"] == "tvly-neu"  # german-ok
