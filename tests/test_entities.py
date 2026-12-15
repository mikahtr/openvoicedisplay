"""Entities live on the satellite device and reflect timers/settings."""

from datetime import UTC, datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache_with_extra_data,
)

from custom_components.openvoicedisplay.const import CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.data import household
from custom_components.openvoicedisplay.timers.engine import ENGINE
from custom_components.openvoicedisplay.timers.models import Kind

T0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)
SENSOR = "sensor.vaca_0a1b2c3d4_timers"
SNOOZE = "number.openvoicedisplay_snooze_duration"
WARNING = "number.openvoicedisplay_timer_warning"
THRESHOLD = "number.vaca_0a1b2c3d4_wake_word_threshold_while_ringing"
RING = "number.openvoicedisplay_ringing_duration"
EXTEND = "number.openvoicedisplay_extend_timer_by"
RETURN = "number.openvoicedisplay_return_delay"


async def setup_entry(hass: HomeAssistant, satellite) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_entities_on_device_linked_to_satellite(hass: HomeAssistant, satellite) -> None:
    await setup_entry(hass, satellite)
    entities, devices = er.async_get(hass), dr.async_get(hass)
    device_ids = {entities.async_get(e).device_id for e in (SENSOR, THRESHOLD)}
    assert len(device_ids) == 1
    device = devices.async_get(device_ids.pop())
    assert device.via_device_id == satellite.device_id
    assert device.name == "VACA 0a1b2c3d4"
    assert hass.states.get(SENSOR).attributes["device_id"] == satellite.device_id


async def test_household_numbers_live_on_the_central_device(
    hass: HomeAssistant, satellite, main_entry
) -> None:
    await setup_entry(hass, satellite)
    entities, devices = er.async_get(hass), dr.async_get(hass)
    for entity_id in (SNOOZE, WARNING, RING, EXTEND, RETURN):
        entry = entities.async_get(entity_id)
        assert entry.entity_category == "config"
        assert devices.async_get(entry.device_id).name == "OpenVoiceDisplay"
    assert entities.async_get(THRESHOLD).device_id != entities.async_get(SNOOZE).device_id
    for key in ("snooze_minutes", "warning_seconds", "ring_timeout_minutes", "extend_minutes"):
        assert (
            entities.async_get_entity_id("number", DOMAIN, f"{satellite.device_id}_{key}") is None
        )


async def test_sensor_follows_timers(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, satellite
) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    assert hass.states.get(SENSOR).state == "0"
    result = await hass.services.async_call(
        DOMAIN,
        "timer_start",
        {"device_id": satellite.device_id, "seconds": 60, "name": "Ei"},
        blocking=True,
        return_response=True,
    )
    await hass.async_block_till_done()
    state = hass.states.get(SENSOR)
    assert state.state == "1"
    assert state.attributes["timers"][0]["id"] == result["id"]
    assert state.attributes["ringing"] is False
    await hass.services.async_call(
        DOMAIN, "timer_cancel", {"timer_id": result["id"]}, blocking=True
    )


async def test_number_sets_setting(hass: HomeAssistant, satellite, main_entry) -> None:
    await setup_entry(hass, satellite)
    await hass.services.async_call(
        "number", "set_value", {"entity_id": SNOOZE, "value": 5}, blocking=True
    )
    assert household(hass).snooze_minutes == 5
    assert hass.states.get(SNOOZE).state == "5"


async def test_number_restored(hass: HomeAssistant, satellite) -> None:
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(THRESHOLD, "4.0"),
                {
                    "native_value": 4.0,
                    "native_min_value": 0,
                    "native_max_value": 10,
                    "native_step": 0.1,
                    "native_unit_of_measurement": None,
                },
            )
        ],
    )
    entry = await setup_entry(hass, satellite)
    assert entry.runtime_data.settings.alarm_wake_threshold == 4.0


async def test_ring_timeout_default_10(hass: HomeAssistant, satellite, main_entry) -> None:
    await setup_entry(hass, satellite)
    assert household(hass).ring_timeout_minutes == 10
    assert hass.states.get(RING).state == "10"


async def test_ring_timeout_keeps_the_stored_value(hass: HomeAssistant) -> None:
    """An install that ran with the former default of 30 minutes keeps it (restored value wins)."""
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(RING, "30"),
                {
                    "native_value": 30,
                    "native_min_value": 0,
                    "native_max_value": 120,
                    "native_step": 1,
                    "native_unit_of_measurement": "min",
                },
            )
        ],
    )
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert household(hass).ring_timeout_minutes == 30


async def test_display_numbers_only_with_browser_id(hass: HomeAssistant, satellite) -> None:
    await setup_entry(hass, satellite)
    assert hass.states.get("number.vaca_0a1b2c3d4_return_delay") is None


async def test_display_numbers(hass: HomeAssistant, satellite, main_entry) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={"browser_id": "dev-1"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(RETURN).state == "15"
    assert hass.states.get("number.vaca_0a1b2c3d4_night_brightness").state == "3"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_sensor_does_not_count_pending_reminders(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, satellite
) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    hass.data[ENGINE].start(satellite.device_id, Kind.REMINDER, seconds=60, name="Milch")
    freezer.tick(timedelta(seconds=60))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.data[ENGINE].pending(satellite.device_id)
    assert hass.states.get(SENSOR).state == "0"


def test_timer_names_are_not_recorded() -> None:
    from custom_components.openvoicedisplay.event import OpenVoiceDisplayEvent
    from custom_components.openvoicedisplay.sensor import TimersSensor, _NextSensor

    assert OpenVoiceDisplayEvent._unrecorded_attributes == frozenset({"name"})
    assert TimersSensor._unrecorded_attributes == frozenset({"timers"})
    assert _NextSensor._unrecorded_attributes == frozenset({"name"})
