"""Availability rule of entity.py: the quiet sensors follow the linked satellite,
openvoicedisplay's own
state (timers, settings) stays available; loss and recovery are logged once each."""

import logging

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import CONF_SATELLITE, DOMAIN

FOLLOWS = (("binary_sensor", "quiet"), ("sensor", "quiet_reason"))
STAYS = (("sensor", "timers"), ("switch", "announce_reminders"), ("event", "events"))


async def setup(hass: HomeAssistant, satellite) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def states(hass: HomeAssistant, satellite, keys: tuple[tuple[str, str], ...]) -> list[str]:
    registry = er.async_get(hass)
    ids = [registry.async_get_entity_id(p, DOMAIN, f"{satellite.device_id}_{k}") for p, k in keys]
    return [hass.states.get(str(e)).state for e in ids]


async def test_quiet_sensors_follow_the_satellite(hass, satellite, caplog) -> None:
    await setup(hass, satellite)
    assert STATE_UNAVAILABLE not in states(hass, satellite, FOLLOWS + STAYS)
    caplog.set_level(logging.INFO, logger="custom_components.openvoicedisplay.entity")

    for _ in range(2):  # a second unavailable state logs nothing new
        hass.states.async_set(satellite.satellite, STATE_UNAVAILABLE)
        await hass.async_block_till_done()
    assert states(hass, satellite, FOLLOWS) == [STATE_UNAVAILABLE] * 2
    assert STATE_UNAVAILABLE not in states(hass, satellite, STAYS)
    assert caplog.text.count("is unavailable") == 1

    hass.states.async_set(satellite.satellite, "idle")
    hass.states.async_set(satellite.satellite, "listening")
    await hass.async_block_till_done()
    assert states(hass, satellite, FOLLOWS) == ["off", "none"]
    assert caplog.text.count("is available again") == 1


async def test_missing_satellite_counts_as_unavailable(hass, satellite, caplog) -> None:
    hass.states.async_remove(satellite.satellite)
    caplog.set_level(logging.INFO, logger="custom_components.openvoicedisplay.entity")
    await setup(hass, satellite)
    assert states(hass, satellite, FOLLOWS) == [STATE_UNAVAILABLE] * 2
    assert STATE_UNAVAILABLE not in states(hass, satellite, STAYS)
    hass.states.async_set(satellite.satellite, "idle")  # appears late (HA start): no log
    await hass.async_block_till_done()
    assert states(hass, satellite, FOLLOWS) == ["off", "none"]
    # the entity's own log only: caplog.text also holds asyncio's slow-callback warnings under load,
    # which name this test
    assert not [r for r in caplog.records if r.name == "custom_components.openvoicedisplay.entity"]


async def test_unload_stops_watching(hass, satellite) -> None:
    entry = await setup(hass, satellite)
    watch = entry.runtime_data.satellite
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_set(satellite.satellite, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert watch.available  # nothing listens any more


def test_every_platform_sets_parallel_updates() -> None:
    import importlib

    platforms = ("binary_sensor", "event", "image", "number", "select", "sensor", "stt", "switch")
    for platform in platforms:
        module = importlib.import_module(f"custom_components.openvoicedisplay.{platform}")
        assert module.PARALLEL_UPDATES == 0, platform


async def test_deleting_the_satellite_entity_at_runtime_degrades_without_errors(
    hass, satellite
) -> None:
    entry = await setup(hass, satellite)
    hass.states.async_remove(satellite.satellite)
    er.async_get(hass).async_remove(satellite.satellite)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert states(hass, satellite, FOLLOWS) == [STATE_UNAVAILABLE] * 2
    assert STATE_UNAVAILABLE not in states(hass, satellite, STAYS)
