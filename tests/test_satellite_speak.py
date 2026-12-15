"""Shared speaking helpers: wait_idle, speaking_lock, may_speak."""

import asyncio
from datetime import timedelta

from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed_exact,
)

from custom_components.openvoicedisplay import satellite as sat
from custom_components.openvoicedisplay.const import (
    CONF_BUSY,
    CONF_PRESENCE,
    CONF_SATELLITE,
    DOMAIN,
)

SAT = "assist_satellite.kitchen"


def pass_time(hass, freezer, seconds: float) -> None:
    """Let `seconds` pass on the frozen clock and fire the timers that are due (no real waiting;
    the plain async_fire_time_changed adds half a second, too coarse for these)."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed_exact(hass)


async def settle(hass) -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def test_wait_idle_returns_after_settling(hass, freezer) -> None:
    hass.states.async_set(SAT, "responding")
    task = asyncio.create_task(sat.wait_idle(hass, SAT, 0.05, 5))
    await settle(hass)
    pass_time(hass, freezer, 1)
    await settle(hass)
    assert not task.done()  # busy: no settle time runs, only the timeout would end it
    hass.states.async_set(SAT, "idle")
    await settle(hass)
    pass_time(hass, freezer, 0.06)
    assert await task is True


async def test_wait_idle_restarts_settling_on_activity(hass, freezer) -> None:
    hass.states.async_set(SAT, "idle")
    task = asyncio.create_task(sat.wait_idle(hass, SAT, 0.1, 5))
    await settle(hass)
    pass_time(hass, freezer, 0.05)
    hass.states.async_set(SAT, "listening")
    await settle(hass)
    pass_time(hass, freezer, 0.12)
    await settle(hass)
    assert not task.done()  # the first settle time would have passed by now
    hass.states.async_set(SAT, "idle")
    await settle(hass)
    pass_time(hass, freezer, 0.12)
    assert await task is True


async def test_wait_idle_times_out_when_busy(hass, freezer) -> None:
    hass.states.async_set(SAT, "responding")
    task = asyncio.create_task(sat.wait_idle(hass, SAT, 0.01, 0.05))
    await settle(hass)
    assert not task.done()
    pass_time(hass, freezer, 0.06)
    assert await task is False


async def test_lock_serialises_two_speakers_of_one_satellite(hass) -> None:
    order = []

    async def speak(name: str) -> None:
        async with sat.speaking_lock(hass, SAT):
            order.append(f"{name} start")
            await asyncio.sleep(0)  # the other speaker gets its chance to jump in
            order.append(f"{name} end")

    await asyncio.gather(speak("a"), speak("b"))
    assert order == ["a start", "a end", "b start", "b end"]
    assert sat.speaking_lock(hass, SAT) is sat.speaking_lock(hass, SAT)
    assert sat.speaking_lock(hass, SAT) is not sat.speaking_lock(hass, "assist_satellite.other")


async def test_may_speak_follows_presence_and_quiet(hass, satellite) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_PRESENCE: "input_boolean.home", CONF_BUSY: ["input_boolean.busy"]},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("input_boolean.home", "home")
    hass.states.async_set("input_boolean.busy", "off")
    assert sat.may_speak(hass, entry)
    hass.states.async_set("input_boolean.busy", "on")
    assert not sat.may_speak(hass, entry)  # quiet
    hass.states.async_set("input_boolean.busy", "off")
    hass.states.async_set("input_boolean.home", "not_home")
    assert not sat.may_speak(hass, entry)  # away


async def test_without_a_presence_entity_the_home_zone_counts(hass) -> None:
    assert sat.someone_home(hass, "")  # no zone: nothing blocks
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("person.anna", "unknown")
    assert sat.someone_home(hass, "")  # nobody tracked: the count of 0 says nothing
    hass.states.async_set("person.anna", "not_home")
    assert not sat.someone_home(hass, "")
    hass.states.async_set("zone.home", "2")
    assert sat.someone_home(hass, "")
    hass.states.async_set("input_boolean.home", "not_home")
    assert not sat.someone_home(hass, "input_boolean.home")  # an entity overrides the zone
