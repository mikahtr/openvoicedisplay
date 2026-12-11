"""A referenced entity that does not exist degrades only its feature: the entry still loads."""

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers import llm
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import CONF_BROWSER_ID, CONF_SATELLITE, DOMAIN
from tests.rows import calendar_rows, tool_rows

GONE = "gone"
MAIN = {
    "weather_entity": f"weather.{GONE}",
    "main_agent": f"conversation.{GONE}",
    "fallback_agent": f"conversation.{GONE}",
    "search_agent": f"conversation.{GONE}",
    "pause_entity": f"binary_sensor.{GONE}",
    "pipeline": "no-such-pipeline",
    "memory": True,
    "music": True,
    "web_search": True,
    "display_agent": True,
}
DEVICE = {
    "alarm_entity": f"switch.{GONE}",
    "media_player": f"media_player.{GONE}",
    "wake_threshold_entity": f"number.{GONE}",
    "brightness_entity": f"number.{GONE}",
    "mute_entity": f"switch.{GONE}",
    "music_player": f"media_player.{GONE}",
    "refresh_entity": f"button.{GONE}",
    "light_sensor": f"sensor.{GONE}",
    "dnd_entity": f"switch.{GONE}",
    "auto_brightness_entity": f"switch.{GONE}",
    "presence_entity": f"person.{GONE}",
    "busy_entities": [f"binary_sensor.{GONE}"],
    CONF_BROWSER_ID: "dev-1",
}


@pytest.mark.parametrize("key", list(MAIN))
async def test_main_entry_loads_with_one_missing_reference(hass: HomeAssistant, key) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", version=2, options={key: MAIN[key]}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def test_main_entry_loads_with_everything_missing_and_skips_the_tool(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        version=2,
        options={
            **MAIN,
            "assistant_tools": tool_rows(
                [
                    {"name": "gone_tool", "description": "d", "script": f"script.{GONE}"},
                    {"name": "ok_tool", "description": "d", "script": "script.ok"},
                ]
            ),
            "calendar_list": calendar_rows([{"entity": f"calendar.{GONE}"}]),
        },
    )
    hass.states.async_set("script.ok", "off")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    instance = await llm.async_get_api(hass, DOMAIN, llm.LLMContext("test", None, None, None, None))
    assert [t.name for t in instance.tools if t.name.endswith("_tool")] == ["ok_tool"]
    assert not [i for i in _issues(hass) if "failed" in i]


def _issues(hass: HomeAssistant) -> list[str]:
    return [i for d, i in ir.async_get(hass).issues if d == DOMAIN]


@pytest.mark.parametrize("key", [k for k in DEVICE if k != CONF_BROWSER_ID])
async def test_device_entry_loads_with_one_missing_link(
    hass: HomeAssistant, satellite, key
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        version=2,
        options={key: DEVICE[key], CONF_BROWSER_ID: "dev-1"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert not [i for i in _issues(hass) if "failed" in i]


async def _device(hass, satellite, options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        version=2,
        options=options,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _issue(hass, entry, key):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"missing_entity_{entry.entry_id}_{key}")


async def test_device_with_every_link_missing_loads_without_failures(
    hass: HomeAssistant, satellite
) -> None:
    entry = await _device(hass, satellite, DEVICE)
    assert entry.state is ConfigEntryState.LOADED
    assert not [i for i in _issues(hass) if "failed" in i]
