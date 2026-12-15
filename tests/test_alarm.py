"""Alarm view and hold while a timer warns or rings, normal view after."""

from datetime import UTC, datetime, timedelta

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.openvoicedisplay.const import (
    CONF_ALARM_RETURN,
    CONF_ALARM_VIEW,
    CONF_BROWSER_ID,
    CONF_SATELLITE,
    CONF_VIEWS,
    DOMAIN,
    EVENT_RINGING_STOPPED,
    EVENT_TIMER_EXPIRED,
    EVENT_TIMER_WARNING,
)
from custom_components.openvoicedisplay.data import household
from custom_components.openvoicedisplay.timers.engine import ENGINE
from custom_components.openvoicedisplay.timers.ha_timers import HA_TIMERS, HaTimer
from custom_components.openvoicedisplay.timers.models import Kind

T0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)
VIEWS = [
    {"name": n, "card": {"type": f"custom:{n}"}} for n in ("clock", "info", "alarm", "alarm_view")
]


async def setup(
    hass, satellite, views=VIEWS, display=True, announce_reminders=True, **options
) -> MockConfigEntry:
    opts = {CONF_BROWSER_ID: "dev-1"} if display else {}
    MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        version=2,
        options={CONF_VIEWS: views},
    ).add_to_hass(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={**opts, **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    entry.runtime_data.settings.announce_reminders = announce_reminders
    await hass.async_block_till_done()
    household(hass).warning_seconds = 0
    return entry


def state(entry) -> tuple[str, str]:
    display = entry.runtime_data.display
    return display.mode.value, display.view


async def fire(hass, event, satellite, **data) -> None:
    hass.bus.async_fire(event, {"device_id": satellite.device_id, **data})
    await hass.async_block_till_done()


async def advance(hass, freezer, seconds) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def start(hass, satellite, seconds=60, kind="timer") -> str:
    result = await hass.services.async_call(
        DOMAIN,
        "timer_start",
        {"device_id": satellite.device_id, "seconds": seconds, "kind": kind},
        blocking=True,
        return_response=True,
    )
    return result["id"]


async def timer_stop(hass, satellite, **data) -> dict:
    result = await hass.services.async_call(
        DOMAIN,
        "timer_stop",
        {"device_id": satellite.device_id, **data},
        blocking=True,
        return_response=True,
    )
    await hass.async_block_till_done()
    return result


@pytest.mark.parametrize("event", [EVENT_TIMER_WARNING, EVENT_TIMER_EXPIRED])
@pytest.mark.parametrize("kind", ["timer", "alarm"])
async def test_warning_and_expired_show_alarm_and_hold(hass, satellite, event, kind) -> None:
    entry = await setup(hass, satellite)
    await fire(hass, event, satellite, kind=kind, timer_id="x", name="")
    assert state(entry) == ("hold", "alarm")


async def test_reminder_is_ignored(hass, satellite) -> None:
    entry = await setup(hass, satellite, announce_reminders=False)  # reminders module: not here
    await fire(hass, EVENT_TIMER_EXPIRED, satellite, kind="reminder", timer_id="x", name="Milch")
    assert state(entry) == ("normal", "clock")


async def test_other_device_is_ignored(hass, satellite) -> None:
    entry = await setup(hass, satellite)
    hass.bus.async_fire(EVENT_TIMER_EXPIRED, {"device_id": "other", "kind": "timer"})
    await hass.async_block_till_done()
    assert state(entry) == ("normal", "clock")


async def test_configured_view(hass, satellite) -> None:
    entry = await setup(hass, satellite, **{CONF_ALARM_VIEW: "alarm_view"})
    await fire(hass, EVENT_TIMER_EXPIRED, satellite, kind="timer")
    assert state(entry) == ("hold", "alarm_view")


async def test_unknown_view_is_skipped_but_holds(hass, satellite) -> None:
    entry = await setup(hass, satellite, **{CONF_ALARM_VIEW: "not_a_view"})
    await fire(hass, EVENT_TIMER_EXPIRED, satellite, kind="timer")
    assert state(entry) == ("hold", "clock")


@pytest.mark.parametrize("source", ["device", "timeout"])
async def test_device_or_timeout_stop_returns_after_10_s(hass, freezer, satellite, source) -> None:
    freezer.move_to(T0)
    entry = await setup(hass, satellite)
    await fire(hass, EVENT_TIMER_EXPIRED, satellite, kind="timer")
    await fire(hass, EVENT_RINGING_STOPPED, satellite, source=source)
    await advance(hass, freezer, 9)
    assert state(entry) == ("hold", "alarm")
    await advance(hass, freezer, 1)
    assert state(entry) == ("normal", "clock")


async def test_service_stop_event_does_not_return(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    entry = await setup(hass, satellite)
    await fire(hass, EVENT_TIMER_EXPIRED, satellite, kind="timer")
    await fire(hass, EVENT_RINGING_STOPPED, satellite, source="service")
    await advance(hass, freezer, 30)
    assert state(entry) == ("hold", "alarm")


async def test_configured_return_seconds(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    entry = await setup(hass, satellite, **{CONF_ALARM_RETURN: 3})
    await fire(hass, EVENT_TIMER_EXPIRED, satellite, kind="timer")
    await fire(hass, EVENT_RINGING_STOPPED, satellite, source="device")
    await advance(hass, freezer, 3)
    assert state(entry) == ("normal", "clock")


async def test_new_ring_cancels_pending_return(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    entry = await setup(hass, satellite)
    await fire(hass, EVENT_TIMER_EXPIRED, satellite, kind="timer")
    await fire(hass, EVENT_RINGING_STOPPED, satellite, source="device")
    await advance(hass, freezer, 5)
    await fire(hass, EVENT_TIMER_WARNING, satellite, kind="alarm")
    await advance(hass, freezer, 10)
    assert state(entry) == ("hold", "alarm")


async def test_timer_stop_returns_to_normal_at_once(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    entry = await setup(hass, satellite)
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    assert state(entry) == ("hold", "alarm")
    assert await timer_stop(hass, satellite) == {"count": 1, "alarm": False}
    assert state(entry) == ("normal", "clock")


async def test_timer_stop_return_after(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    entry = await setup(hass, satellite)
    await start(hass, satellite, kind="alarm")
    await advance(hass, freezer, 60)
    assert await timer_stop(hass, satellite, return_after=10) == {"count": 1, "alarm": True}
    await advance(hass, freezer, 9)
    assert state(entry) == ("hold", "alarm")
    await advance(hass, freezer, 1)
    assert state(entry) == ("normal", "clock")


async def test_timer_stop_snooze_returns_too(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    entry = await setup(hass, satellite)
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    assert (await timer_stop(hass, satellite, snooze=True))["count"] == 1
    assert state(entry) == ("normal", "clock")


async def test_timer_stop_with_nothing_ringing_keeps_mode(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    entry = await setup(hass, satellite)
    await fire(hass, EVENT_TIMER_WARNING, satellite, kind="timer")
    assert await timer_stop(hass, satellite) == {"count": 0, "alarm": False}
    assert state(entry) == ("hold", "alarm")


async def test_new_ring_cancels_timer_stop_return(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    entry = await setup(hass, satellite)
    await start(hass, satellite)
    await start(hass, satellite, seconds=65)
    await advance(hass, freezer, 60)
    await timer_stop(hass, satellite, return_after=10)
    await advance(hass, freezer, 5)  # second one rings
    await advance(hass, freezer, 10)
    assert state(entry) == ("hold", "alarm")


async def test_device_without_display(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    entry = await setup(hass, satellite, display=False)
    await start(hass, satellite)
    await advance(hass, freezer, 60)
    assert await timer_stop(hass, satellite, return_after=5) == {"count": 1, "alarm": False}
    await advance(hass, freezer, 5)
    assert entry.runtime_data.display is None


async def test_unload_cancels_pending_return(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    entry = await setup(hass, satellite)
    await fire(hass, EVENT_TIMER_EXPIRED, satellite, kind="timer")
    await fire(hass, EVENT_RINGING_STOPPED, satellite, source="device")
    display = entry.runtime_data.display
    assert await hass.config_entries.async_unload(entry.entry_id)
    await advance(hass, freezer, 10)
    assert display.mode.value == "hold"


async def warned_ha_timer(hass, satellite) -> MockConfigEntry:
    """A timer of Home Assistant, just after its warning."""
    entry = await setup(hass, satellite)
    end = dt_util.utcnow() + timedelta(seconds=60)
    timer = HaTimer("ha-1", satellite.device_id, "", (0, 1, 0), True, end, 60)
    hass.data[HA_TIMERS]._set({timer.id: timer})
    await fire(hass, EVENT_TIMER_WARNING, satellite, kind="timer", timer_id=timer.id, name="")
    return entry


async def test_a_warned_timer_that_ends_elsewhere_frees_the_display(
    hass, freezer, satellite
) -> None:
    """The satellite rings by itself, or the timer is cancelled shortly before its end."""
    entry = await warned_ha_timer(hass, satellite)
    await advance(hass, freezer, 5)
    assert state(entry) == ("hold", "alarm")
    hass.data[HA_TIMERS]._set({})
    await advance(hass, freezer, 5)
    assert state(entry) == ("normal", "clock")


async def test_a_warned_timer_that_rings_here_keeps_the_display(hass, freezer, satellite) -> None:
    entry = await warned_ha_timer(hass, satellite)
    hass.data[HA_TIMERS]._set({})
    hass.data[ENGINE].ring(satellite.device_id, "", 60, "ha", "ha-1")
    await advance(hass, freezer, 5)
    assert state(entry) == ("hold", "alarm")


async def test_an_alarm_cancelled_after_its_warning_frees_the_display(
    hass, freezer, satellite
) -> None:
    entry = await setup(hass, satellite)
    household(hass).warning_seconds = 10
    timer = hass.data[ENGINE].start(satellite.device_id, Kind.ALARM, seconds=60)
    await advance(hass, freezer, 51)
    assert state(entry) == ("hold", "alarm")
    hass.data[ENGINE].cancel(timer.id)
    await advance(hass, freezer, 5)
    assert state(entry) == ("normal", "clock")
