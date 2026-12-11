"""Ringing via alarm switch, sound loop fallback, wake-word threshold."""

from datetime import UTC, datetime, timedelta

import pytest
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.openvoicedisplay.const import (
    ALARM_SOUND_SECONDS,
    ALARM_SOUND_URL,
    CONF_SATELLITE,
    DOMAIN,
    EVENT_RINGING_STOPPED,
)
from custom_components.openvoicedisplay.data import household
from custom_components.openvoicedisplay.timers.engine import ENGINE
from custom_components.openvoicedisplay.timers.models import Kind

T0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)
SENSOR = "sensor.vaca_0a1b2c3d4_timers"


@pytest.fixture
def services(hass: HomeAssistant, satellite):
    """Fake switch/number/media services that also update states like the real device."""
    calls = {
        "on": async_mock_service(hass, "switch", "turn_on"),
        "off": async_mock_service(hass, "switch", "turn_off"),
        "number": async_mock_service(hass, "number", "set_value"),
        "play": async_mock_service(hass, "media_player", "play_media"),
    }

    @callback  # a plain function would run in the executor: calls race for the last write
    def mirror(event):
        data = event.data
        if data["domain"] == "switch" and hass.states.is_state(satellite.alarm, "unavailable"):
            return  # HA skips service calls for unavailable entities
        if data["domain"] == "switch":
            hass.states.async_set(satellite.alarm, "on" if data["service"] == "turn_on" else "off")
        if data["domain"] == "number" and data["service"] == "set_value":
            hass.states.async_set(satellite.threshold, str(float(data["service_data"]["value"])))

    hass.bus.async_listen("call_service", mirror)
    return calls


async def setup_entry(hass, satellite, threshold: float = 4.0, **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options=options,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entry.runtime_data.settings.alarm_wake_threshold = threshold
    household(hass).warning_seconds = 0
    return entry


async def start(hass, satellite, seconds=60, kind="timer") -> str:
    return hass.data[ENGINE].start(satellite.device_id, Kind(kind), seconds=seconds).id


async def advance(hass, freezer, seconds) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def stop(hass, satellite, **data):
    result = await hass.services.async_call(
        DOMAIN,
        "timer_stop",
        {"device_id": satellite.device_id, **data},
        blocking=True,
        return_response=True,
    )
    await hass.async_block_till_done()
    return result


async def test_rings_via_alarm_switch_and_lowers_threshold(
    hass, freezer, satellite, services
) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    assert hass.states.get(satellite.alarm).state == "on"
    assert hass.states.get(satellite.threshold).state == "4.0"

    assert await stop(hass, satellite) == {"count": 1, "alarm": False}
    assert hass.states.get(satellite.alarm).state == "off"
    assert hass.states.get(satellite.threshold).state == "8.0"


async def test_threshold_is_only_lowered(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    hass.states.async_set(satellite.threshold, "3.0")
    await setup_entry(hass, satellite, threshold=4.0)
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    assert hass.states.get(satellite.threshold).state == "3.0"
    await stop(hass, satellite)


async def test_snooze_uses_setting(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    household(hass).snooze_minutes = 7
    await start(hass, satellite, kind="alarm")
    await advance(hass, freezer, 60)
    assert await stop(hass, satellite, snooze=True) == {"count": 1, "alarm": True}
    assert hass.states.get(satellite.alarm).state == "off"
    await advance(hass, freezer, 7 * 60)
    assert hass.states.get(satellite.alarm).state == "on"
    await stop(hass, satellite)


async def test_snooze_extends_a_timer_by_five_minutes(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    household(hass).snooze_minutes = 7
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    assert await stop(hass, satellite, snooze=True) == {"count": 1, "alarm": False}
    (timer,) = hass.states.get(SENSOR).attributes["timers"]
    assert timer["status"] == "running"
    created, expires = (datetime.fromisoformat(timer[k]) for k in ("created", "expires"))
    assert timer["original_expires"] == timer["expires"]
    assert expires - created == timedelta(minutes=5)  # the ring on the clock chip starts full again
    await advance(hass, freezer, 4 * 60)
    assert hass.states.get(satellite.alarm).state == "off"
    await advance(hass, freezer, 60)
    assert hass.states.get(satellite.alarm).state == "on"
    await stop(hass, satellite)


async def test_stop_on_device_ends_timers(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    stopped = async_capture_events(hass, EVENT_RINGING_STOPPED)
    await setup_entry(hass, satellite)
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    hass.states.async_set(satellite.alarm, "off")  # user pressed stop on the Echo
    await hass.async_block_till_done()
    assert hass.states.get(SENSOR).state == "0"
    assert [e.data["source"] for e in stopped] == ["device"]
    assert hass.states.get(satellite.threshold).state == "8.0"


async def test_only_real_on_off_counts_as_device_stop(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    hass.states.async_set(satellite.alarm, "unavailable")
    await hass.async_block_till_done()
    hass.states.async_set(satellite.alarm, "off")  # reconnect after restart
    await hass.async_block_till_done()
    assert hass.states.get(SENSOR).state == "1"
    await stop(hass, satellite)


async def test_sound_continues_while_any_timer_rings(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    first = await start(hass, satellite, seconds=60)
    await start(hass, satellite, seconds=60)
    await advance(hass, freezer, 60)
    assert await stop(hass, satellite, timer_ids=[first]) == {"count": 1, "alarm": False}
    assert hass.states.get(satellite.alarm).state == "on"
    assert (await stop(hass, satellite))["count"] == 1
    assert hass.states.get(satellite.alarm).state == "off"


async def test_sound_loop_without_alarm_switch(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    er.async_get(hass).async_remove(satellite.alarm)
    await setup_entry(hass, satellite, alarm_sound="/local/alarm.mp3")
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    await advance(hass, freezer, 15)
    assert len(services["play"]) == 2
    assert services["play"][0].data["media_content_id"] == "/local/alarm.mp3"
    await stop(hass, satellite)
    await advance(hass, freezer, 30)
    assert len(services["play"]) == 2


async def test_restart_while_ringing_restores_original_threshold(
    hass, freezer, satellite, services
) -> None:
    freezer.move_to(T0)
    entry = await setup_entry(hass, satellite)
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    assert hass.states.get(satellite.threshold).state == "4.0"
    await advance(hass, freezer, 5)  # stores written

    assert await hass.config_entries.async_reload(entry.entry_id)  # like a restart for the ringer
    await hass.async_block_till_done()
    entry.runtime_data.settings.alarm_wake_threshold = 4.0
    assert hass.states.get(satellite.alarm).state == "on"
    await stop(hass, satellite)
    assert hass.states.get(satellite.threshold).state == "8.0"


async def test_rings_again_when_switch_comes_back(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    await start(hass, satellite)
    hass.states.async_set(satellite.alarm, "unavailable")  # Echo offline at expiry
    await advance(hass, freezer, 60)
    assert hass.states.get(satellite.alarm).state == "unavailable"
    hass.states.async_set(satellite.alarm, "off")  # Echo reconnects
    await hass.async_block_till_done()
    assert hass.states.get(satellite.alarm).state == "on"
    assert hass.states.get(SENSOR).state == "1"
    await stop(hass, satellite)


async def test_real_restart_restores_stored_threshold(
    hass, satellite, services, hass_storage
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    hass_storage[f"{DOMAIN}.ringer.{entry.entry_id}"] = {
        "version": 1,
        "key": f"{DOMAIN}.ringer.{entry.entry_id}",
        "data": {"previous_threshold": 8.0},
    }
    hass.states.async_set(satellite.threshold, "unavailable")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(satellite.threshold).state == "unavailable"  # kept for later
    hass.states.async_set(satellite.threshold, "4.0")  # device back with lowered value
    await hass.async_block_till_done()
    assert hass.states.get(satellite.threshold).state == "8.0"


async def test_quick_ring_and_stop_ends_silent(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    await start(hass, satellite)
    freezer.tick(timedelta(seconds=60))
    async_fire_time_changed(hass)  # expiry: start task scheduled, not finished
    await hass.services.async_call(
        DOMAIN, "timer_stop", {"device_id": satellite.device_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(satellite.alarm).state == "off"
    assert hass.states.get(satellite.threshold).state == "8.0"


async def test_failing_switch_still_restores_and_reports(
    hass, freezer, satellite, services
) -> None:
    freezer.move_to(T0)
    stopped = async_capture_events(hass, EVENT_RINGING_STOPPED)
    await setup_entry(hass, satellite)
    await start(hass, satellite)
    await advance(hass, freezer, 60)

    async def broken(call):
        raise HomeAssistantError("device gone")

    hass.services.async_register("switch", "turn_off", broken)
    await stop(hass, satellite)
    assert hass.states.get(satellite.threshold).state == "8.0"
    assert len(stopped) == 1


async def test_setup_survives_missing_switch_service(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    entry = await setup_entry(hass, satellite)  # no switch services registered at all
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    assert entry.state.name == "LOADED"
    await hass.services.async_call(
        DOMAIN, "timer_stop", {"device_id": satellite.device_id}, blocking=True
    )
    await hass.async_block_till_done()


async def test_own_late_off_is_not_a_device_stop(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    await start(hass, satellite, seconds=60)
    second = await start(hass, satellite, seconds=61)
    await advance(hass, freezer, 60)
    await stop(hass, satellite)  # stops the first; our own turn_off
    hass.states.async_set(satellite.alarm, "on")
    await advance(hass, freezer, 1)  # second timer rings
    hass.states.async_set(satellite.alarm, "off")  # late echo of our own turn_off
    await hass.async_block_till_done()
    assert [t["id"] for t in hass.states.get(SENSOR).attributes["timers"]] == [second]
    await stop(hass, satellite)


async def test_ringing_ends_after_timeout(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    stopped = async_capture_events(hass, EVENT_RINGING_STOPPED)
    await setup_entry(hass, satellite)
    household(hass).ring_timeout_minutes = 30
    await start(hass, satellite, kind="alarm")
    await advance(hass, freezer, 60)
    await advance(hass, freezer, 29 * 60)
    assert hass.states.get(satellite.alarm).state == "on"
    await advance(hass, freezer, 60)
    assert hass.states.get(satellite.alarm).state == "off"
    assert hass.states.get(SENSOR).state == "0"
    assert [e.data["source"] for e in stopped] == ["timeout"]


async def test_ring_timeout_zero_rings_until_stopped(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    household(hass).ring_timeout_minutes = 0
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    await advance(hass, freezer, 3 * 3600)
    assert hass.states.get(satellite.alarm).state == "on"
    await stop(hass, satellite)


async def test_built_in_sound_loops_on_the_satellite(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    announced = async_mock_service(hass, "assist_satellite", "announce")
    er.async_get(hass).async_remove(satellite.alarm)
    hass.states.async_set(satellite.satellite, "idle", {"supported_features": 1})
    await setup_entry(hass, satellite)
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    assert [c.data for c in announced] == [
        {"entity_id": satellite.satellite, "media_id": ALARM_SOUND_URL, "preannounce": False}
    ]
    await advance(hass, freezer, 1)
    assert len(announced) == 1
    await advance(hass, freezer, ALARM_SOUND_SECONDS - 1)  # one round of the sound
    assert len(announced) == 2
    hass.states.async_set(satellite.satellite, "listening", {"supported_features": 1})
    await advance(hass, freezer, ALARM_SOUND_SECONDS + 4)  # never cuts off a voice command
    assert len(announced) == 2
    hass.states.async_set(satellite.satellite, "idle", {"supported_features": 1})
    await advance(hass, freezer, 1)
    assert len(announced) == 3
    await stop(hass, satellite)
    await advance(hass, freezer, 10)
    assert len(announced) == 3


async def test_built_in_sound_on_the_player_without_announce(
    hass, freezer, satellite, services
) -> None:
    freezer.move_to(T0)
    er.async_get(hass).async_remove(satellite.alarm)
    await setup_entry(hass, satellite)
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    await advance(hass, freezer, ALARM_SOUND_SECONDS)
    assert [c.data["media_content_id"] for c in services["play"]] == [ALARM_SOUND_URL] * 2


async def test_own_sound_wins_over_the_built_in_one(hass, freezer, satellite, services) -> None:
    freezer.move_to(T0)
    announced = async_mock_service(hass, "assist_satellite", "announce")
    er.async_get(hass).async_remove(satellite.alarm)
    hass.states.async_set(satellite.satellite, "idle", {"supported_features": 1})
    await setup_entry(hass, satellite, alarm_sound="/local/alarm.mp3")
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    assert not announced and services["play"][0].data["media_content_id"] == "/local/alarm.mp3"
