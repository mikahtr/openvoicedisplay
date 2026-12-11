"""Quiet state per device."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import CONF_BROWSER_ID, CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.display.controller import Mode


async def setup(hass: HomeAssistant, satellite, **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options=options,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def quiet(hass: HomeAssistant, satellite):
    entity_id = er.async_get(hass).async_get_entity_id(
        "binary_sensor", DOMAIN, f"{satellite.device_id}_quiet"
    )
    assert entity_id
    return hass.states.get(entity_id)


def source(hass: HomeAssistant):
    return next(iter(hass.config_entries.async_entries("vaca")))


def add_dnd(hass: HomeAssistant, satellite, state: str = "off") -> str:
    entry = er.async_get(hass).async_get_or_create(
        "switch",
        "vaca",
        "SAT1-dnd",
        device_id=satellite.device_id,
        config_entry=source(hass),
        suggested_object_id="vaca_0a1b2c3d4_do_not_disturb",
        translation_key="do_not_disturb",
    )
    hass.states.async_set(entry.entity_id, state)
    return entry.entity_id


def put_in_area(hass: HomeAssistant, satellite) -> str:
    area = ar.async_get(hass).async_create("Wohnzimmer")
    dr.async_get(hass).async_update_device(satellite.device_id, area_id=area.id)
    return area.id


async def test_quiet_off_by_default(hass, satellite) -> None:
    await setup(hass, satellite)
    state = quiet(hass, satellite)
    assert state.state == "off" and state.attributes["reasons"] == []


async def test_dnd(hass, satellite) -> None:
    dnd = add_dnd(hass, satellite)
    await setup(hass, satellite)
    assert quiet(hass, satellite).state == "off"
    hass.states.async_set(dnd, "on")
    await hass.async_block_till_done()
    state = quiet(hass, satellite)
    assert state.state == "on" and state.attributes["reasons"] == ["dnd"]


async def test_night(hass, satellite) -> None:
    entry = await setup(hass, satellite, **{CONF_BROWSER_ID: "b1"})
    assert quiet(hass, satellite).state == "off"
    entry.runtime_data.display.set_mode(Mode.NIGHT)
    await hass.async_block_till_done()
    assert quiet(hass, satellite).attributes["reasons"] == ["night"]
    entry.runtime_data.display.set_mode(Mode.HOLD)
    await hass.async_block_till_done()
    assert quiet(hass, satellite).state == "off"


async def test_music_in_area(hass, satellite) -> None:
    area_id = put_in_area(hass, satellite)
    registry = er.async_get(hass)
    other = registry.async_get_or_create("media_player", "x", "p1", suggested_object_id="other")
    registry.async_update_entity(other.entity_id, area_id=area_id)
    hass.states.async_set(other.entity_id, "idle")
    await setup(hass, satellite)
    assert quiet(hass, satellite).state == "off"
    hass.states.async_set(other.entity_id, "playing")
    await hass.async_block_till_done()
    assert quiet(hass, satellite).attributes["reasons"] == ["music"]


async def test_music_via_device_area_without_own_area(hass, satellite) -> None:
    area_id = put_in_area(hass, satellite)
    other_dev = dr.async_get(hass).async_get_or_create(
        config_entry_id=source(hass).entry_id, identifiers={("vaca", "OTHER")}
    )
    dr.async_get(hass).async_update_device(other_dev.id, area_id=area_id)
    other = er.async_get(hass).async_get_or_create(
        "media_player",
        "x",
        "p2",
        device_id=other_dev.id,
        config_entry=source(hass),
        suggested_object_id="tv",
    )
    hass.states.async_set(other.entity_id, "playing")
    await setup(hass, satellite)
    assert quiet(hass, satellite).attributes["reasons"] == ["music"]


async def test_music_via_device_area_without_satellite_entity(hass, satellite) -> None:
    area_id = put_in_area(hass, satellite)
    other = er.async_get(hass).async_get_or_create(
        "media_player", "x", "p4", suggested_object_id="o"
    )
    er.async_get(hass).async_update_entity(other.entity_id, area_id=area_id)
    hass.states.async_set(other.entity_id, "playing")
    er.async_get(hass).async_remove(
        satellite.satellite
    )  # only the openvoicedisplay device has the area
    await setup(hass, satellite)
    assert quiet(hass, satellite).attributes["reasons"] == ["music"]


async def test_own_player_and_other_area_do_not_count(hass, satellite) -> None:
    area_id = put_in_area(hass, satellite)
    registry = er.async_get(hass)
    # HA 2026.10: only entities with a name of their own may have an area of their own
    registry.async_update_entity(satellite.media, area_id=area_id, name="Own player")
    elsewhere = registry.async_get_or_create("media_player", "x", "p3", suggested_object_id="el")
    registry.async_update_entity(
        elsewhere.entity_id, area_id=ar.async_get(hass).async_create("Kitchen").id
    )
    hass.states.async_set(satellite.media, "playing")
    hass.states.async_set(elsewhere.entity_id, "playing")
    await setup(hass, satellite)
    assert quiet(hass, satellite).state == "off"


async def test_no_area_means_no_music_reason(hass, satellite) -> None:
    other = er.async_get(hass).async_get_or_create(
        "media_player", "x", "p4", suggested_object_id="o4"
    )
    hass.states.async_set(other.entity_id, "playing")
    await setup(hass, satellite)
    assert quiet(hass, satellite).state == "off"


async def test_busy_entities(hass, satellite) -> None:
    hass.states.async_set("binary_sensor.call", "off")
    await setup(hass, satellite, busy_entities=["binary_sensor.call"])
    assert quiet(hass, satellite).state == "off"
    hass.states.async_set("binary_sensor.call", "on")
    await hass.async_block_till_done()
    assert quiet(hass, satellite).attributes["reasons"] == ["busy"]


async def test_reasons_order_and_combination(hass, satellite) -> None:
    add_dnd(hass, satellite, "on")
    hass.states.async_set("binary_sensor.call", "on")
    entry = await setup(
        hass, satellite, busy_entities=["binary_sensor.call"], **{CONF_BROWSER_ID: "b1"}
    )
    entry.runtime_data.display.set_mode(Mode.NIGHT)
    await hass.async_block_till_done()
    assert quiet(hass, satellite).attributes["reasons"] == ["night", "dnd", "busy"]
