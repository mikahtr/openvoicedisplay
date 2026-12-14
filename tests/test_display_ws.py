"""Panel websocket API."""

import asyncio
import json
from pathlib import Path

import pytest
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import (
    CONF_BROWSER_ID,
    CONF_SATELLITE,
    DOMAIN,
    NAME,
    PROJECT_URL,
)

VERSION = json.loads(Path("custom_components/openvoicedisplay/manifest.json").read_text())[
    "version"
]


@pytest.fixture
async def entry(hass, satellite):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)


async def subscribe(client, browser_id="dev-1", version=VERSION):
    await client.send_json_auto_id(
        {"type": "openvoicedisplay/subscribe", "browser_id": browser_id, "version": version}
    )
    assert (await client.receive_json())["success"]
    return (await client.receive_json())["event"]


async def test_registered_gets_config_and_state(hass, hass_ws_client, satellite, entry) -> None:
    client = await hass_ws_client(hass)
    first = await subscribe(client)
    assert first["type"] == "registered"
    assert first["device_id"] == satellite.device_id
    assert first["config"]["home_view"] == "clock"
    assert first["config"]["mute"] == satellite.mute
    assert first["config"]["refresh"] == satellite.refresh
    assert first["state"]["view"] == "clock"


async def test_registered_config_for_cards(hass, hass_ws_client, satellite, entry) -> None:
    """Sources by unique id (None = module off), background, language."""
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    weather = registry.async_get_or_create("sensor", DOMAIN, "data_weather")
    speakers = registry.async_get_or_create(
        "sensor", DOMAIN, "assistant_speakers", disabled_by=er.RegistryEntryDisabler.USER
    )
    assert speakers.disabled
    registry.async_get_or_create("number", DOMAIN, "assistant_return_seconds")  # central number
    client = await hass_ws_client(hass)
    config = (await subscribe(client))["config"]
    sources = config["sources"]
    assert sources["weather"] == weather.entity_id
    assert sources["calendar"] is None
    assert sources["speakers"] is None
    assert sources["hints"] == []
    assert sources["timers"] == registry.async_get_entity_id(
        "sensor", DOMAIN, f"{satellite.device_id}_timers"
    )
    assert sources["return_seconds"].startswith("number.")
    assert sources["display_size"].startswith("number.")
    assert config["background"] is None
    assert config["language"] == "en"  # HA's language while OpenVoiceDisplay's setting is unset
    assert [v["card"]["type"] for v in config["views"]][:2] == ["builtin:clock", "builtin:alarm"]

    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "background": "/local/bg.jpg"}
    )
    await hass.async_block_till_done()
    config = (await subscribe(await hass_ws_client(hass)))["config"]
    assert config["background"] == "/local/bg.jpg"


async def test_panel_config_comes_from_the_main_entry(hass, hass_ws_client, satellite) -> None:
    """Views, home view, language and time format are settings of the main entry. Changed views
    reload the display."""
    views = [
        {"name": "board", "card": {"type": "custom:board-card"}, "module": "/local/board.js"},
        {"name": "clock", "card": {"type": "builtin:clock"}},
    ]
    main = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        version=2,
        options={
            "language": "en",
            "time_format": "12",
            "home_view": "board",
            "views": views,
            "rain_threshold": 45,
            "reminder_ahead_h": 3,
        },
    )
    main.add_to_hass(hass)
    device = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1"},
        version=2,
    )
    device.add_to_hass(hass)
    assert await hass.config_entries.async_setup(device.entry_id)
    await hass.async_block_till_done()
    config = (await subscribe(await hass_ws_client(hass)))["config"]
    assert config["home_view"] == "board"
    assert [v["name"] for v in config["views"]][-1] == "board"
    assert config["language"] == "en" and config["time_format"] == "12"
    assert config["chip_titles"] == "fewer"
    assert config["display"] == {
        "rain_threshold": 45,
        "event_ahead_min": 180,
        "rain_ahead_h": 6,
        "reminder_ahead_h": 3,
    }
    hass.config_entries.async_update_entry(
        main, options={**main.options, "home_view": "clock", "views": views[1:]}
    )
    await hass.async_block_till_done()
    config = (await subscribe(await hass_ws_client(hass)))["config"]
    assert "board" not in [v["name"] for v in config["views"]]
    await hass.config_entries.async_unload(device.entry_id)


async def test_panel_config_has_locale_and_the_visual_cards_home(
    hass, hass_ws_client, satellite
) -> None:
    """locale = language-COUNTRY; a visual view without `home` gets Home Assistant's location,
    one that sets `home` keeps it."""
    hass.config.language, hass.config.country = "de", "DE"
    hass.config.latitude, hass.config.longitude, hass.config.location_name = (
        40.1,
        -88.2,
        "Springfield",
    )
    own = {"lat": 1.0, "lon": 2.0, "name": "Mine"}
    views = [
        {"name": "map", "card": {"type": "builtin:visual", "radar": "dwd", "home": own}},
        {"name": "visual", "card": {"type": "builtin:visual"}},
    ]
    MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", version=2, options={"views": views}
    ).add_to_hass(hass)
    device = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1"},
        version=2,
    )
    device.add_to_hass(hass)
    assert await hass.config_entries.async_setup(device.entry_id)
    config = (await subscribe(await hass_ws_client(hass)))["config"]
    assert config["locale"] == "de-DE" and config["country"] == "DE"
    assert config["user_agent"] == f"{NAME}/{VERSION} (+{PROJECT_URL})"
    by_name = {v["name"]: v["card"] for v in config["views"]}
    assert by_name["map"]["home"] == own
    assert by_name["visual"]["home"] == {"lat": 40.1, "lon": -88.2, "name": "Springfield"}
    hass.config.country = None
    config = (await subscribe(await hass_ws_client(hass)))["config"]
    assert config["locale"] is None and config["country"] is None
    await hass.config_entries.async_unload(device.entry_id)


async def test_messages_are_pushed(hass, hass_ws_client, satellite, entry) -> None:
    client = await hass_ws_client(hass)
    await subscribe(client)
    entry.runtime_data.display.show("info", {"message": "x"})
    assert (await client.receive_json())["event"] == {
        "type": "data",
        "view": "info",
        "data": {"message": "x"},
    }
    assert (await client.receive_json())["event"] == {"type": "navigate", "view": "info"}


async def test_touch(hass, hass_ws_client, satellite, entry) -> None:
    client = await hass_ws_client(hass)
    await subscribe(client)
    await client.send_json_auto_id({"type": "openvoicedisplay/touch", "browser_id": "dev-1"})
    assert (await client.receive_json())["success"]


async def test_unknown_browser_gets_unregistered(hass, hass_ws_client, satellite, entry) -> None:
    client = await hass_ws_client(hass)
    first = await subscribe(client, browser_id="pc-123")
    assert first == {"type": "unregistered", "browser_id": "pc-123"}
    await client.send_json_auto_id({"type": "openvoicedisplay/touch", "browser_id": "pc-123"})
    assert not (await client.receive_json())["success"]


@pytest.mark.parametrize(
    "msg",
    [
        {"type": "openvoicedisplay/subscribe", "browser_id": "x" * 129},
        {"type": "openvoicedisplay/subscribe", "browser_id": ""},
        {"type": "openvoicedisplay/subscribe", "browser_id": "dev-1", "version": "1" * 65},
        {"type": "openvoicedisplay/touch", "browser_id": "x" * 129},
        {"type": "openvoicedisplay/geocode", "browser_id": "dev-1", "query": "x" * 201},
        {
            "type": "openvoicedisplay/geocode",
            "browser_id": "dev-1",
            "query": "Köln",  # german-ok
            "language": "d" * 40,
        },
    ],
)
async def test_string_inputs_are_bounded(hass, hass_ws_client, satellite, entry, msg) -> None:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(msg)
    reply = await client.receive_json()
    assert not reply["success"] and reply["error"]["code"] == "invalid_format"


async def test_long_uuid_browser_id_is_fine(hass, hass_ws_client, satellite, entry) -> None:
    client = await hass_ws_client(hass)
    first = await subscribe(client, browser_id="dev-" + "0" * 124)
    assert first["type"] == "unregistered"


async def test_old_version_gets_reload_on_home(hass, hass_ws_client, satellite, entry) -> None:
    client = await hass_ws_client(hass)
    await subscribe(client, version="0.0.1-old")
    assert (await client.receive_json())["event"] == {"type": "reload"}


async def test_old_version_waits_until_home(hass, hass_ws_client, satellite, entry) -> None:
    entry.runtime_data.display.navigate("weather")
    client = await hass_ws_client(hass)
    await subscribe(client, version="0.0.1-old")
    entry.runtime_data.display.navigate("clock")
    assert (await client.receive_json())["event"] == {"type": "navigate", "view": "clock"}
    assert (await client.receive_json())["event"] == {"type": "reload"}


async def test_resubscribe_after_disconnect_gets_state(
    hass, hass_ws_client, satellite, entry
) -> None:
    first = await hass_ws_client(hass)
    assert (await subscribe(first))["state"]["view"] == "clock"
    entry.runtime_data.display.navigate("weather")
    await first.close()
    second = await hass_ws_client(hass)
    assert (await subscribe(second))["state"]["view"] == "weather"


async def test_options_reload_tells_panel_to_resubscribe(
    hass, hass_ws_client, satellite, entry
) -> None:
    client = await hass_ws_client(hass)
    await subscribe(client)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    message = await asyncio.wait_for(client.receive_json(), 2)
    assert message["event"] == {"type": "resubscribe"}


async def test_assistant_entry_does_not_break_lookup(
    hass, hass_ws_client, satellite, entry
) -> None:
    from tests.settings_nav import install

    result = await install(hass)
    assert result["result"].unique_id == "assistant"  # the first run creates the main entry
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    assert (await subscribe(client))["type"] == "registered"
    assert (await subscribe(client, browser_id="pc-1"))["type"] == "unregistered"


async def test_unregistered_panel_is_told_when_its_display_appears(
    hass, hass_ws_client, satellite
) -> None:
    """After an HA restart the panel may subscribe before the satellite entry is loaded."""
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, DOMAIN, {})
    client = await hass_ws_client(hass)
    assert (await subscribe(client))["type"] == "unregistered"
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    message = await asyncio.wait_for(client.receive_json(), 2)
    assert message["event"] == {"type": "resubscribe"}
    assert (await subscribe(client))["type"] == "registered"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_unregistered_panel_is_told_when_a_device_without_display_appears(
    hass, hass_ws_client, satellite
) -> None:
    """The open setup page lists a device that was added in another browser."""
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, DOMAIN, {})
    client = await hass_ws_client(hass)
    assert (await subscribe(client))["type"] == "unregistered"
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    message = await asyncio.wait_for(client.receive_json(), 2)
    assert message["event"] == {"type": "resubscribe"}


async def test_unsubscribe_after_reload_is_clean(hass, hass_ws_client, satellite, entry) -> None:
    """The panel unsubscribes its old subscription after an options reload (resubscribe)."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "openvoicedisplay/subscribe", "browser_id": "dev-1", "version": VERSION}
    )
    sub_id = (await client.receive_json())["id"]
    await client.receive_json()  # registered
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await asyncio.wait_for(client.receive_json(), 2)  # resubscribe
    await client.send_json_auto_id({"type": "unsubscribe_events", "subscription": sub_id})
    assert (await asyncio.wait_for(client.receive_json(), 2))["success"]


async def test_new_source_tells_panel_to_resubscribe(
    hass, hass_ws_client, satellite, entry
) -> None:
    """sources are computed at subscribe time: a source entity that appears later (module
    switched on) makes the panel subscribe again to get fresh sources."""
    from homeassistant.helpers import entity_registry as er

    client = await hass_ws_client(hass)
    assert (await subscribe(client))["config"]["sources"]["weather"] is None
    weather = er.async_get(hass).async_get_or_create("sensor", DOMAIN, "data_weather")
    await hass.async_block_till_done()
    message = await asyncio.wait_for(client.receive_json(), 2)
    assert message["event"] == {"type": "resubscribe"}
    assert (await subscribe(client))["config"]["sources"]["weather"] == weather.entity_id


async def test_source_entry_setup_tells_panel_to_resubscribe(
    hass, hass_ws_client, satellite, entry
) -> None:
    """A restored (module off) source becomes live when the main entry finishes its setup."""
    from homeassistant.helpers import entity_registry as er

    weather = er.async_get(hass).async_get_or_create("sensor", DOMAIN, "data_weather")
    hass.states.async_set(weather.entity_id, "unavailable", {"restored": True})
    client = await hass_ws_client(hass)
    assert (await subscribe(client))["config"]["sources"]["weather"] is None
    hass.states.async_set(weather.entity_id, "ok", {})  # no registry event for this
    data = MockConfigEntry(domain=DOMAIN, unique_id="assistant", version=2, options={})
    data.add_to_hass(hass)
    assert await hass.config_entries.async_setup(data.entry_id)
    await hass.async_block_till_done()
    message = await asyncio.wait_for(client.receive_json(), 2)
    assert message["event"] == {"type": "resubscribe"}
    assert (await subscribe(client))["config"]["sources"]["weather"] == weather.entity_id
    await hass.config_entries.async_unload(data.entry_id)


async def test_unchanged_sources_do_not_resubscribe(hass, hass_ws_client, satellite, entry) -> None:
    from homeassistant.helpers import entity_registry as er

    client = await hass_ws_client(hass)
    await subscribe(client)
    er.async_get(hass).async_get_or_create("sensor", "other", "x")
    await hass.async_block_till_done()
    entry.runtime_data.display.navigate("weather")
    assert (await client.receive_json())["event"] == {"type": "navigate", "view": "weather"}


async def test_views_change_reaches_a_display_set_up_after_the_main_entry(
    hass, hass_ws_client, satellite
) -> None:
    """HA drops the main entry's own update listener while it reloads, which used to skip a
    listener registered behind it (the display only reloaded when it was set up first)."""
    views = [{"name": "board", "card": {"type": "custom:board-card"}, "module": "/local/board.js"}]
    main = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", version=2, options={"views": views, "language": "en"}
    )
    main.add_to_hass(hass)
    assert await hass.config_entries.async_setup(main.entry_id)
    await hass.async_block_till_done()
    device = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1"},
        version=2,
    )
    device.add_to_hass(hass)
    assert await hass.config_entries.async_setup(device.entry_id)
    await hass.async_block_till_done()
    config = (await subscribe(await hass_ws_client(hass)))["config"]
    assert "board" in [v["name"] for v in config["views"]]
    hass.config_entries.async_update_entry(main, options={**main.options, "views": []})
    await hass.async_block_till_done()
    config = (await subscribe(await hass_ws_client(hass)))["config"]
    assert "board" not in [v["name"] for v in config["views"]]
    await hass.config_entries.async_unload(device.entry_id)


async def test_pairable_lists_devices_without_a_display(
    hass, hass_ws_client, satellite, entry
) -> None:
    other = MockConfigEntry(
        domain=DOMAIN,
        unique_id="dev2",
        title="Kitchen",
        data={CONF_SATELLITE: "assist_satellite.x"},
    )
    other.add_to_hass(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "openvoicedisplay/pairable"})
    result = (await client.receive_json())["result"]
    assert result == [{"entry_id": other.entry_id, "name": "Kitchen"}]  # dev-1 has its display


async def test_pairable_names_follow_a_rename_in_the_device_registry(
    hass, hass_ws_client, satellite, main_entry
) -> None:
    """The entry title is the name at setup; the picker shows the device's current name."""
    device_entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        title="VACA 0a1b2c3d4",
        data={CONF_SATELLITE: satellite.satellite},
    )
    device_entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    registry.async_update_device(satellite.device_id, name="Echo Kitchen")
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "openvoicedisplay/pairable"})
    assert [d["name"] for d in (await client.receive_json())["result"]] == ["Echo Kitchen"]
    registry.async_update_device(satellite.device_id, name_by_user="Study")
    await client.send_json_auto_id({"type": "openvoicedisplay/pairable"})
    assert [d["name"] for d in (await client.receive_json())["result"]] == ["Study"]
    from custom_components.openvoicedisplay.display.setup_page import _device_label

    assert _device_label(hass, device_entry).startswith("Study")
    await client.send_json_auto_id({"type": "openvoicedisplay/settings/entries"})
    assert [d["title"] for d in (await client.receive_json())["result"]["devices"]] == ["Study"]


@pytest.mark.parametrize("by", ["name", "entry_id", "device_id", "satellite"])
async def test_pair_stores_the_browser_id_on_the_device(
    hass, hass_ws_client, satellite, main_entry, by
) -> None:
    new = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        title="Kitchen",
        data={CONF_SATELLITE: satellite.satellite},
    )
    new.add_to_hass(hass)
    dr.async_get(hass).async_update_device(satellite.device_id, name_by_user="Kitchen")
    device = {
        "name": "kitchen",
        "entry_id": new.entry_id,
        "device_id": satellite.device_id,
        "satellite": satellite.satellite,
    }[by]
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "openvoicedisplay/pair", "browser_id": "ovd-1", "device": device}
    )
    assert (await client.receive_json())["success"]
    assert new.options[CONF_BROWSER_ID] == "ovd-1"


async def test_pair_rejects_unknown_device_and_used_browser(
    hass, hass_ws_client, satellite, entry
) -> None:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "openvoicedisplay/pair", "browser_id": "ovd-1", "device": "nope"}
    )
    assert (await client.receive_json())["error"]["code"] == "unknown_device"
    await client.send_json_auto_id(
        {"type": "openvoicedisplay/pair", "browser_id": "dev-1", "device": entry.entry_id}
    )
    assert (await client.receive_json())["success"]  # already its own browser: no change
    other = MockConfigEntry(domain=DOMAIN, unique_id="dev2", title="B", data={CONF_SATELLITE: "x"})
    other.add_to_hass(hass)
    await client.send_json_auto_id(
        {"type": "openvoicedisplay/pair", "browser_id": "dev-1", "device": "B"}
    )
    assert (await client.receive_json())["error"]["code"] == "browser_in_use"


async def test_pair_refuses_a_device_with_another_browser_unless_forced(
    hass, hass_ws_client, satellite, entry
) -> None:
    client = await hass_ws_client(hass)
    msg = {"type": "openvoicedisplay/pair", "browser_id": "ovd-2", "device": entry.entry_id}
    await client.send_json_auto_id(msg)
    assert (await client.receive_json())["error"]["code"] == "device_taken"
    assert entry.options[CONF_BROWSER_ID] == "dev-1"
    await client.send_json_auto_id({**msg, "force": False})
    assert (await client.receive_json())["error"]["code"] == "device_taken"
    await client.send_json_auto_id({**msg, "force": True})
    assert (await client.receive_json())["success"]
    assert entry.options[CONF_BROWSER_ID] == "ovd-2"


async def test_pair_needs_an_admin(hass, hass_ws_client, hass_admin_user, main_entry) -> None:
    hass_admin_user.groups = []
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "openvoicedisplay/pair", "browser_id": "ovd-1", "device": "x"}
    )
    assert (await client.receive_json())["error"]["code"] == "unauthorized"


async def test_device_lists_need_an_admin(
    hass, hass_ws_client, hass_admin_user, main_entry
) -> None:
    hass_admin_user.groups = []
    client = await hass_ws_client(hass)
    for command in ("pairable", "settings/entries"):
        await client.send_json_auto_id({"type": f"openvoicedisplay/{command}"})
        assert (await client.receive_json())["error"]["code"] == "unauthorized", command


async def test_hint_sources_are_in_the_config(hass, hass_ws_client, satellite, entry) -> None:
    from custom_components.openvoicedisplay.hint_sources import register_hint_source

    remove = register_hint_source(hass, "sensor.extra_hints")
    client = await hass_ws_client(hass)
    assert (await subscribe(client))["config"]["sources"]["hints"] == ["sensor.extra_hints"]
    remove()
    client = await hass_ws_client(hass)
    assert (await subscribe(client))["config"]["sources"]["hints"] == []


async def test_panel_config_follows_ha_language_and_pushes_changes(
    hass, hass_ws_client, satellite, entry
) -> None:
    """A household without its own language setting gets HA's language and locale (not the
    browser user's); changing OpenVoiceDisplay's setting or HA's language reaches an open panel."""
    hass.config.language, hass.config.country = "de", "DE"
    client = await hass_ws_client(hass)
    config = (await subscribe(client))["config"]
    assert (config["language"], config["locale"], config["time_format"]) == ("de", "de-DE", "auto")
    main = MockConfigEntry(domain=DOMAIN, unique_id="assistant", version=2, options={})
    main.add_to_hass(hass)
    assert await hass.config_entries.async_setup(main.entry_id)
    await hass.async_block_till_done()
    hass.config_entries.async_update_entry(main, options={"time_format": "12"})
    await hass.async_block_till_done()
    message = await asyncio.wait_for(client.receive_json(), 2)
    assert message["event"] == {"type": "resubscribe"}
    config = (await subscribe(client))["config"]
    assert config["time_format"] == "12"
    await hass.config.async_update(language="en")
    await hass.async_block_till_done()
    message = await asyncio.wait_for(client.receive_json(), 2)
    assert message["event"] == {"type": "resubscribe"}
