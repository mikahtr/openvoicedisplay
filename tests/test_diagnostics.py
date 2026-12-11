"""Diagnostics for every entry type, secrets redacted."""

import json

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import CONF_BROWSER_ID, CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.diagnostics import async_get_config_entry_diagnostics

SECRETS = {
    "tavily_api_key": "tvly-SECRET-1",
    "feed_username": "alex@example.org",
    "feed_url": "https://feed.example/export?token=SECRET-3",
    "accounts": [
        {
            "name": "uni",
            "host": "imap.example.org",
            "username": "kennung-SECRET-4",
            "password": "SECRET-5",
        }
    ],
    "some_token": "SECRET-6",
    "other_secret": "SECRET-7",
    "webhook_key": "SECRET-8",
    "admin_password": "SECRET-9",
}


async def test_assistant_secrets_redacted(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        title="Assistant",
        options={**SECRETS, "memory": True, "weather_entity": "weather.home"},
    )
    entry.add_to_hass(hass)
    out = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(out)
    for leak in ("SECRET", "alex@example.org", "feed.example"):
        assert leak not in text
    options = out["entry"]["options"]
    assert options["memory"] is True and options["weather_entity"] == "weather.home"
    assert options["accounts"][0]["host"] == "imap.example.org"  # not secret: kept
    assert options["accounts"][0]["password"] == "**REDACTED**"
    assert out["entry"]["unique_id"] == "assistant"


async def test_served_by_ha(hass: HomeAssistant, hass_client) -> None:
    """HA's diagnostics integration finds the platform (download in the UI)."""
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant_custom_component.components.diagnostics import (
        get_diagnostics_for_config_entry,
    )

    assert await async_setup_component(hass, "diagnostics", {})
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options=SECRETS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    out = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert "SECRET" not in json.dumps(out) and out["entry"]["state"] == "loaded"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_data_entry(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="data", options={"weather_entity": "weather.home"}
    )
    entry.add_to_hass(hass)
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert out["entry"]["options"] == {"weather_entity": "weather.home"}


async def test_personal_text_is_redacted(hass: HomeAssistant) -> None:
    """Diagnostics go into public issues: the user's name, city, notes, prompts and timer names
    are what they wrote about themselves."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        title="Assistant",
        options={
            "user_name": "PRIVATE-1",
            "search_city": "PRIVATE-2",
            "memory_notes": "PRIVATE-3",
            "prompt_tail": "PRIVATE-4",
            "speech_prompt": "PRIVATE-5",
            "prompts": {"memory_extract": "PRIVATE-6"},
            "memory": True,
        },
    )
    entry.add_to_hass(hass)
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert "PRIVATE" not in json.dumps(out)
    assert out["entry"]["options"]["memory"] is True


async def test_reminder_names_are_redacted(hass: HomeAssistant, satellite) -> None:
    device = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    device.add_to_hass(hass)
    assert await hass.config_entries.async_setup(device.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        DOMAIN,
        "timer_start",
        {"device_id": satellite.device_id, "kind": "reminder", "seconds": 300, "name": "PRIVATE-7"},
        blocking=True,
        return_response=True,
    )
    out = await async_get_config_entry_diagnostics(hass, device)
    assert len(out["runtime"]["timers"]) == 1
    assert "PRIVATE" not in json.dumps(out)


async def test_satellite_entry_with_runtime_state(hass: HomeAssistant, satellite) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    out = await async_get_config_entry_diagnostics(hass, entry)
    json.dumps(out)  # serialisable
    assert out["entry"]["data"] == {CONF_SATELLITE: satellite.satellite}
    assert out["runtime"]["links"]["satellite"] == satellite.satellite
    assert out["runtime"]["display"] == {"view": "clock", "mode": "normal"}
    assert out["runtime"]["timers"] == []
    assert "dev-1" not in json.dumps(out)  # the browser id is redacted
    assert out["runtime"]["browser_id"] == "**REDACTED**"
    # not loaded: entry only
    await hass.config_entries.async_unload(entry.entry_id)
    assert "runtime" not in await async_get_config_entry_diagnostics(hass, entry)


async def test_satellite_entry_options_with_secrets_are_redacted(
    hass: HomeAssistant, satellite
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={"photo_url": "https://x.example/p?token=SECRET-1", "api_key": "SECRET-2"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert "SECRET" not in json.dumps(out) and "x.example" not in json.dumps(out)
    assert out["entry"]["options"] == {"photo_url": "**REDACTED**", "api_key": "**REDACTED**"}


async def test_rows_of_the_options_are_listed(hass: HomeAssistant) -> None:
    from tests.rows import calendar_rows, tool_rows

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        options={
            "assistant_tools": tool_rows([{"name": "t", "description": "d", "script": "script.t"}]),
            "calendar_list": calendar_rows([{"entity": "calendar.work", "color": "#010203"}]),
        },
    )
    entry.add_to_hass(hass)
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert "subentries" not in out["entry"]
    assert out["entry"]["options"]["assistant_tools"][0]["script"] == "script.t"
    assert out["entry"]["options"]["calendar_list"][0]["color"] == [1, 2, 3]
