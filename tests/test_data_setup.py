"""Data source setup of the main entry."""

from unittest.mock import patch

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import DOMAIN


async def test_several_new_weather_entities_cause_one_reload(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", version=2, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        hass.states.async_set("weather.one", "sunny")
        hass.states.async_set("weather.two", "rainy")
        await hass.async_block_till_done()
    reload.assert_called_once_with(entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)  # a second unsubscribe is safe
