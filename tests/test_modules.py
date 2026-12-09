"""The module registry through its public interface, with fake modules."""

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers import llm
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.assistant.modules import (
    AssistantModule,
    BuiltinTool,
    ModuleContext,
    Started,
    builtin_tool_factory,
    modules,
    register,
    running,
    unregister,
)
from custom_components.openvoicedisplay.const import DOMAIN

from .rows import tool_rows

PARAMETERS = {"type": "object", "properties": {}}
ROW = {
    "name": "fake_tool",
    "description": "Fake.",
    "parameters": PARAMETERS,
    "builtin": "fake_tool",
}


class FakeTool(llm.Tool):
    name = "fake_tool"
    parameters = vol.Schema({})

    async def async_call(self, hass, tool_input, llm_context) -> llm.ToolResult:
        return llm.ToolResult({"ok": True})


def fake(name: str = "fake", **kwargs) -> AssistantModule:
    async def start(ctx: ModuleContext) -> Started:
        return Started(name, {"fake_tool": lambda _config: FakeTool()})

    return AssistantModule(name, f"{name}_on", kwargs.pop("start", start), **kwargs)


async def failing(ctx: ModuleContext) -> Started:
    raise RuntimeError("broken")


async def setup_assistant(hass: HomeAssistant, rows=(), **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        options={"assistant_tools": tool_rows(list(rows)), **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def issue(hass: HomeAssistant, name: str):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"module_failed_{name}")


async def test_tool_of_a_module_is_offered_by_the_api(hass: HomeAssistant) -> None:
    register(hass, fake(tool=BuiltinTool("fake_tool", PARAMETERS)))
    await setup_assistant(hass, [ROW], fake_on=True)
    context = llm.LLMContext("t", None, "en", "conversation", None)
    api = await llm.async_get_api(hass, DOMAIN, context)
    assert [t.name for t in api.tools if t.name not in ("alarm", "reminder")] == ["fake_tool"]
    assert running(hass, "fake") == "fake"


async def test_failing_module_raises_an_issue_and_the_others_load(hass: HomeAssistant) -> None:
    register(hass, fake("broken", start=failing))
    register(hass, fake("fine"))
    entry = await setup_assistant(hass, broken_on=True, fine_on=True)
    assert entry.state is ConfigEntryState.LOADED
    assert issue(hass, "broken").translation_placeholders == {"module": "broken"}
    assert running(hass, "broken") is None
    assert running(hass, "fine") == "fine"
    register(hass, fake("broken"))  # fixed: replaced by name, the entry reloads
    await hass.async_block_till_done()
    assert issue(hass, "broken") is None
    assert running(hass, "broken") == "broken"


async def test_unload_clears_the_started_modules(hass: HomeAssistant) -> None:
    register(hass, fake())
    entry = await setup_assistant(hass, fake_on=True)
    assert builtin_tool_factory(hass, "fake_tool")
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert running(hass, "fake") is None
    assert builtin_tool_factory(hass, "fake_tool") is None


async def test_disabled_module_is_not_started_and_cleans_up(hass: HomeAssistant) -> None:
    calls: list[str] = []

    async def start(ctx: ModuleContext) -> Started:
        calls.append("start")
        return Started()

    async def cleanup(hass: HomeAssistant) -> None:
        calls.append("cleanup")

    register(hass, fake(start=start, on_disabled=cleanup))
    await setup_assistant(hass)
    assert calls == ["cleanup"]
    assert running(hass, "fake") is None


async def test_late_registration_reloads_the_loaded_assistant(hass: HomeAssistant) -> None:
    entry = await setup_assistant(hass, fake_on=True)
    assert running(hass, "fake") is None
    register(hass, fake())
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert running(hass, "fake") == "fake"


async def test_module_needing_a_failed_or_missing_module_is_skipped(hass: HomeAssistant) -> None:
    register(hass, fake("base", start=failing))
    register(hass, fake("dependent", requires=("base",)))
    register(hass, fake("alone", requires=("absent",)))
    await setup_assistant(hass, base_on=True, dependent_on=True, alone_on=True)
    assert issue(hass, "base") is not None
    assert issue(hass, "dependent") is None
    assert running(hass, "dependent") is None
    assert running(hass, "alone") is None


async def test_module_sees_the_one_it_requires(hass: HomeAssistant) -> None:
    async def start(ctx: ModuleContext) -> Started:
        return Started(ctx.running("base") + "!")

    register(hass, fake("base"))
    register(hass, fake("dependent", start=start, requires=("base",)))
    await setup_assistant(hass, base_on=True, dependent_on=True)
    assert running(hass, "dependent") == "base!"


async def test_failing_cleanup_of_a_disabled_module_does_not_stop_the_others(
    hass: HomeAssistant,
) -> None:
    async def broken_cleanup(hass: HomeAssistant) -> None:
        raise RuntimeError("broken")

    register(hass, fake("off", on_disabled=broken_cleanup))
    register(hass, fake("fine"))
    await setup_assistant(hass, fine_on=True)
    assert running(hass, "fine") == "fine"
    assert issue(hass, "off") is not None


async def test_module_without_option_runs_while_registered(hass: HomeAssistant) -> None:
    entry = await setup_assistant(hass)
    register(hass, AssistantModule("foreign", None, fake().start))
    await hass.async_block_till_done()
    assert running(hass, "foreign") == "fake"
    unregister(hass, "foreign")
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert running(hass, "foreign") is None
    unregister(hass, "foreign")  # unknown name: nothing happens


async def test_register_before_another_module(hass: HomeAssistant) -> None:
    register(hass, fake("first"))
    register(hass, fake("last"))
    register(hass, fake("early"), before="last")
    names = [m.name for m in modules(hass)]
    assert names.index("first") < names.index("early") < names.index("last")
