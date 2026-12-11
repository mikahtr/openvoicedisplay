"""Automatic screen brightness."""

from datetime import timedelta

import pytest
from homeassistant.core import callback
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.openvoicedisplay.const import (
    CONF_BROWSER_ID,
    CONF_LIGHT_SENSOR,
    CONF_SATELLITE,
    CONF_VIEWS,
    DOMAIN,
)
from custom_components.openvoicedisplay.display import brightness
from custom_components.openvoicedisplay.display.controller import Mode
from custom_components.openvoicedisplay.features import FeatureOptions

VIEWS = [{"name": n, "card": {"type": f"custom:{n}"}} for n in ("clock", "info")]
LUX, AUTO = "sensor.lux", "switch.vaca_0a1b2c3d4_automatic_brightness"


@pytest.fixture(autouse=True)
def no_step_delay(monkeypatch):
    monkeypatch.setattr(brightness, "STEP_SECONDS", 0)


@pytest.fixture
async def calls(hass, satellite):
    """number.set_value mirrored into the state, like VACA does."""
    assert await async_setup_component(hass, "number", {})  # else entry setup replaces the mock
    calls = async_mock_service(hass, "number", "set_value")

    @callback
    def on_call(event):
        if event.data["domain"] == "number":
            hass.states.async_set(satellite.brightness, str(event.data["service_data"]["value"]))

    hass.bus.async_listen("call_service", on_call)
    hass.states.async_set(LUX, "30")  # target 15
    return calls


def values(calls) -> list[float]:
    return [c.data["value"] for c in calls]


async def auto(hass, on: bool) -> None:
    await hass.services.async_call(
        "switch", "turn_on" if on else "turn_off", {"entity_id": AUTO}, blocking=True
    )


async def setup(hass, satellite, auto_brightness: bool = True, **options):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={
            CONF_BROWSER_ID: "dev-1",
            CONF_VIEWS: VIEWS,
            CONF_LIGHT_SENSOR: LUX,
            **options,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    entry.runtime_data.settings.auto_brightness = auto_brightness
    await hass.async_block_till_done()
    return entry


@pytest.fixture
def settle(hass, freezer):
    async def settle(seconds: float = 0) -> None:
        if seconds:
            freezer.tick(timedelta(seconds=seconds))
            async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)

    return settle


@pytest.fixture
def lux(hass, settle):
    async def lux(value: str) -> None:
        """A lux change that then stays stable for 20 s."""
        hass.states.async_set(LUX, value)
        await settle(21)

    return lux


@pytest.mark.parametrize(
    ("lux_value", "expected"),
    [(0, 3), (1, 3), (30, 15), (100, 21), (100_000, 56), (10**12, 100)],
)
def test_target_table(lux_value, expected) -> None:
    assert brightness.target(lux_value, FeatureOptions()) == expected


def test_target_rounds_like_jinja() -> None:
    """HA's `round(0)` is Python's round (half to even), not half away from zero."""
    o = FeatureOptions(brightness_offset=2.5, brightness_min=0)
    assert brightness.target(0, o) == 2
    o = FeatureOptions(brightness_offset=3.5, brightness_min=0)
    assert brightness.target(0, o) == 4
    assert brightness.target(-1, FeatureOptions()) is None  # log(0): the template fails


async def test_steps_towards_target(hass, satellite, calls, settle, lux) -> None:
    await setup(hass, satellite)  # brightness 40, lux 30 → 15
    await lux("30.0")
    # a tenth of the rest (floor), at least 1
    assert values(calls) == [38.0, 36.0, 34.0] + [float(v) for v in range(33, 14, -1)]
    assert hass.states.get(satellite.brightness).state == "15.0"


async def test_steps_up(hass, satellite, calls, settle, lux) -> None:
    hass.states.async_set(satellite.brightness, "3")
    await setup(hass, satellite)
    await lux("30.1")
    assert values(calls) == [4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 13.0, 14.0, 15.0]


async def test_tolerance(hass, satellite, calls, settle, lux) -> None:
    hass.states.async_set(satellite.brightness, "12")
    await setup(hass, satellite)
    await lux("30.1")
    assert calls == []  # |15 - 12| < 4
    hass.states.async_set(satellite.brightness, "11")
    await lux("30.5")
    assert values(calls)[0] == 12.0


async def test_lux_must_be_stable_for_20_seconds(hass, satellite, calls, settle, lux) -> None:
    await setup(hass, satellite)
    hass.states.async_set(LUX, "29")
    await settle(15)
    hass.states.async_set(LUX, "31")  # restarts the 20 s
    await settle(15)
    assert calls == []
    await settle(6)
    assert values(calls)[0] == 38.0


async def test_switch_on_for_five_seconds(hass, satellite, calls, settle, lux) -> None:
    await setup(hass, satellite, auto_brightness=False)
    await auto(hass, True)
    await auto(hass, False)
    await settle(6)
    assert calls == []
    await auto(hass, True)
    await settle(4)
    assert calls == []
    await settle(6)
    assert values(calls)[0] == 38.0


async def test_guards(hass, satellite, calls, settle, lux) -> None:
    entry = await setup(hass, satellite, auto_brightness=False)
    await lux("30.1")
    assert calls == []  # switch off
    hass.states.async_set(LUX, "unavailable")
    await settle(21)
    assert calls == []  # lux not a number
    entry.runtime_data.settings.auto_brightness = True
    hass.states.async_set(LUX, "30")
    await settle(21)
    calls.clear()
    hass.states.async_set(satellite.brightness, "40")
    entry.runtime_data.display.set_mode(Mode.NIGHT)
    await settle()
    assert values(calls) == [3]
    await lux("31")
    assert values(calls) == [3]  # night


async def test_runs_in_hold(hass, satellite, calls, settle, lux) -> None:
    entry = await setup(hass, satellite)
    entry.runtime_data.display.set_mode(Mode.HOLD)
    await lux("30.1")
    assert values(calls)[0] == 38.0


async def test_120_step_cap(hass, satellite, calls, settle, lux) -> None:
    await setup(hass, satellite)

    @callback
    def device_ignores_us(_event):
        hass.states.async_set(satellite.brightness, "40")

    hass.bus.async_listen("call_service", device_ignores_us)
    await lux("30.1")
    assert len(calls) == 120


def after_call(hass, calls, n, action):
    @callback
    def on_call(event):
        # the event comes before the mock records the call
        if event.data["domain"] == "number" and len(calls) == n - 1:
            action()

    return hass.bus.async_listen("call_service", on_call)


async def test_abort_on_switch_off(hass, satellite, calls, settle, lux) -> None:
    entry = await setup(hass, satellite)

    def switch_off() -> None:
        entry.runtime_data.settings.auto_brightness = False
        hass.states.async_set(AUTO, "off")

    remove = after_call(hass, calls, 3, switch_off)
    await lux("30.1")
    assert values(calls) == [38.0, 36.0, 34.0]
    remove()
    await auto(hass, True)
    await settle(4)
    assert len(calls) == 3
    await settle(2)  # on for 5 s: runs again
    assert values(calls)[3] == 33.0


async def test_abort_on_night(hass, satellite, calls, settle, lux) -> None:
    entry = await setup(hass, satellite)
    after_call(hass, calls, 2, lambda: entry.runtime_data.display.set_mode(Mode.NIGHT))
    await lux("30.1")
    assert sorted(values(calls)) == [3, 36.0, 38.0]  # two steps and the night brightness


async def test_one_run_at_a_time(hass, satellite, calls, freezer, monkeypatch) -> None:
    monkeypatch.setattr(brightness, "STEP_SECONDS", 1000)
    entry = await setup(hass, satellite)

    async def later(seconds: float) -> None:  # without waiting for the (sleeping) run
        freezer.tick(timedelta(seconds=seconds))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()

    hass.states.async_set(LUX, "30.1")
    await later(21)
    assert values(calls) == [38.0]
    await auto(hass, False)
    await auto(hass, True)
    hass.states.async_set(LUX, "30.2")
    await later(21)  # both triggers are ignored while a run is going
    assert values(calls) == [38.0]
    await hass.config_entries.async_unload(entry.entry_id)  # cancels the run


async def test_leaving_night_restores_then_adjusts(hass, satellite, calls, settle, lux) -> None:
    entry = await setup(hass, satellite)  # brightness 40
    display = entry.runtime_data.display
    display.set_mode(Mode.NIGHT)
    await settle()
    assert values(calls) == [3]
    display.set_mode(Mode.NORMAL)
    await settle()
    # restore to 40 first, then the adjustment check steps from 40 towards 15
    assert values(calls)[1:4] == [40.0, 38.0, 36.0]
    assert hass.states.get(satellite.brightness).state == "15.0"


async def test_leaving_night_without_stored_brightness_still_adjusts(
    hass, satellite, calls, settle
) -> None:
    entry = await setup(hass, satellite)
    await entry.runtime_data.night.left()  # nothing stored: no restore, but the check runs
    await settle()
    assert values(calls)[:2] == [38.0, 36.0]


async def test_off_without_switch_or_display(hass, satellite, calls, settle, lux) -> None:
    entry = await setup(hass, satellite, auto_brightness_entity="")
    await lux("30")
    assert calls == []
    await hass.config_entries.async_unload(entry.entry_id)
    headless = await setup(hass, satellite, browser_id="")
    assert await brightness.async_setup(hass, headless) is None


async def test_lux_that_is_no_number_or_has_no_target_changes_nothing(
    hass, satellite, calls, settle, lux
) -> None:
    await setup(hass, satellite)
    await lux("bright")  # not a number
    await lux("inf")  # a number, but not finite
    await lux("-5")  # log of a value <= 0: no target
    assert calls == []


async def test_lux_going_bad_during_a_run_reads_as_zero(
    hass, satellite, calls, settle, lux
) -> None:
    """Template `states(x) | float(0)`: the run keeps going, towards the target for lux 0."""
    await setup(hass, satellite)
    after_call(hass, calls, 2, lambda: hass.states.async_set(LUX, "unavailable"))
    await lux("30.1")
    assert values(calls)[:2] == [38.0, 36.0]
    assert hass.states.get(satellite.brightness).state == "3.0"  # target(0) is the minimum


async def test_a_failing_brightness_service_is_logged_and_retried_later(
    hass, satellite, calls, settle, lux, caplog
) -> None:
    from homeassistant.exceptions import HomeAssistantError

    await setup(hass, satellite)
    attempts = []

    async def failing(call):
        attempts.append(call.data["value"])
        raise HomeAssistantError("device offline")

    hass.services.async_register("number", "set_value", failing)
    await lux("30.1")
    assert attempts == [38.0]
    assert "device offline" in caplog.text
    await lux("30.2")  # the failed run released the lock
    assert len(attempts) == 2


async def test_pending_timers_are_dropped_on_unload(hass, satellite, calls, settle) -> None:
    entry = await setup(hass, satellite)
    hass.states.async_set(LUX, "30.1")  # starts the 20 s period
    await hass.config_entries.async_unload(entry.entry_id)
    await settle(30)
    assert calls == []


async def test_without_the_automatic_brightness_switch_nothing_is_set_up(
    hass, satellite, calls
) -> None:
    from homeassistant.helpers import entity_registry as er

    entry = await setup(hass, satellite)
    er.async_get(hass).async_remove(AUTO)
    assert await brightness.async_setup(hass, entry) is None


async def test_without_a_light_sensor_nothing_is_set_up(
    hass, satellite, calls, settle, lux
) -> None:
    await setup(hass, satellite, **{CONF_LIGHT_SENSOR: ""})
    await lux("30.1")
    assert calls == []
