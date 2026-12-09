"""Integration loads."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component

from custom_components.openvoicedisplay.const import DOMAIN


async def test_setup_component(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, DOMAIN, {})


async def test_main_entry_sets_up_the_data_sources(hass: HomeAssistant) -> None:
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    hass.states.async_set("weather.home", "sunny")
    options = {"weather_entity": "weather.home"}
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", version=2, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    for key in ("weather", "calendar"):
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"data_{key}")
        assert entity_id == f"sensor.openvoicedisplay_{key}"
        assert registry.async_get(entity_id).config_entry_id == entry.entry_id
    await hass.services.async_call(DOMAIN, "refresh_calendar", {}, blocking=True)
    assert await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(ServiceValidationError) as err:  # the service stays, it says why it fails
        await hass.services.async_call(DOMAIN, "refresh_calendar", {}, blocking=True)
    assert err.value.translation_key == "assistant_not_loaded"


async def test_derived_weather_is_picked_up_when_it_appears_later(hass: HomeAssistant) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", version=2, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.openvoicedisplay_weather") is None
    hass.states.async_set("weather.home", "sunny")  # the weather integration loads late
    await hass.async_block_till_done()
    assert hass.states.get("sensor.openvoicedisplay_weather") is not None
    assert not entry.options.get("weather_entity")  # still derived, not stored
