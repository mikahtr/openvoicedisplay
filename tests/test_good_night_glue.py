"""Good-night module wiring: independent of the calendar module, settings stored as overrides."""

import datetime as dt
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import intent, llm
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.openvoicedisplay.assistant.good_night.const import INTENT_GOOD_NIGHT
from custom_components.openvoicedisplay.assistant.modules import running
from custom_components.openvoicedisplay.const import DOMAIN
from tests.settings_nav import open_page

from .rows import tool_rows

GOOD_NIGHT = {
    "name": "good_night",
    "description": "Say good night.",
    "parameters": {"type": "object", "properties": {}},
    "builtin": "good_night",
}


async def test_module_set_up_without_calendar_module(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        options={"good_night": True, "assistant_tools": tool_rows([GOOD_NIGHT])},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert running(hass, "good_night") is not None
    assert INTENT_GOOD_NIGHT in {h.intent_type for h in intent.async_get(hass)}
    ctx = llm.LLMContext(
        platform="t", context=None, language="de", assistant="conversation", device_id=None
    )
    api = await llm.async_get_api(hass, "openvoicedisplay", ctx)
    assert [t.name for t in api.tools if t.name != "reminder"] == ["good_night", "alarm"]
    await hass.config_entries.async_unload(entry.entry_id)
    assert running(hass, "good_night") is None


async def test_options_store_overrides_only(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={})
    entry.add_to_hass(hass)
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert "good_night" not in menu["menu_options"]
    sub = await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": "modules"}
    )
    assert "good_night" in sub["menu_options"]
    form = await hass.config_entries.options.async_configure(
        sub["flow_id"], {"next_step_id": "good_night"}
    )
    assert "good_night" in {str(k) for k in form["data_schema"].schema}
    result = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert result["type"] is FlowResultType.MENU
    assert entry.options == {}


async def test_good_night_step_starts_with_its_switch_and_stores_the_rest(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={})
    entry.add_to_hass(hass)
    form = await open_page(hass, entry, "good_night")
    assert str(next(iter(form["data_schema"].schema))) == "good_night"
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"good_night": True, "lead_online": 45}
    )
    assert result["type"] is FlowResultType.MENU
    assert entry.options == {"good_night": True, "lead_online": 45}


async def test_evening_done_sensor_follows_the_routine_and_falls_at_the_rollover(
    hass: HomeAssistant, freezer
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(dt.datetime(2026, 10, 10, 22, 30, tzinfo=ZoneInfo("Europe/Berlin")))
    er.async_get(hass).async_get_or_create(  # the sensor is disabled by default
        "binary_sensor",
        DOMAIN,
        "assistant_evening_done",
        suggested_object_id="openvoicedisplay_evening_done",
        disabled_by=None,
    )
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={"good_night": True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.openvoicedisplay_evening_done").state == "off"
    routine = running(hass, "good_night")
    async with routine._store.locked() as d:
        d["evening_date"] = "2026-10-10"
    routine._listeners.notify()
    assert hass.states.get("binary_sensor.openvoicedisplay_evening_done").state == "on"
    freezer.move_to(dt.datetime(2026, 10, 11, 4, 0, 1, tzinfo=ZoneInfo("Europe/Berlin")))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.openvoicedisplay_evening_done").state == "off"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_alarm_tool_sets_and_deletes_alarms(hass: HomeAssistant, satellite) -> None:
    from custom_components.openvoicedisplay.assistant.llm_api import OpenVoiceDisplayAPI
    from custom_components.openvoicedisplay.timers.engine import ENGINE
    from custom_components.openvoicedisplay.timers.models import Kind

    hass.config.time_zone = "UTC"
    MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={"satellite": satellite.satellite}
    ).add_to_hass(hass)
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={"good_night": True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ctx = llm.LLMContext(
        platform="t",
        context=None,
        language="en",
        assistant="conversation",
        device_id=satellite.device_id,
    )
    instance = await OpenVoiceDisplayAPI(hass, [], "").async_get_api_instance(ctx)
    tool = next(t for t in instance.tools if t.name == "alarm")
    set_in = llm.ToolInput("alarm", {"action": "set", "time": "07:30"})
    assert (await tool.async_call(hass, set_in, ctx)).data["ok"]
    engine = hass.data[ENGINE]
    assert [t.kind for t in engine.list(satellite.device_id)] == [Kind.ALARM]
    gone = llm.ToolInput("alarm", {"action": "delete", "time": "07:30"})
    assert (await tool.async_call(hass, gone, ctx)).data["deleted"] == 1
    assert engine.list(satellite.device_id) == []
