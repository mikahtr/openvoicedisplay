"""Timer engine: scheduling, expiry, snooze, persistence."""

from datetime import UTC, datetime, timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import (
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.openvoicedisplay.const import EVENT_TIMER_EXPIRED, EVENT_TIMER_WARNING
from custom_components.openvoicedisplay.timers.engine import (
    MAX_SECONDS,
    MAX_TIMERS_PER_DEVICE,
    TimerEngine,
)
from custom_components.openvoicedisplay.timers.models import Kind, Status

T0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)


@pytest.fixture
async def make_engine(hass: HomeAssistant):
    """Create engines; shut them all down after the test (no lingering timers)."""
    engines: list[TimerEngine] = []

    async def make(warning: int = 10) -> TimerEngine:
        engine = TimerEngine(hass, lambda device_id: warning)
        await engine.async_load()
        engines.append(engine)
        return engine

    yield make
    for engine in engines:
        engine.async_shutdown()


async def advance(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: int) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_timer_warns_then_rings(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    warnings = async_capture_events(hass, EVENT_TIMER_WARNING)
    expired = async_capture_events(hass, EVENT_TIMER_EXPIRED)
    engine = await make_engine()
    timer = engine.start("dev1", Kind.TIMER, seconds=60, name="Pizza")

    await advance(hass, freezer, 50)
    assert [e.data["timer_id"] for e in warnings] == [timer.id]
    assert not expired

    await advance(hass, freezer, 10)
    assert expired[0].data == {
        "timer_id": timer.id,
        "device_id": "dev1",
        "kind": "timer",
        "name": "Pizza",
    }
    assert engine.ringing("dev1") == [timer]
    assert timer.status is Status.RINGING


async def test_no_warning_for_short_timer(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    warnings = async_capture_events(hass, EVENT_TIMER_WARNING)
    engine = await make_engine(warning=10)
    engine.start("dev1", Kind.TIMER, seconds=5)
    await advance(hass, freezer, 5)
    assert not warnings


async def test_reminder_fires_then_pending_for_a_day(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    expired = async_capture_events(hass, EVENT_TIMER_EXPIRED)
    changes: list[str] = []
    engine = await make_engine()
    timer = engine.start("dev1", Kind.REMINDER, seconds=120, name="Müll rausbringen")  # german-ok
    await advance(hass, freezer, 120)
    assert expired[0].data["kind"] == "reminder"
    assert timer.status is Status.PENDING and engine.pending("dev1") == [timer]
    assert engine.ringing("dev1") == [] and engine.pending("dev2") == []
    engine.add_listener(changes.append)
    engine.mark(timer.id, announced=True)
    assert timer.announced == T0 + timedelta(seconds=120) and not timer.mentioned
    engine.mark(timer.id, mentioned=True)
    engine.mark("gone", mentioned=True)  # unknown id: nothing
    assert timer.mentioned and changes == ["dev1", "dev1"]
    await advance(hass, freezer, 24 * 3600 - 1)
    assert engine.pending("dev1") == [timer]
    await advance(hass, freezer, 1)  # 24 h after firing
    assert engine.list("dev1") == []


async def test_pending_reminder_survives_restart(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    engine = await make_engine()
    timer = engine.start("dev1", Kind.REMINDER, seconds=60, name="Arzt")
    await advance(hass, freezer, 60)
    engine.mark(timer.id, announced=True, mentioned=True)
    await advance(hass, freezer, 5)  # fired and saved
    engine.async_shutdown()

    expired = async_capture_events(hass, EVENT_TIMER_EXPIRED)
    restored = await make_engine()
    await hass.async_block_till_done()
    assert [t.as_dict() for t in restored.list()] == [timer.as_dict()]
    assert restored.list()[0].mentioned and restored.list()[0].announced is not None
    assert not expired  # pending is not fired again
    restored.async_shutdown()

    freezer.move_to(T0 + timedelta(hours=25))  # restarted more than a day after firing: dropped
    assert (await make_engine()).list() == []


async def test_alarm_at_time(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(T0)  # 07:00 Berlin
    engine = await make_engine()
    alarm = engine.start("dev1", Kind.ALARM, at="07:30")
    assert alarm.expires == T0 + timedelta(minutes=30)


async def test_start_requires_exactly_one_of_seconds_or_at(
    hass: HomeAssistant, make_engine
) -> None:
    engine = await make_engine()
    with pytest.raises(ValueError):
        engine.start("dev1", Kind.TIMER)
    with pytest.raises(ValueError):
        engine.start("dev1", Kind.TIMER, seconds=5, at="07:00")
    with pytest.raises(ValueError):
        engine.start("dev1", Kind.TIMER, seconds=0)


async def test_limits(hass: HomeAssistant, make_engine) -> None:
    engine = await make_engine()
    with pytest.raises(ValueError):
        engine.start("dev1", Kind.TIMER, seconds=MAX_SECONDS + 1)
    for _ in range(MAX_TIMERS_PER_DEVICE):
        engine.start("dev1", Kind.REMINDER, seconds=60)
    with pytest.raises(ServiceValidationError) as err:
        engine.start("dev1", Kind.REMINDER, seconds=60)
    assert err.value.translation_key == "too_many_timers"
    engine.start("dev2", Kind.TIMER, seconds=60)  # the cap is per device


async def test_cancel_and_listeners(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    expired = async_capture_events(hass, EVENT_TIMER_EXPIRED)
    engine = await make_engine()
    seen: list[str] = []
    unsub = engine.add_listener(seen.append)
    timer = engine.start("dev1", Kind.TIMER, seconds=60)
    assert engine.cancel(timer.id) is True
    assert engine.cancel(timer.id) is False
    assert seen == ["dev1", "dev1"]
    unsub()
    await advance(hass, freezer, 60)
    assert expired == []  # cancelled timer must not fire


async def test_snooze_rings_again(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    engine = await make_engine(warning=0)
    alarm = engine.start("dev1", Kind.ALARM, seconds=60)
    await advance(hass, freezer, 60)
    assert engine.snooze(alarm.id, 10) is True
    assert alarm.status is Status.SNOOZED
    assert alarm.original_expires == T0 + timedelta(seconds=60)
    assert engine.ringing("dev1") == []
    await advance(hass, freezer, 600)
    assert alarm.status is Status.RINGING


async def test_list_sorted_and_filtered(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    engine = await make_engine()
    late = engine.start("dev1", Kind.TIMER, seconds=300)
    early = engine.start("dev1", Kind.TIMER, seconds=60)
    other = engine.start("dev2", Kind.TIMER, seconds=30)
    assert engine.list("dev1") == [early, late]
    assert engine.list() == [other, early, late]


async def test_persists_across_restart(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    engine = await make_engine()
    timer = engine.start("dev1", Kind.ALARM, seconds=3600, name="Uni")
    await advance(hass, freezer, 5)  # delayed save is written
    engine.async_shutdown()

    restored = await make_engine()
    assert [t.as_dict() for t in restored.list()] == [timer.as_dict()]


async def test_missed_expiry_fires_after_start(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    engine = await make_engine()
    engine.start("dev1", Kind.REMINDER, seconds=60, name="Arzt")
    engine.start("dev1", Kind.ALARM, seconds=60)
    await advance(hass, freezer, 5)  # saved
    engine.async_shutdown()

    # HA is down past the expiry, then starts again
    freezer.move_to(T0 + timedelta(minutes=5))
    hass.set_state(CoreState.not_running)
    expired = async_capture_events(hass, EVENT_TIMER_EXPIRED)
    restored = await make_engine()
    await hass.async_block_till_done()
    assert expired == []  # not before HA has started

    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert sorted(e.data["kind"] for e in expired) == ["alarm", "reminder"]
    assert [t.kind for t in restored.ringing("dev1")] == [Kind.ALARM]


async def test_missed_expiry_waits_while_starting(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    engine = await make_engine()
    engine.start("dev1", Kind.REMINDER, seconds=60)
    await advance(hass, freezer, 5)
    engine.async_shutdown()

    freezer.move_to(T0 + timedelta(hours=1))
    hass.set_state(CoreState.starting)  # setup ran late, HA not fully started
    expired = async_capture_events(hass, EVENT_TIMER_EXPIRED)
    await make_engine()
    await hass.async_block_till_done()
    assert expired == []
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert len(expired) == 1


async def _restart_after(hass, make_engine, freezer, down: timedelta):
    freezer.move_to(T0)
    engine = await make_engine()
    engine.start("dev1", Kind.REMINDER, seconds=60, name="Arzt")
    engine.start("dev1", Kind.ALARM, seconds=60)
    engine.start("dev1", Kind.TIMER, seconds=60)
    await advance(hass, freezer, 5)  # saved
    engine.async_shutdown()
    freezer.move_to(T0 + down)
    expired = async_capture_events(hass, EVENT_TIMER_EXPIRED)
    restored = await make_engine()
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    return restored, expired


async def test_alarm_and_timer_missed_beyond_the_ring_timeout_do_not_ring(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    restored, expired = await _restart_after(hass, make_engine, freezer, timedelta(hours=5))
    assert [e.data["kind"] for e in expired] == ["reminder"]  # a reminder still waits for OK
    assert restored.ringing("dev1") == []
    assert [t.kind for t in restored.list("dev1")] == [Kind.REMINDER]
    assert restored.pending("dev1")[0].kind is Kind.REMINDER


async def test_alarm_missed_within_the_ring_timeout_still_rings(
    hass: HomeAssistant, make_engine, freezer: FrozenDateTimeFactory
) -> None:
    restored, expired = await _restart_after(hass, make_engine, freezer, timedelta(minutes=5))
    assert sorted(e.data["kind"] for e in expired) == ["alarm", "reminder", "timer"]
    assert sorted(t.kind for t in restored.ringing("dev1")) == [Kind.ALARM, Kind.TIMER]
