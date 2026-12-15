"""Removing an entry deletes the data it leaves in HA's storage."""

from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay import store
from custom_components.openvoicedisplay.const import ASSISTANT_ID, CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.timers.engine import ENGINE


@pytest.fixture
def stores(hass_storage, monkeypatch):
    monkeypatch.setattr(store, "stored_keys", lambda hass: list(hass_storage))
    return hass_storage


def add(hass: HomeAssistant, unique_id: str) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=unique_id)
    entry.add_to_hass(hass)
    return entry


async def test_each_removal_takes_its_own_data(hass: HomeAssistant, stores) -> None:
    assistant, one, two = add(hass, ASSISTANT_ID), add(hass, "sat1"), add(hass, "sat2")
    for key in (
        "openvoicedisplay.memory.assistant",
        "openvoicedisplay.costs",
        "openvoicedisplay.timers",
        f"openvoicedisplay.night.{one.entry_id}",
        f"openvoicedisplay.ringer.{two.entry_id}",
        "othercomponent.store",
    ):
        stores[key] = {"version": 1, "data": {}}

    await hass.config_entries.async_remove(one.entry_id)
    assert f"openvoicedisplay.night.{one.entry_id}" not in stores
    assert "openvoicedisplay.memory.assistant" in stores

    await hass.config_entries.async_remove(assistant.entry_id)
    assert set(stores) == {
        "openvoicedisplay.timers",
        f"openvoicedisplay.ringer.{two.entry_id}",
        "othercomponent.store",
    }

    await hass.config_entries.async_remove(two.entry_id)
    assert set(stores) == {"othercomponent.store"}


async def test_the_last_removal_drops_a_pending_timer_save(
    hass: HomeAssistant, stores, satellite
) -> None:
    """Only the engine's own store can cancel its delayed save, which would write the file again."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    with patch.object(hass.data[ENGINE]._store, "async_remove") as removed:
        await hass.config_entries.async_remove(entry.entry_id)
    removed.assert_awaited_once()
