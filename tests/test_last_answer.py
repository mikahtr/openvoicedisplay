"""sensor.openvoicedisplay_last_answer: off by default, shows the latest answer and its
satellite."""

from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import CONF_SATELLITE, DOMAIN, SIGNAL_ANSWER

SENSOR = "sensor.openvoicedisplay_last_answer"


async def enable_and_reload(hass, entry) -> None:
    er.async_get(hass).async_update_entity(SENSOR, disabled_by=None)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


async def test_shows_answer_and_satellite_of_the_asking_device(hass, main_entry, satellite) -> None:
    display = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    display.add_to_hass(hass)
    assert await hass.config_entries.async_setup(display.entry_id)
    await hass.async_block_till_done()
    await enable_and_reload(hass, main_entry)
    assert hass.states.get(SENSOR).state == "unknown"
    assert hass.states.get(SENSOR).attributes["satellite"] == ""

    async_dispatcher_send(
        hass, SIGNAL_ANSWER, {"answer": "Twelve.", "device_id": satellite.device_id}
    )
    await hass.async_block_till_done()
    state = hass.states.get(SENSOR)
    assert state.state == "Twelve."
    assert state.attributes["satellite"] == str(display.runtime_data.links.satellite)
    assert state.attributes["satellite"] == satellite.satellite


async def test_unknown_device_has_no_satellite_and_long_answer_is_cut(hass, main_entry) -> None:
    await enable_and_reload(hass, main_entry)
    async_dispatcher_send(hass, SIGNAL_ANSWER, {"answer": "x" * 400, "device_id": None})
    await hass.async_block_till_done()
    state = hass.states.get(SENSOR)
    assert state.state == "x" * 255
    assert state.attributes["satellite"] == ""
