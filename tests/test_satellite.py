"""Satellite activity events and the last used satellite."""

import pytest
from homeassistant.core import State
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    mock_restore_cache,
)

from custom_components.openvoicedisplay.const import (
    CONF_BROWSER_ID,
    CONF_SATELLITE,
    DOMAIN,
    EVENT_SATELLITE,
)
from custom_components.openvoicedisplay.satellite import LAST_DEVICE_KEY

SENSOR = "sensor.openvoicedisplay_last_satellite"


def test_key_name() -> None:
    assert LAST_DEVICE_KEY == "openvoicedisplay_last_device"


async def add_device(hass, satellite, *, display: bool):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1"} if display else {},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def add_assistant(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def set_state(hass, entity_id, state) -> None:
    hass.states.async_set(entity_id, state)
    await hass.async_block_till_done()


@pytest.mark.parametrize("display", [True, False])
async def test_events_per_transition(hass, satellite, display) -> None:
    await add_device(hass, satellite, display=display)
    events = async_capture_events(hass, EVENT_SATELLITE)
    sat, dev = satellite.satellite, satellite.device_id
    for state in ("listening", "processing", "responding", "idle", "listening", "idle"):
        await set_state(hass, sat, state)
    assert [(e.data["kind"], e.data["device_id"]) for e in events] == [
        ("listening", dev),
        ("processing", dev),
        ("responding", dev),
        ("finished", dev),
        ("listening", dev),
        ("dropped", dev),  # wake word without a command
    ]
    # idle -> responding -> idle (e.g. announce) counts as finished too; attribute changes do not
    await set_state(hass, sat, "responding")
    await set_state(hass, sat, "idle")
    assert events[-1].data["kind"] == "finished" and len(events) == 8
    hass.states.async_set(sat, "idle", {"x": 1})
    await hass.async_block_till_done()
    assert len(events) == 8
    # a satellite that drops out mid-turn ends the turn
    await set_state(hass, sat, "listening")
    await set_state(hass, sat, "unavailable")
    assert [e.data["kind"] for e in events[-2:]] == ["listening", "unavailable"]


async def test_listening_attribute_change_is_not_a_new_listening(hass, satellite) -> None:
    await add_device(hass, satellite, display=False)
    events = async_capture_events(hass, EVENT_SATELLITE)
    await set_state(hass, satellite.satellite, "listening")
    hass.states.async_set(satellite.satellite, "listening", {"a": 1})
    await hass.async_block_till_done()
    assert len(events) == 1


async def test_last_device_in_hass_data(hass, satellite) -> None:
    await add_device(hass, satellite, display=False)
    assert LAST_DEVICE_KEY not in hass.data
    await set_state(hass, satellite.satellite, "listening")
    assert hass.data[LAST_DEVICE_KEY] == satellite.device_id


async def test_sensor_follows_listening(hass, satellite) -> None:
    await add_device(hass, satellite, display=True)
    await add_assistant(hass)
    area = ar.async_get(hass).async_create("Schlafzimmer")
    dr.async_get(hass).async_update_device(satellite.device_id, area_id=area.id)
    await set_state(hass, satellite.satellite, "listening")
    state = hass.states.get(SENSOR)
    assert state.state == satellite.device_id
    assert state.attributes["satellite"] == satellite.satellite
    assert state.attributes["area_id"] == area.id
    assert state.attributes["since"]


async def test_fallback_is_first_device_with_display(hass, satellite) -> None:
    # a display-less device registered first must not be chosen
    await add_device(hass, satellite, display=True)
    await add_assistant(hass)
    state = hass.states.get(SENSOR)
    assert state.state == satellite.device_id
    assert state.attributes["satellite"] == satellite.satellite
    assert not state.attributes.get("since")


async def test_no_display_device_no_fallback(hass, satellite) -> None:
    await add_device(hass, satellite, display=False)
    await add_assistant(hass)
    assert hass.states.get(SENSOR).state == ""


async def test_restore_after_restart(hass, satellite) -> None:
    other = dr.async_get(hass).async_get_or_create(
        config_entry_id=hass.config_entries.async_entries("vaca")[0].entry_id,
        identifiers={("vaca", "SAT2")},
        name="VACA 2",
    )
    mock_restore_cache(
        hass,
        [
            State(
                SENSOR,
                other.id,
                {
                    "satellite": "assist_satellite.vaca_2",
                    "area_id": "kueche",
                    "since": "2026-10-15T08:00:00+00:00",
                },
            )
        ],
    )
    await add_device(hass, satellite, display=True)
    await add_assistant(hass)
    state = hass.states.get(SENSOR)
    assert state.state == other.id
    assert state.attributes["area_id"] == "kueche"
    assert state.attributes["since"] == "2026-10-15T08:00:00+00:00"
    assert hass.data[LAST_DEVICE_KEY] == other.id


async def test_restored_unknown_device_falls_back(hass, satellite) -> None:
    mock_restore_cache(hass, [State(SENSOR, "gone-device")])
    await add_device(hass, satellite, display=True)
    await add_assistant(hass)
    assert hass.states.get(SENSOR).state == satellite.device_id


async def test_unload_stops_events(hass, satellite) -> None:
    entry = await add_device(hass, satellite, display=False)
    events = async_capture_events(hass, EVENT_SATELLITE)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await set_state(hass, satellite.satellite, "listening")
    assert not events
