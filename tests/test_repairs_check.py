"""missing_entity repairs: raised for a reference that does not exist, cleared when fixed."""

from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.openvoicedisplay import repairs_check
from custom_components.openvoicedisplay.const import CONF_SATELLITE, DOMAIN
from tests.rows import calendar_rows, tool_rows


def issue(hass, entry, key):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"missing_entity_{entry.entry_id}_{key}")


async def main_entry(hass, options=None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        version=2,
        options=options or {},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def later(hass, seconds=repairs_check.DEBOUNCE_SECONDS + 1) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("option", "value", "area"),
    [
        ("weather_entity", "weather.gone", "modules"),
        ("main_agent", "conversation.gone", "assistant"),
        ("fallback_agent", "conversation.gone", "assistant"),
        ("search_agent", "conversation.gone", "assistant"),
        ("pause_entity", "input_boolean.gone", "assistant"),
        ("pipeline", "gone-id", "assistant"),
    ],
)
async def test_main_option_reference_is_reported(hass: HomeAssistant, option, value, area) -> None:
    entry = await main_entry(hass, {option: value})
    assert entry.state is ConfigEntryState.LOADED
    found = issue(hass, entry, option)
    assert found is not None and found.translation_key == f"missing_entity_{area}"
    assert found.translation_placeholders == {"setting": option, "entity": value}
    assert not found.is_fixable and found.severity is ir.IssueSeverity.WARNING


async def test_tool_script_and_calendar_are_reported(hass: HomeAssistant) -> None:
    entry = await main_entry(
        hass,
        {
            "assistant_tools": tool_rows(
                [{"name": "lamp", "description": "d", "script": "script.gone"}]
            ),
            "calendar_list": calendar_rows([{"entity": "calendar.gone"}]),
        },
    )
    tool = issue(hass, entry, "tool_lamp")
    assert tool is not None and tool.translation_key == "missing_entity_tools"
    assert tool.translation_placeholders["entity"] == "script.gone"
    calendar = issue(hass, entry, "calendar_calendar.gone")
    assert calendar is not None and calendar.translation_key == "missing_entity_calendars"


async def test_state_only_entity_is_not_missing(hass: HomeAssistant) -> None:
    hass.states.async_set("weather.home", "sunny")
    entry = await main_entry(hass, {"weather_entity": "weather.home"})
    assert issue(hass, entry, "weather_entity") is None


async def test_deleting_and_restoring_an_entity_raises_and_clears(hass: HomeAssistant) -> None:
    registry = er.async_get(hass)
    switch = registry.async_get_or_create("switch", "test", "pause", suggested_object_id="pause")
    entry = await main_entry(hass, {"pause_entity": switch.entity_id})
    assert issue(hass, entry, "pause_entity") is None
    registry.async_remove(switch.entity_id)
    await later(hass)
    assert issue(hass, entry, "pause_entity") is not None
    assert entry.state is ConfigEntryState.LOADED
    registry.async_get_or_create("switch", "test", "pause", suggested_object_id="pause")
    await later(hass)
    assert issue(hass, entry, "pause_entity") is None


async def test_removing_the_option_clears_the_issue(hass: HomeAssistant) -> None:
    entry = await main_entry(hass, {"pause_entity": "input_boolean.gone"})
    assert issue(hass, entry, "pause_entity") is not None
    hass.config_entries.async_update_entry(entry, options={})
    await hass.async_block_till_done()
    assert issue(hass, entry, "pause_entity") is None


async def test_unloading_clears_the_issues(hass: HomeAssistant) -> None:
    entry = await main_entry(hass, {"pause_entity": "input_boolean.gone"})
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert issue(hass, entry, "pause_entity") is None


async def test_checked_again_when_home_assistant_has_started(hass: HomeAssistant) -> None:
    hass.set_state(CoreState.not_running)
    entry = await main_entry(hass, {"pause_entity": "input_boolean.late"})
    registry = er.async_get(hass)
    registry.async_get_or_create("input_boolean", "test", "late", suggested_object_id="late")
    hass.set_state(CoreState.running)
    hass.bus.async_fire("homeassistant_started")
    await later(hass)  # also drains the debounce timer of the registry event
    assert issue(hass, entry, "pause_entity") is None


async def test_device_links_and_feature_entities_are_reported(
    hass: HomeAssistant, satellite
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        version=2,
        options={
            "alarm_entity": "switch.gone",
            "presence_entity": "person.gone",
            "auto_brightness_entity": "switch.gone2",
            "busy_entities": ["binary_sensor.gone", satellite.mute],
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    for key in (
        "alarm_entity",
        "presence_entity",
        "auto_brightness_entity",
        "busy_entities_binary_sensor.gone",
    ):
        assert issue(hass, entry, key) is not None, key
    assert issue(hass, entry, "alarm_entity").translation_key == "missing_entity_device"
    assert issue(hass, entry, f"busy_entities_{satellite.mute}") is None
    assert issue(hass, entry, "media_player") is None  # derived from the device: present


async def test_a_bug_in_the_check_never_breaks_the_setup(hass: HomeAssistant, monkeypatch, caplog):
    def boom(*_args):
        raise RuntimeError("bug")

    monkeypatch.setattr(repairs_check, "_main_references", boom)
    entry = await main_entry(hass, {"pause_entity": "input_boolean.gone"})
    assert entry.state is ConfigEntryState.LOADED
    assert "Checking the references" in caplog.text


def test_issue_texts_are_translated() -> None:
    import json
    from pathlib import Path

    folder = Path(__file__).parent.parent / "custom_components" / DOMAIN / "translations"
    for lang in ("en", "de"):
        texts = json.loads((folder / f"{lang}.json").read_text())
        for area in ("modules", "assistant", "tools", "calendars", "device"):
            issue_text = texts["issues"][f"missing_entity_{area}"]
            for placeholder in ("{setting}", "{entity}"):
                assert placeholder in issue_text["description"], (lang, area, placeholder)
            assert "{entity}" in issue_text["title"], (lang, area)
        debug = texts["options"]["step"]["general"]["data"]["debug"]
        assert debug, lang


async def test_nothing_is_checked_before_home_assistant_has_started(hass: HomeAssistant) -> None:
    hass.set_state(CoreState.not_running)
    entry = await main_entry(hass, {"pause_entity": "input_boolean.gone"})
    assert issue(hass, entry, "pause_entity") is None
    hass.set_state(CoreState.running)
    hass.bus.async_fire("homeassistant_started")
    await later(hass)
    assert issue(hass, entry, "pause_entity") is not None


def api_issue(hass, entry):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"llm_api_missing_{entry.entry_id}")


async def test_main_agent_without_the_llm_api_is_reported_until_fixed(hass: HomeAssistant) -> None:
    from tests.settings_nav import add_agent

    agent = add_agent(hass, ["assist"])
    entry = await main_entry(hass, {"main_agent": agent})
    found = api_issue(hass, entry)
    assert found is not None and found.translation_key == "llm_api_missing"
    assert found.translation_placeholders == {"agent": "Agent"}
    source = hass.config_entries.async_entries("openai_conversation")[0]
    sub = next(iter(source.subentries.values()))
    hass.config_entries.async_update_subentry(
        source, sub, data={"llm_hass_api": ["openvoicedisplay"]}
    )
    repairs_check.check(hass, entry)
    assert api_issue(hass, entry) is None


async def test_no_api_issue_when_storage_is_unknown(hass: HomeAssistant) -> None:
    entry = await main_entry(hass, {"main_agent": "conversation.elsewhere"})
    hass.states.async_set("conversation.elsewhere", "unknown")
    repairs_check.check(hass, entry)
    assert api_issue(hass, entry) is None


async def test_api_issue_clears_by_itself_when_the_agent_ticks_the_api(
    hass: HomeAssistant,
) -> None:
    from tests.settings_nav import add_agent

    agent = add_agent(hass, ["assist"])
    entry = await main_entry(hass, {"main_agent": agent})
    assert api_issue(hass, entry) is not None
    source = hass.config_entries.async_entries("openai_conversation")[0]
    sub = next(iter(source.subentries.values()))
    hass.config_entries.async_update_subentry(
        source, sub, data={"llm_hass_api": ["openvoicedisplay"]}
    )
    await later(hass)  # no registry event: the config entry change is the trigger
    assert api_issue(hass, entry) is None
