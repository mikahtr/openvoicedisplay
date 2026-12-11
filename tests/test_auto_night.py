"""Automatic night mode: night check and daylight rule."""

from datetime import datetime, timedelta

import pytest
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.openvoicedisplay.const import (
    CONF_BROWSER_ID,
    CONF_LIGHT_SENSOR,
    CONF_SATELLITE,
    CONF_VIEWS,
    DOMAIN,
)
from custom_components.openvoicedisplay.display import auto_night
from custom_components.openvoicedisplay.display.controller import Mode

VIEWS = [{"name": n, "card": {"type": f"custom:{n}"}} for n in ("clock", "info")]
LUX = "sensor.lux"


def local(hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 10, 15, hour, minute, second, tzinfo=dt_util.get_default_time_zone())


@pytest.fixture
def room(hass, satellite):
    """Satellite device in area `wohnzimmer` with one light of its own (off)."""
    area = ar.async_get(hass).async_create("Wohnzimmer")
    dr.async_get(hass).async_update_device(satellite.device_id, area_id=area.id)
    lamp = er.async_get(hass).async_get_or_create(
        "light", "test", "lamp1", suggested_object_id="decke"
    )
    er.async_get(hass).async_update_entity(lamp.entity_id, area_id=area.id)
    hass.states.async_set(lamp.entity_id, "off")
    hass.states.async_set(LUX, "1")
    return area.id


async def setup(
    hass, satellite, freezer, *, at: datetime | None = None, night_auto: bool = True, **options
):
    freezer.move_to(at or local(23))
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={
            CONF_BROWSER_ID: "dev-1",
            CONF_VIEWS: VIEWS,
            CONF_LIGHT_SENSOR: LUX,
            **options,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    entry.runtime_data.settings.night_auto = night_auto
    await hass.async_block_till_done()
    return entry


async def tick(hass, freezer, when: datetime) -> None:
    freezer.move_to(when)
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()


def mode(entry) -> Mode:
    return entry.runtime_data.display.mode


async def test_night_on_in_the_dark(hass, satellite, room, freezer) -> None:
    entry = await setup(hass, satellite, freezer, at=local(22, 59, 30))
    assert mode(entry) is Mode.NORMAL
    await tick(hass, freezer, local(23))
    assert mode(entry) is Mode.NIGHT


@pytest.mark.parametrize(
    ("hour", "minute", "night"),
    [(21, 59, False), (22, 0, True), (0, 30, True), (5, 59, True), (6, 0, False), (12, 0, False)],
)
async def test_window_across_midnight(hass, satellite, room, freezer, hour, minute, night) -> None:
    entry = await setup(hass, satellite, freezer, at=local(hour, minute) - timedelta(seconds=30))
    await tick(hass, freezer, local(hour, minute))
    assert (mode(entry) is Mode.NIGHT) is night


@pytest.mark.parametrize(
    ("lux", "night"),
    [
        ("0", True),
        ("2.5", True),
        ("2.6", False),
        ("-0.1", False),
        ("unavailable", True),
        ("unknown", True),
    ],
)
async def test_lux_bounds(hass, satellite, room, freezer, lux, night) -> None:
    hass.states.async_set(LUX, lux)
    entry = await setup(hass, satellite, freezer, at=local(22, 59, 30))
    await tick(hass, freezer, local(23))
    assert (mode(entry) is Mode.NIGHT) is night


async def test_configured_window_and_lux(hass, satellite, room, freezer) -> None:
    hass.states.async_set(LUX, "4")
    entry = await setup(
        hass, satellite, freezer, at=local(20, 0, 30), night_start="20:00:00", night_lux=4
    )
    await tick(hass, freezer, local(20, 1))
    assert mode(entry) is Mode.NIGHT


async def test_no_area_or_no_lights(hass, satellite, freezer) -> None:
    hass.states.async_set(LUX, "1")
    entry = await setup(hass, satellite, freezer, at=local(22, 59, 30))
    await tick(hass, freezer, local(23))
    assert mode(entry) is Mode.NORMAL  # no area
    area = ar.async_get(hass).async_create("Flur")
    dr.async_get(hass).async_update_device(satellite.device_id, area_id=area.id)
    await tick(hass, freezer, local(23, 1))
    assert mode(entry) is Mode.NORMAL  # area without lights


async def test_light_on_blocks_night_and_ends_it(hass, satellite, room, freezer) -> None:
    hass.states.async_set("light.decke", "on")
    entry = await setup(hass, satellite, freezer, at=local(22, 59, 30))
    await tick(hass, freezer, local(23))
    assert mode(entry) is Mode.NORMAL
    hass.states.async_set("light.decke", "off")
    await tick(hass, freezer, local(23, 1))
    assert mode(entry) is Mode.NIGHT
    hass.states.async_set("light.decke", "on")
    await tick(hass, freezer, local(23, 2))
    assert mode(entry) is Mode.NORMAL


async def test_light_on_ends_night_at_any_time(hass, satellite, room, freezer) -> None:
    hass.states.async_set("light.decke", "on")
    hass.states.async_set(LUX, "500")
    entry = await setup(hass, satellite, freezer, at=local(12, 0, 30))
    entry.runtime_data.display.set_mode(Mode.NIGHT)
    await tick(hass, freezer, local(12, 1))
    assert mode(entry) is Mode.NORMAL


async def test_not_from_hold(hass, satellite, room, freezer) -> None:
    entry = await setup(hass, satellite, freezer, at=local(22, 59, 30))
    entry.runtime_data.display.set_mode(Mode.HOLD)
    await tick(hass, freezer, local(23))
    assert mode(entry) is Mode.HOLD
    hass.states.async_set("light.decke", "on")
    await tick(hass, freezer, local(23, 1))
    assert mode(entry) is Mode.HOLD


async def test_area_semantics(hass, satellite, room, freezer) -> None:
    """Like area_id()/area_entities(): device lights without own area count, lights of a device
    in the area that have another area do not, the satellite entity's own area wins."""
    ents, devs = er.async_get(hass), dr.async_get(hass)
    source = MockConfigEntry(domain="test")
    source.add_to_hass(hass)
    lamp_dev = devs.async_get_or_create(config_entry_id=source.entry_id, identifiers={("t", "L")})
    devs.async_update_device(lamp_dev.id, area_id=room)
    on_device = ents.async_get_or_create(
        "light", "test", "dev1", device_id=lamp_dev.id, suggested_object_id="stehlampe"
    )
    elsewhere = ents.async_get_or_create(
        "light", "test", "dev2", device_id=lamp_dev.id, suggested_object_id="kueche"
    )
    other = ar.async_get(hass).async_create("Kitchen")
    # HA 2026.10: only entities with a name of their own may have an area of their own
    ents.async_update_entity(elsewhere.entity_id, area_id=other.id, name="Kitchen light")
    hass.states.async_set(on_device.entity_id, "on")
    hass.states.async_set(elsewhere.entity_id, "off")
    entry = await setup(hass, satellite, freezer, at=local(22, 59, 30))
    await tick(hass, freezer, local(23))
    assert mode(entry) is Mode.NORMAL  # device light in the room is on
    hass.states.async_set(on_device.entity_id, "off")
    hass.states.async_set(elsewhere.entity_id, "on")
    await tick(hass, freezer, local(23, 1))
    assert mode(entry) is Mode.NIGHT  # the kitchen light does not count
    entry.runtime_data.display.set_mode(Mode.NORMAL)
    ents.async_update_entity(
        satellite.satellite, area_id=other.id, name="Satellite"
    )  # satellite entity in kitchen
    await tick(hass, freezer, local(23, 2))
    assert mode(entry) is Mode.NORMAL  # kitchen light on


async def test_daylight_ends_night_after_five_minutes(hass, satellite, room, freezer) -> None:
    entry = await setup(hass, satellite, freezer, at=local(5, 0, 30))
    await tick(hass, freezer, local(5, 1))
    assert mode(entry) is Mode.NIGHT
    hass.states.async_set(LUX, "6")
    await tick(hass, freezer, local(5, 5, 59))
    assert mode(entry) is Mode.NIGHT
    hass.states.async_set(LUX, "7")  # still above: does not restart the 5 minutes
    await tick(hass, freezer, local(5, 6, 1))
    assert mode(entry) is Mode.NORMAL


async def test_dim_winter_day_ends_night(hass, satellite, room, freezer) -> None:
    """A bedroom on a winter day measures 3-5 lx on a speaker display; that is day already."""
    entry = await setup(hass, satellite, freezer, at=local(5, 0, 30))
    await tick(hass, freezer, local(5, 1))
    assert mode(entry) is Mode.NIGHT
    hass.states.async_set(LUX, "3")
    await tick(hass, freezer, local(5, 6, 1))
    assert mode(entry) is Mode.NORMAL


async def test_daylight_cancelled_by_drop(hass, satellite, room, freezer) -> None:
    entry = await setup(hass, satellite, freezer, at=local(5, 0, 30))
    await tick(hass, freezer, local(5, 1))
    hass.states.async_set(LUX, "6")
    await tick(hass, freezer, local(5, 3))
    hass.states.async_set(LUX, "2")  # not above the day limit
    await tick(hass, freezer, local(5, 4))
    hass.states.async_set(LUX, "6")  # crossing again: new 5 minutes
    await tick(hass, freezer, local(5, 8, 30))
    assert mode(entry) is Mode.NIGHT
    await tick(hass, freezer, local(5, 9, 1))
    assert mode(entry) is Mode.NORMAL


async def test_daylight_needs_a_crossing(hass, satellite, room, freezer) -> None:
    hass.states.async_set(LUX, "6")  # already above at setup: not armed
    entry = await setup(hass, satellite, freezer, at=local(5, 0, 30))
    entry.runtime_data.display.set_mode(Mode.NIGHT)
    hass.states.async_set(LUX, "8")
    await tick(hass, freezer, local(5, 10))
    assert mode(entry) is Mode.NIGHT
    hass.states.async_set(LUX, "unavailable")  # arms
    hass.states.async_set(LUX, "8")
    await tick(hass, freezer, local(5, 15, 30))
    assert mode(entry) is Mode.NORMAL


async def test_daylight_only_in_night(hass, satellite, room, freezer) -> None:
    hass.states.async_set("light.decke", "on")
    entry = await setup(hass, satellite, freezer, at=local(5, 0, 30))
    entry.runtime_data.display.set_mode(Mode.HOLD)
    hass.states.async_set(LUX, "6")
    await tick(hass, freezer, local(5, 6))
    assert mode(entry) is Mode.HOLD


async def test_off_by_default_and_without_display(hass, satellite, room, freezer) -> None:
    entry = await setup(hass, satellite, freezer, at=local(22, 59, 30), night_auto=False)
    await tick(hass, freezer, local(23))
    assert mode(entry) is Mode.NORMAL
    await hass.config_entries.async_unload(entry.entry_id)
    headless = await setup(hass, satellite, freezer, at=local(23, 0, 30), browser_id="")
    assert headless.runtime_data.display is None
    assert await auto_night.async_setup(hass, headless) is None


async def test_unload_stops_checks(hass, satellite, room, freezer) -> None:
    entry = await setup(hass, satellite, freezer, at=local(22, 59, 30))
    display = entry.runtime_data.display
    await hass.config_entries.async_unload(entry.entry_id)
    await tick(hass, freezer, local(23))
    assert display.mode is Mode.NORMAL


async def test_the_switch_is_read_when_acting(hass, satellite, room, freezer) -> None:
    entry = await setup(hass, satellite, freezer, at=local(22, 59, 30), night_auto=False)
    switch = "switch.vaca_0a1b2c3d4_automatic_night_mode"
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    await tick(hass, freezer, local(23))
    assert mode(entry) is Mode.NIGHT
