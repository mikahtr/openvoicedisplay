"""Unload hygiene: entries leave no objects of their own in hass.data. Domain-wide state
(timer engine, version, last device) stays."""

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.assistant.modules import running
from custom_components.openvoicedisplay.const import CONF_BROWSER_ID, CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.data import assistant_data
from custom_components.openvoicedisplay.display.alarm import ALARMS


async def test_unload_leaves_no_entry_objects(hass: HomeAssistant, satellite) -> None:
    hass.states.async_set("calendar.familie", "off")
    entries = [
        MockConfigEntry(
            domain=DOMAIN,
            unique_id="assistant",
            version=2,
            options={
                "memory": True,
                "music": True,
                "web_search": True,
            },
        ),
        MockConfigEntry(
            domain=DOMAIN,
            unique_id=satellite.device_id,
            data={CONF_SATELLITE: satellite.satellite},
            options={CONF_BROWSER_ID: "dev-1"},
        ),
    ]
    for entry in entries:
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    data = assistant_data(hass)
    assert data and data.brake and data.command_history and data.calendar_sensor
    assert running(hass, "memory") and running(hass, "music")
    assert hass.data[ALARMS]
    for entry in entries:
        assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert assistant_data(hass) is None
    assert not any(hasattr(entry, "runtime_data") for entry in entries)
    assert not running(hass, "memory") and not running(hass, "music")
    assert hass.data[ALARMS] == {}


async def test_failed_assistant_setup_leaves_no_live_data(hass: HomeAssistant, monkeypatch) -> None:
    """HA keeps the runtime_data of a failed setup; nothing may read it then."""
    from custom_components.openvoicedisplay.assistant import setup as assistant_setup

    async def broken(*_args) -> None:
        raise RuntimeError("broken")

    monkeypatch.setattr(assistant_setup, "async_start_modules", broken)
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", version=2)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert hasattr(entry, "runtime_data")
    assert assistant_data(hass) is None
