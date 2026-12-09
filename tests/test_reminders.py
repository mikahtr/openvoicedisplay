"""Reminder announcement or openvoicedisplay_reminder_missed."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.openvoicedisplay.const import (
    CONF_SATELLITE,
    DOMAIN,
    EVENT_DISPLAY_ACTIVITY,
    EVENT_REMINDER_MISSED,
    EVENT_SATELLITE,
    EVENT_TIMER_EXPIRED,
)
from custom_components.openvoicedisplay.timers import reminders
from custom_components.openvoicedisplay.timers.engine import ENGINE
from custom_components.openvoicedisplay.timers.models import Kind, Timer


@pytest.fixture(autouse=True)
def no_settle():
    """Idle counts at once unless a test sets SETTLE."""
    with patch("custom_components.openvoicedisplay.timers.reminders.SETTLE", 0):
        yield


async def setup(
    hass: HomeAssistant, satellite, announce_reminders: bool = True, **options
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options=options,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    entry.runtime_data.settings.announce_reminders = announce_reminders
    await hass.async_block_till_done()
    return entry


def announces(hass: HomeAssistant) -> list[ServiceCall]:
    calls: list[ServiceCall] = []

    async def handler(call: ServiceCall) -> None:
        calls.append(call)

    hass.services.async_register("assist_satellite", "announce", handler)
    return calls


async def expire(hass, satellite, name="Milch", kind="reminder", device_id=None, wait=True) -> None:
    """A reminder of the satellite fires as in the engine; anything else only as an event."""
    engine = hass.data[ENGINE]
    if kind == "reminder" and device_id is None:
        engine._expire(engine.start(satellite.device_id, Kind.REMINDER, seconds=60, name=name))
    else:
        hass.bus.async_fire(
            EVENT_TIMER_EXPIRED,
            {"timer_id": "t1", "device_id": device_id, "kind": kind, "name": name},
        )
    await settle(hass, wait)


async def settle(hass: HomeAssistant, wait: bool) -> None:
    """Let the announcement task pass its idle check (wait=False: the satellite is busy)."""
    await hass.async_block_till_done(wait_background_tasks=wait)
    await asyncio.sleep(0)
    await hass.async_block_till_done(wait_background_tasks=wait)


async def test_announces_german(hass, satellite) -> None:
    hass.config.language = "de"
    calls = announces(hass)
    missed = async_capture_events(hass, EVENT_REMINDER_MISSED)
    await setup(hass, satellite)
    await expire(hass, satellite)
    assert len(calls) == 1 and not missed
    assert calls[0].data == {
        "entity_id": [satellite.satellite],
        "message": "Du wolltest an Folgendes denken: Milch.",
        "preannounce": True,
    }


async def test_without_name_and_english(hass, satellite) -> None:
    calls = announces(hass)
    await setup(hass, satellite)
    hass.config.language = "de"
    await expire(hass, satellite, name="  ")
    hass.config.language = "en"
    await expire(hass, satellite, name="milk")
    await expire(hass, satellite, name="")
    assert [c.data["message"] for c in calls] == [
        "Hier ist deine Erinnerung.",  # german-ok
        "You wanted to remember: milk.",
        "Here is your reminder.",
    ]


async def test_chime(hass, satellite) -> None:
    calls = announces(hass)
    await setup(hass, satellite, reminder_chime="/local/ding.mp3")
    await expire(hass, satellite)
    assert calls[0].data["preannounce_media_id"] == "/local/ding.mp3"


async def test_other_kinds_and_devices_ignored(hass, satellite) -> None:
    calls = announces(hass)
    missed = async_capture_events(hass, EVENT_REMINDER_MISSED)
    await setup(hass, satellite)
    await expire(hass, satellite, kind="timer", device_id=satellite.device_id)
    await expire(hass, satellite, device_id="other")
    assert not calls and not missed


async def test_presence(hass, satellite) -> None:
    hass.config.language = "de"
    calls = announces(hass)
    missed = async_capture_events(hass, EVENT_REMINDER_MISSED)
    hass.states.async_set("person.alex", "not_home")
    await setup(hass, satellite, presence_entity="person.alex")
    await expire(hass, satellite)
    assert not calls and len(missed) == 1
    assert missed[0].data == {
        "device_id": satellite.device_id,
        "timer_id": missed[0].data["timer_id"],
        "name": "Milch",
        "text": "Du wolltest an Folgendes denken: Milch.",
    }
    hass.states.async_set("person.alex", "home")
    await expire(hass, satellite)
    assert len(calls) == 1


async def test_quiet_means_missed(hass, satellite) -> None:
    calls = announces(hass)
    missed = async_capture_events(hass, EVENT_REMINDER_MISSED)
    hass.states.async_set("binary_sensor.call", "on")
    await setup(hass, satellite, busy_entities=["binary_sensor.call"])
    await expire(hass, satellite)
    assert not calls and len(missed) == 1


async def test_option_off_means_missed(hass, satellite) -> None:
    calls = announces(hass)
    missed = async_capture_events(hass, EVENT_REMINDER_MISSED)
    await setup(hass, satellite, announce_reminders=False)
    await expire(hass, satellite)
    assert not calls and len(missed) == 1


async def test_no_satellite_state_means_missed(hass, satellite) -> None:
    calls = announces(hass)
    missed = async_capture_events(hass, EVENT_REMINDER_MISSED)
    await setup(hass, satellite)
    hass.states.async_remove(satellite.satellite)
    await expire(hass, satellite)
    assert not calls and len(missed) == 1


async def test_waits_for_idle(hass, satellite) -> None:
    calls = announces(hass)
    await setup(hass, satellite)
    hass.states.async_set(satellite.satellite, "responding")
    await expire(hass, satellite, wait=False)
    assert not calls
    hass.states.async_set(satellite.satellite, "idle")
    await settle(hass, True)
    assert len(calls) == 1


async def test_busy_too_long_means_missed(hass, satellite) -> None:
    calls = announces(hass)
    missed = async_capture_events(hass, EVENT_REMINDER_MISSED)
    with patch("custom_components.openvoicedisplay.timers.reminders.IDLE_TIMEOUT", 0.01):
        await setup(hass, satellite)
        hass.states.async_set(satellite.satellite, "listening")
        await expire(hass, satellite, wait=False)
        await asyncio.sleep(0.05)
        await hass.async_block_till_done()
    assert not calls and len(missed) == 1


async def test_waits_until_a_conversation_is_over(hass, satellite) -> None:
    """17.10. 21:30: the reminder fired during a conversation; idle came for a moment before the
    follow-up question, the announcement went in there and was lost, and the follow-up "ok, thanks"
    confirmed it."""
    calls = announces(hass)
    with patch("custom_components.openvoicedisplay.timers.reminders.SETTLE", 0.05):
        await setup(hass, satellite)
        hass.states.async_set(satellite.satellite, "responding")
        await expire(hass, satellite, wait=False)
        hass.states.async_set(satellite.satellite, "idle")
        hass.states.async_set(satellite.satellite, "listening")  # follow-up right away
        await asyncio.sleep(0.1)
        assert not calls
        assert reminders.confirm_heard(hass, satellite.device_id) == 0
        hass.states.async_set(satellite.satellite, "idle")
        await asyncio.sleep(0.1)
        await hass.async_block_till_done()
    assert len(calls) == 1


async def test_not_announced_when_the_assistant_mentioned_it(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    calls = announces(hass)
    await setup(hass, satellite)
    hass.states.async_set(satellite.satellite, "processing")
    timer = await fire_reminder(hass, freezer, satellite, wait=False)
    hass.data[ENGINE].mark(timer.id, mentioned=True)  # the next answer named it
    hass.states.async_set(satellite.satellite, "idle")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not calls and pending(hass, satellite) == ["Milch"]


# --- pending until confirmed --------------------------------------------------------------------

T0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)


async def tick(hass, freezer, seconds: float, wait=True) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await settle(hass, wait)


async def fire_reminder(hass, freezer, satellite, name="Milch", wait=True) -> Timer:
    timer = hass.data[ENGINE].start(satellite.device_id, Kind.REMINDER, seconds=60, name=name)
    await tick(hass, freezer, 60, wait)
    return timer


def pending(hass, satellite) -> list[str]:
    return [t.name for t in hass.data[ENGINE].pending(satellite.device_id)]


async def signal(hass, satellite, event: str, kind: str) -> None:
    hass.bus.async_fire(event, {"device_id": satellite.device_id, "kind": kind})
    await hass.async_block_till_done()


async def test_announced_once_then_pending(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    calls = announces(hass)
    hass.states.async_set("person.alex", "home")
    await setup(hass, satellite, presence_entity="person.alex")
    timer = await fire_reminder(hass, freezer, satellite)
    assert len(calls) == 1 and timer.announced == T0 + timedelta(seconds=60)
    # neither wake word nor touch confirm it, and nothing announces it again
    await signal(hass, satellite, EVENT_SATELLITE, "listening")
    await signal(hass, satellite, EVENT_SATELLITE, "finished")
    await signal(hass, satellite, EVENT_DISPLAY_ACTIVITY, "touch")
    await tick(hass, freezer, 300)
    await signal(hass, satellite, EVENT_DISPLAY_ACTIVITY, "touch")
    hass.states.async_set("person.alex", "not_home")
    hass.states.async_set("person.alex", "home")
    await hass.async_block_till_done()
    assert len(calls) == 1 and pending(hass, satellite) == ["Milch"]


async def test_absent_means_missed_and_pending(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    calls = announces(hass)
    missed = async_capture_events(hass, EVENT_REMINDER_MISSED)
    hass.states.async_set("person.alex", "not_home")
    await setup(hass, satellite, presence_entity="person.alex")
    timer = await fire_reminder(hass, freezer, satellite)
    assert missed[0].data["timer_id"] == timer.id and timer.announced is None
    hass.states.async_set("person.alex", "home")
    await hass.async_block_till_done()
    assert not calls and pending(hass, satellite) == ["Milch"]
    assert reminders.confirm_heard(hass, satellite.device_id) == 0  # never announced


async def test_confirm_heard_only_within_window(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    announces(hass)
    await setup(hass, satellite)
    await fire_reminder(hass, freezer, satellite, "Milch")
    await tick(hass, freezer, 89)
    assert reminders.confirm_heard(hass, satellite.device_id) == 1
    assert pending(hass, satellite) == []
    await fire_reminder(hass, freezer, satellite, "Brot")
    await tick(hass, freezer, 91)
    assert reminders.confirm_heard(hass, satellite.device_id) == 0
    assert reminders.confirm_heard(hass, "other") == 0
    assert pending(hass, satellite) == ["Brot"]


async def test_window_counts_from_the_end_of_the_announcement(hass, freezer, satellite) -> None:
    freezer.move_to(T0)

    async def slow(call: ServiceCall) -> None:
        freezer.tick(timedelta(seconds=30))  # the announcement takes 30 s

    hass.services.async_register("assist_satellite", "announce", slow)
    await setup(hass, satellite)
    await fire_reminder(hass, freezer, satellite)
    await tick(hass, freezer, 80)  # 110 s after the start, 80 s after the end
    assert reminders.confirm_heard(hass, satellite.device_id) == 1


async def test_concurrent_reminders_are_announced_one_after_the_other(
    hass, freezer, satellite
) -> None:
    freezer.move_to(T0)
    asks = []
    busy = False

    async def handler(call: ServiceCall) -> None:
        nonlocal busy
        if busy:
            raise HomeAssistantError("busy")
        busy = True
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        busy = False
        asks.append(call)

    hass.services.async_register("assist_satellite", "announce", handler)
    await setup(hass, satellite)
    for name in ("Milch", "Brot"):
        hass.data[ENGINE].start(satellite.device_id, Kind.REMINDER, seconds=60, name=name)
    await tick(hass, freezer, 60)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(asks) == 2
    assert all(t.announced is not None for t in hass.data[ENGINE].pending(satellite.device_id))


async def test_failed_announcement_clears_the_mark(hass, freezer, satellite, caplog) -> None:
    freezer.move_to(T0)

    async def broken(call: ServiceCall) -> None:
        raise HomeAssistantError("busy")

    hass.services.async_register("assist_satellite", "announce", broken)
    await setup(hass, satellite)
    timer = await fire_reminder(hass, freezer, satellite)
    assert timer.announced is None and pending(hass, satellite) == ["Milch"]
    assert "announce" in caplog.text.lower()
    assert reminders.confirm_heard(hass, satellite.device_id) == 0


async def test_chip_stays_ten_minutes_after_the_announcement(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    announced = announces(hass)
    asks = async_mock_service(hass, "assist_satellite", "start_conversation")
    hass.states.async_set(satellite.satellite, "idle", {"supported_features": 3})
    await setup(hass, satellite)
    timer = await fire_reminder(hass, freezer, satellite)
    assert len(announced) == 1 and not asks  # announced, never asked "heard?"
    assert timer.mentioned  # the assistant need not repeat it
    await tick(hass, freezer, 599)
    assert pending(hass, satellite) == ["Milch"]
    await tick(hass, freezer, 2)
    assert pending(hass, satellite) == []


async def test_not_announced_stays_a_day(hass, freezer, satellite) -> None:
    freezer.move_to(T0)
    hass.states.async_set("person.alex", "not_home")
    await setup(hass, satellite, presence_entity="person.alex")
    timer = await fire_reminder(hass, freezer, satellite)
    assert timer.drop_at is None
    await tick(hass, freezer, 23 * 3600)
    assert pending(hass, satellite) == ["Milch"]
    await tick(hass, freezer, 3600 + 61)
    assert pending(hass, satellite) == []


def test_drop_time_survives_storage() -> None:
    timer = Timer("a", "d", Kind.REMINDER, "x", T0, T0, T0, drop_at=T0 + timedelta(minutes=10))
    assert Timer.from_dict(timer.as_dict()).drop_at == T0 + timedelta(minutes=10)
    timer.drop_at = None
    assert Timer.from_dict(timer.as_dict()).drop_at is None
