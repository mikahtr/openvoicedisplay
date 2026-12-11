"""The calendar tool: works on Home Assistant calendar entities without CalDAV, and offers the
actions other integrations register."""

import pytest
import voluptuous as vol
from homeassistant.components.calendar import DATA_COMPONENT
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events

from custom_components.openvoicedisplay.assistant.calendar.llm_tool import (
    TOOL,
    CalendarLLMTool,
    normalized,
)
from custom_components.openvoicedisplay.assistant.calendar.setup import CalendarModule
from custom_components.openvoicedisplay.assistant.modules import running
from custom_components.openvoicedisplay.assistant.tools import ToolConfig
from custom_components.openvoicedisplay.const import DOMAIN
from custom_components.openvoicedisplay.data_sources.calendar_port import (
    CALENDAR_PORT,
    CalendarAction,
    calendar_actions,
    register_calendar_action,
)

from .running_module import run_module
from .test_calendar_ha import FakeCalendar

CONFIG = ToolConfig("calendar", "Calendar", TOOL.parameters, builtin="calendar")
CTX = llm.LLMContext(platform="test", context=None, language="en", assistant=None, device_id=None)


def tool_input(**args) -> llm.ToolInput:
    return llm.ToolInput(tool_name="calendar", tool_args=args)


def test_normalization_like_calendar_py() -> None:
    assert normalized(
        {"action": " read ", "day": "", "until": None, "location": "None", "n": 3}
    ) == {
        "action": "read",
        "n": "3",
    }


@pytest.fixture
async def module(hass: HomeAssistant, freezer) -> CalendarModule:
    """The calendar module on one Home Assistant calendar, no CalDAV."""
    freezer.move_to("2026-10-19 12:00:00+02:00")
    await hass.config.async_set_time_zone("Europe/Berlin")
    assert await async_setup_component(hass, "calendar", {})
    await hass.data[DATA_COMPONENT].async_add_entities([FakeCalendar("Home")])
    entry = MockConfigEntry(domain=DOMAIN, options={"calendar": True})
    entry.add_to_hass(hass)
    module = CalendarModule(hass, entry)
    run_module(hass, "calendar", module)
    return module


async def ask(tool: CalendarLLMTool, hass: HomeAssistant, **args) -> str:
    return (await tool.async_call(hass, tool_input(**args), CTX)).data["r"]


async def test_tool_without_caldav_adds_reads_deletes_and_undoes(
    hass: HomeAssistant, module: CalendarModule
) -> None:
    assert CALENDAR_PORT not in hass.data
    events = async_capture_events(hass, "openvoicedisplay_calendar_changed")
    tool = CalendarLLMTool(hass, CONFIG, module.async_execute)

    r = await ask(tool, hass, action="add", title="Dentist", day="2026-10-20", time="9")
    assert r == "Added to Home: Tue 2026-10-20 09:00–10:00 Dentist"  # noqa: RUF001
    assert await ask(tool, hass, action="read", day="2026-10-20") == (
        "Tue 2026-10-20:\nTue 2026-10-20 09:00–10:00 Dentist"  # noqa: RUF001
    )
    r = await ask(tool, hass, action="change", query="dentist", time="11")
    assert r.startswith("Changed, before: Tue 2026-10-20 09:00–10:00 Dentist\nnow: ")  # noqa: RUF001
    assert "11:00–12:00 Dentist [Home]" in r  # noqa: RUF001
    assert (await ask(tool, hass, action="delete", query="dentist")).startswith("Deleted: ")
    assert (
        await ask(tool, hass, action="search", query="dentist") == "Nothing found (next 12 months)."
    )
    assert (await ask(tool, hass, action="undo")).startswith("Undone: Deleted: ")
    assert "Dentist" in await ask(tool, hass, action="search", query="dentist")
    await hass.async_block_till_done()
    assert len(events) == 4  # add, change, delete, undo


async def test_service_without_caldav(hass: HomeAssistant, module: CalendarModule) -> None:
    r = await hass.services.async_call(
        DOMAIN,
        "calendar",
        {"action": "add", "title": "Run", "day": "2026-10-21"},
        blocking=True,
        return_response=True,
    )
    assert r == {"result": "Added to Home: Wed 2026-10-21 all day Run"}


async def test_registered_action_runs_and_is_offered(
    hass: HomeAssistant, module: CalendarModule
) -> None:
    seen = []

    async def briefing(args: dict[str, str]) -> str:
        seen.append(args)
        return "Today: nothing."

    entry = module.entry
    tool = CalendarLLMTool(hass, CONFIG, module.async_execute)
    assert "briefing" not in tool.parameters.schema.raw["properties"]["action"]["enum"]
    register_calendar_action(hass, entry, "briefing", CalendarAction(briefing))
    tool = CalendarLLMTool(hass, CONFIG, module.async_execute)
    enum = tool.parameters.schema.raw["properties"]["action"]["enum"]
    assert enum == ["read", "search", "add", "change", "delete", "undo", "briefing"]
    assert await ask(tool, hass, action="briefing", id="x") == "Today: nothing."
    assert seen == [{"action": "briefing", "id": "x"}]
    # the service takes the registered action name too (the tool is the only route to the handler)
    await hass.services.async_call(DOMAIN, "calendar", {"action": "briefing"}, blocking=True)
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "calendar", {"action": "apply"}, blocking=True)


async def test_unregistered_action_is_unknown(hass: HomeAssistant, module: CalendarModule) -> None:
    tool = CalendarLLMTool(hass, CONFIG, module.async_execute)
    assert await ask(tool, hass, action="apply", id="a1") == "Error: unknown action"
    entry = module.entry
    register_calendar_action(hass, entry, "apply", CalendarAction(lambda a: _answer("ok")))
    assert await ask(tool, hass, action="apply") == "ok"
    for unload in entry._on_unload or []:
        unload()
    assert await ask(tool, hass, action="apply") == "Error: unknown action"


async def _answer(answer: str) -> str:
    return answer


async def test_changing_action_announces_only_success_and_ignores_refresh_errors(
    hass: HomeAssistant, module: CalendarModule
) -> None:
    events = async_capture_events(hass, "openvoicedisplay_calendar_changed")
    refreshed = []

    async def refresh(call: ServiceCall) -> None:
        refreshed.append(1)
        if len(refreshed) == 2:
            raise HomeAssistantError("refresh failed")

    hass.services.async_register(DOMAIN, "refresh_calendar", refresh)
    answers = ["Applied: moved", "Applied: again", "Error: gone"]

    async def apply(args: dict[str, str]) -> str:
        return answers.pop(0)

    register_calendar_action(hass, module.entry, "apply", CalendarAction(apply, True))
    tool = CalendarLLMTool(hass, CONFIG, module.async_execute)
    for expected in answers[:]:
        assert await ask(tool, hass, action="apply", id="a1") == expected
    await hass.async_block_till_done()
    assert len(events) == 2 and refreshed == [1, 1]


async def test_registered_actions_leave_with_their_entry(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={"calendar": True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert calendar_actions(hass) == {}

    async def noop(args: dict[str, str]) -> str:
        return "ok"

    register_calendar_action(hass, entry, "briefing", CalendarAction(noop))
    register_calendar_action(hass, entry, "apply", CalendarAction(noop, changes_calendar=True))
    assert set(calendar_actions(hass)) == {"briefing", "apply"}
    assert calendar_actions(hass)["apply"].changes_calendar
    assert not calendar_actions(hass)["briefing"].changes_calendar
    await hass.config_entries.async_unload(entry.entry_id)
    assert calendar_actions(hass) == {}


async def test_the_ha_calendars_serve(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={"calendar": True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert CALENDAR_PORT not in hass.data and calendar_actions(hass) == {}
    assert running(hass, "calendar") is not None
