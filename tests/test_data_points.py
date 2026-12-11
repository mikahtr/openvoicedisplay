"""Data points per device: event entity, next alarm/timer, timer status, view, quiet reason."""

from datetime import UTC, datetime, timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.openvoicedisplay.const import (
    CONF_BROWSER_ID,
    CONF_SATELLITE,
    CONF_VIEWS,
    DOMAIN,
    EVENT_REMINDER_MISSED,
    EVENT_RINGING_STOPPED,
    EVENT_TIMER_EXPIRED,
    EVENT_TIMER_SNOOZED,
    EVENT_TIMER_WARNING,
)
from custom_components.openvoicedisplay.data import household
from custom_components.openvoicedisplay.display.controller import Mode
from custom_components.openvoicedisplay.timers.engine import ENGINE
from custom_components.openvoicedisplay.timers.models import Kind

T0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)
P = "vaca_0a1b2c3d4"
EVENT = f"event.{P}_openvoicedisplay_events"
NEXT_ALARM = f"sensor.{P}_next_alarm"
NEXT_TIMER = f"sensor.{P}_next_timer_ends"
STATUS = f"sensor.{P}_timer_status"
VIEW = f"sensor.{P}_current_view"
REASON = f"sensor.{P}_quiet_reason"
VIEWS = [{"name": n, "card": {"type": f"custom:{n}"}} for n in ("clock", "info")]


async def setup_entry(hass, satellite, display=False):
    options = {CONF_BROWSER_ID: "dev-1", CONF_VIEWS: VIEWS} if display else {}
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options=options,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    household(hass).warning_seconds = 0
    return entry


async def start(hass, satellite, kind, seconds, name=""):
    return hass.data[ENGINE].start(satellite.device_id, Kind(kind), seconds=seconds, name=name).id


async def advance(hass, freezer: FrozenDateTimeFactory, seconds: float) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


@pytest.fixture(autouse=True)
def device_services(hass: HomeAssistant):
    async_mock_service(hass, "switch", "turn_on")
    async_mock_service(hass, "switch", "turn_off")


def last_event(hass: HomeAssistant):
    state = hass.states.get(EVENT)
    return state.attributes["event_type"], state.attributes


async def test_event_types_are_translated_and_declared(hass, satellite) -> None:
    await setup_entry(hass, satellite)
    assert hass.states.get(EVENT).attributes["event_types"] == [
        "timer_finished",
        "timer_warning",
        "alarm_ringing",
        "alarm_stopped",
        "alarm_snoozed",
        "reminder_due",
        "reminder_missed",
    ]
    assert er.async_get(hass).async_get(EVENT).translation_key == "events"


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("timer", "timer_finished"), ("alarm", "alarm_ringing"), ("reminder", "reminder_due")],
)
async def test_event_when_something_ends(hass, satellite, freezer, kind, expected) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    timer_id = await start(hass, satellite, kind, 5, "Eggs")
    await advance(hass, freezer, 6)
    event_type, attributes = last_event(hass)
    assert event_type == expected
    assert (attributes["kind"], attributes["name"], attributes["id"]) == (kind, "Eggs", timer_id)


async def test_event_warning_snooze_stop_and_missed(hass, satellite) -> None:
    await setup_entry(hass, satellite)
    device = satellite.device_id
    hass.bus.async_fire(EVENT_TIMER_WARNING, {"device_id": device, "kind": "timer", "name": "x"})
    await hass.async_block_till_done()
    assert last_event(hass)[0] == "timer_warning"
    hass.bus.async_fire(EVENT_TIMER_SNOOZED, {"device_id": device, "kind": "alarm", "name": ""})
    await hass.async_block_till_done()
    assert last_event(hass)[0] == "alarm_snoozed"
    hass.bus.async_fire(EVENT_TIMER_EXPIRED, {"device_id": device, "kind": "timer", "name": ""})
    await hass.async_block_till_done()
    hass.bus.async_fire(EVENT_RINGING_STOPPED, {"device_id": device, "source": "x", "alarm": True})
    await hass.async_block_till_done()
    assert last_event(hass)[0] == "alarm_stopped"
    hass.bus.async_fire(EVENT_REMINDER_MISSED, {"device_id": device, "name": "Milk"})
    await hass.async_block_till_done()
    assert last_event(hass)[0] == "reminder_missed"
    assert last_event(hass)[1]["name"] == "Milk"


async def test_event_ignores_other_devices_and_timer_stops(hass, satellite) -> None:
    await setup_entry(hass, satellite)
    hass.bus.async_fire(EVENT_TIMER_EXPIRED, {"device_id": "other", "kind": "timer"})
    hass.bus.async_fire(
        EVENT_RINGING_STOPPED, {"device_id": satellite.device_id, "source": "x", "alarm": False}
    )
    await hass.async_block_till_done()
    assert hass.states.get(EVENT).state == "unknown"


async def test_ringer_marks_alarm_in_the_stopped_event(hass, satellite, freezer) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    await start(hass, satellite, "alarm", 5)
    await advance(hass, freezer, 6)
    await hass.services.async_call(
        DOMAIN,
        "timer_stop",
        {"device_id": satellite.device_id},
        blocking=True,
        return_response=True,
    )
    await hass.async_block_till_done()
    assert last_event(hass)[0] == "alarm_stopped"


async def test_next_alarm_and_timer_are_timestamps(hass, satellite, freezer) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    assert hass.states.get(NEXT_ALARM).state == "unknown"
    assert hass.states.get(NEXT_TIMER).state == "unknown"
    await start(hass, satellite, "alarm", 3600, "Morning")
    await start(hass, satellite, "alarm", 7200)
    await start(hass, satellite, "timer", 60, "Eggs")
    await start(hass, satellite, "reminder", 10)
    alarm, timer = hass.states.get(NEXT_ALARM), hass.states.get(NEXT_TIMER)
    assert alarm.state == (T0 + timedelta(hours=1)).isoformat()
    assert alarm.attributes["device_class"] == "timestamp"
    assert alarm.attributes["name"] == "Morning"
    assert timer.state == (T0 + timedelta(minutes=1)).isoformat()
    assert timer.attributes["name"] == "Eggs"


async def test_timer_status_idle_running_ringing(hass, satellite, freezer) -> None:
    freezer.move_to(T0)
    await setup_entry(hass, satellite)
    assert hass.states.get(STATUS).state == "idle"
    assert hass.states.get(STATUS).attributes["options"] == ["idle", "running", "ringing"]
    await start(hass, satellite, "alarm", 3600)
    assert hass.states.get(STATUS).state == "idle"  # an alarm for later is not a running timer
    await start(hass, satellite, "timer", 5)
    assert hass.states.get(STATUS).state == "running"
    await advance(hass, freezer, 6)
    assert hass.states.get(STATUS).state == "ringing"
    await hass.services.async_call(
        DOMAIN,
        "timer_stop",
        {"device_id": satellite.device_id},
        blocking=True,
        return_response=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == "idle"


async def test_current_view_follows_the_display(hass, satellite) -> None:
    entry = await setup_entry(hass, satellite, display=True)
    assert hass.states.get(VIEW).state == "clock"
    entry.runtime_data.display.navigate("info")
    await hass.async_block_till_done()
    assert hass.states.get(VIEW).state == "info"


async def test_no_view_sensor_without_a_display(hass, satellite) -> None:
    await setup_entry(hass, satellite)
    assert hass.states.get(VIEW) is None


async def test_quiet_reason_enum_and_quiet_is_a_normal_entity(hass, satellite) -> None:
    entry = await setup_entry(hass, satellite, display=True)
    assert hass.states.get(REASON).state == "none"
    assert hass.states.get(REASON).attributes["options"] == [
        "none",
        "night",
        "do_not_disturb",
        "music",
        "busy",
    ]
    entry.runtime_data.display.set_mode(Mode.NIGHT)
    await hass.async_block_till_done()
    assert hass.states.get(REASON).state == "night"
    quiet = er.async_get(hass).async_get(f"binary_sensor.{P}_quiet")
    assert quiet.entity_category is None


async def test_alarm_snooze_emits_only_alarm_snoozed(hass, satellite, freezer) -> None:
    freezer.move_to(T0)
    entry = await setup_entry(hass, satellite)
    await start(hass, satellite, "alarm", 5)
    await advance(hass, freezer, 6)
    seen = []
    hass.bus.async_listen(EVENT_RINGING_STOPPED, lambda e: seen.append(e.data))
    entry.runtime_data.ringer.stop_ringing(None, snooze=True)
    await hass.async_block_till_done()
    assert last_event(hass)[0] == "alarm_snoozed"
    assert seen and seen[0]["alarm"] is False
