# ruff: noqa: F811
"""Good-night triggers: good-night intent, lights-off in the satellite's area, good_night tool."""

import asyncio
import datetime as dt
from unittest.mock import patch

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import intent, llm
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.openvoicedisplay.assistant.good_night.const import (
    CONF_GOOD_NIGHT_LIGHTS,
    INTENT_GOOD_NIGHT,
)
from custom_components.openvoicedisplay.assistant.good_night.tool import GoodNightTool
from custom_components.openvoicedisplay.assistant.tools import ToolConfig
from custom_components.openvoicedisplay.const import DOMAIN, SIGNAL_ANSWER
from custom_components.openvoicedisplay.satellite import START_CONVERSATION
from custom_components.openvoicedisplay.timers.engine import ENGINE
from custom_components.openvoicedisplay.timers.models import Kind
from custom_components.openvoicedisplay.timeutil import in_window

from .test_good_night_setup import Calendar, appointment, device, make, no_settle  # noqa: F401


def add_light(hass, satellite, name, state="on", in_area=True) -> str:
    """A light; in the satellite's area (own area on the first call creates it)."""
    areas = ar.async_get(hass)
    area = areas.async_get_area_by_name("Bedroom") or areas.async_create("Bedroom")
    if in_area:
        dr.async_get(hass).async_update_device(satellite.device_id, area_id=area.id)
    entry = er.async_get(hass).async_get_or_create("light", "test", name, suggested_object_id=name)
    er.async_get(hass).async_update_entity(entry.entity_id, area_id=area.id if in_area else None)
    hass.states.async_set(entry.entity_id, state)
    return entry.entity_id


async def settle(hass) -> None:
    """Let background routines run: the frozen clock lets no real time pass."""
    for _ in range(30):
        await asyncio.sleep(0)
    await hass.async_block_till_done()


async def speak(hass, device_id, text="Gute Nacht", **extra):  # german-ok
    return await intent.async_handle(
        hass,
        DOMAIN,
        INTENT_GOOD_NIGHT,
        device_id=device_id,
        text_input=text,
        language="de",
        **extra,
    )


async def test_intent_merges_good_night_into_routine(hass, device) -> None:
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    off = async_mock_service(hass, "light", "turn_off")
    light = add_light(hass, device, "bed")
    await make(hass, Calendar(appointment()))
    response = await speak(hass, device.device_id)
    assert response.speech["plain"]["speech"] == ""
    await settle(hass)
    assert off[0].data["entity_id"] == [light]
    assert len(calls) == 1
    assert calls[0].data["start_message"].startswith("Gute Nacht.")  # german-ok


async def test_intent_lights_off_does_not_start_a_second_routine(hass, device) -> None:
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    announce = async_mock_service(hass, "assist_satellite", "announce")
    lights = [add_light(hass, device, "bed"), add_light(hass, device, "desk")]

    async def turn_off(call) -> None:
        for light in call.data["entity_id"]:
            hass.states.async_set(light, "off")

    hass.services.async_register("light", "turn_off", turn_off)
    await make(hass, Calendar(appointment()))
    await speak(hass, device.device_id)
    await settle(hass)
    assert all(hass.states.is_state(light, "off") for light in lights)
    assert len(calls) == 1 and not announce
    assert calls[0].data["start_message"].startswith("Gute Nacht.")  # german-ok


async def test_intent_speaks_although_the_device_went_quiet(hass, device) -> None:
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    await make(hass, Calendar(appointment()))
    hass.states.async_set("input_boolean.busy", "on")  # quiet, as night mode would make it
    await speak(hass, device.device_id)
    await settle(hass)
    assert len(calls) == 1


async def test_intent_announces_the_good_night_when_the_routine_fails(hass, device) -> None:
    announce = async_mock_service(hass, "assist_satellite", "announce")

    async def failing(call) -> None:
        raise HomeAssistantError("no")

    hass.services.async_register("assist_satellite", "start_conversation", failing)
    await make(hass, Calendar(appointment()))
    await speak(hass, device.device_id)
    await settle(hass)
    assert [c.data["message"] for c in announce] == ["Gute Nacht."]  # german-ok


async def test_intent_answers_the_wish_when_the_routine_is_too_slow(hass, device) -> None:
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    announce = async_mock_service(hass, "assist_satellite", "announce")
    m = await make(hass, Calendar(appointment()))

    async def never(*args) -> None:
        await asyncio.Event().wait()

    m._build = never
    with patch(
        "custom_components.openvoicedisplay.assistant.good_night.setup.GOOD_NIGHT_TIMEOUT", 0.01
    ):
        response = await speak(hass, device.device_id)
    await settle(hass)
    assert response.speech["plain"]["speech"] == "Gute Nacht."  # german-ok
    assert not calls and not announce
    assert not m._claimed


async def test_intent_announces_the_wish_when_the_run_raises(hass, device) -> None:
    announce = async_mock_service(hass, "assist_satellite", "announce")
    m = await make(hass, Calendar(appointment()))
    with patch.object(m, "run", side_effect=RuntimeError("boom")):
        await speak(hass, device.device_id)
        await settle(hass)
    assert [c.data["message"] for c in announce] == ["Gute Nacht."]  # german-ok


async def test_wish_alone_ends_the_evening(hass, device) -> None:
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    announce = async_mock_service(hass, "assist_satellite", "announce")
    lights = [add_light(hass, device, "bed"), add_light(hass, device, "desk")]
    m = await make(hass, Calendar(appointment("2026-10-11T16:00")), items=())
    response = await speak(hass, device.device_id)
    await settle(hass)
    assert response.speech["plain"]["speech"] == "Gute Nacht."  # german-ok
    assert m._store.data["evening_date"] == "2026-10-10"
    for light in lights:  # the lights go off later on their own
        hass.states.async_set(light, "off")
    await settle(hass)
    assert not calls and not announce


async def test_lights_stay_on_without_the_option(hass, device) -> None:
    off = async_mock_service(hass, "light", "turn_off")
    async_mock_service(hass, "assist_satellite", "start_conversation")
    add_light(hass, device, "bed")
    m = await make(hass, Calendar(appointment()))
    hass.config_entries.async_update_entry(m.entry, options={CONF_GOOD_NIGHT_LIGHTS: False})
    await speak(hass, device.device_id)
    await settle(hass)
    assert not off


def test_in_window_across_midnight() -> None:
    start, end = dt.time(21, 0), dt.time(3, 0)
    assert in_window(dt.time(1, 0), start, end) and in_window(dt.time(22, 0), start, end)
    assert not in_window(dt.time(12, 0), start, end) and not in_window(dt.time(3, 0), start, end)
    assert in_window(dt.time(9, 0), dt.time(8, 0), dt.time(10, 0))
    assert not in_window(dt.time(9, 0), dt.time(9, 0), dt.time(9, 0))  # start == end: never


async def test_intent_without_routine_says_good_night(hass, device) -> None:
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    announce = async_mock_service(hass, "assist_satellite", "announce")
    m = await make(hass, Calendar(appointment("2026-10-11T16:00")), items=())
    assert await m.run(device.device_id, None, False) is False  # nothing to say, not done yet
    m._store.data["evening_date"] = "2026-10-10"
    response = await speak(hass, device.device_id)
    await settle(hass)
    assert response.speech["plain"]["speech"] == "Gute Nacht."  # german-ok
    assert not calls and not announce


async def test_good_night_service_answers_like_the_intent(hass, device) -> None:
    async_mock_service(hass, "assist_satellite", "announce")
    m = await make(hass, Calendar(appointment("2026-10-11T16:00")), items=())
    m._store.data["evening_date"] = "2026-10-10"
    result = await hass.services.async_call(
        DOMAIN,
        "good_night",
        {"device_id": device.device_id, "language": "en"},
        blocking=True,
        return_response=True,
    )
    await settle(hass)
    assert result == {"speech": "Good night."}


async def test_intent_is_removed_on_unload(hass, device) -> None:
    m = await make(hass)
    assert INTENT_GOOD_NIGHT in hass.data[intent.DATA_KEY]
    await m.entry._async_process_on_unload(hass)
    assert INTENT_GOOD_NIGHT not in hass.data[intent.DATA_KEY]


async def test_lights_off_in_window_runs_once(hass, device) -> None:
    announce = async_mock_service(hass, "assist_satellite", "announce")
    first = add_light(hass, device, "bed")
    second = add_light(hass, device, "desk")
    await make(hass, Calendar(appointment("2026-10-11T16:00")))
    hass.states.async_set(first, "off")
    await settle(hass)
    assert not announce  # one light is still on
    hass.states.async_set(second, "off")
    await settle(hass)
    hass.states.async_set(second, "on")
    hass.states.async_set(second, "off")
    await settle(hass)
    assert len(announce) == 1


async def test_lights_off_outside_window_ignored(hass, device, freezer) -> None:
    announce = async_mock_service(hass, "assist_satellite", "announce")
    light = add_light(hass, device, "bed")
    await make(hass, Calendar(appointment("2026-10-11T16:00")))
    freezer.move_to(dt.datetime(2026, 10, 10, 14, 0, tzinfo=dt.UTC))  # 16:00 local
    hass.states.async_set(light, "off")
    await settle(hass)
    assert not announce


async def test_lights_off_area_without_satellite_ignored(hass, device) -> None:
    announce = async_mock_service(hass, "assist_satellite", "announce")
    add_light(hass, device, "bed")
    areas = ar.async_get(hass)
    other = areas.async_create("Kitchen")
    entry = er.async_get(hass).async_get_or_create(
        "light", "test", "kitchen", suggested_object_id="kitchen"
    )
    er.async_get(hass).async_update_entity(entry.entity_id, area_id=other.id)
    hass.states.async_set(entry.entity_id, "on")
    await make(hass, Calendar(appointment("2026-10-11T16:00")))
    hass.states.async_set(entry.entity_id, "off")
    await settle(hass)
    assert not announce


async def test_partial_lights_off_ignored(hass, device) -> None:
    announce = async_mock_service(hass, "assist_satellite", "announce")
    first = add_light(hass, device, "bed")
    add_light(hass, device, "desk")
    await make(hass, Calendar(appointment("2026-10-11T16:00")))
    hass.states.async_set(first, "off")
    await settle(hass)
    assert not announce


async def test_lights_off_trigger_reads_the_last_question(hass, device) -> None:
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    announce = async_mock_service(hass, "assist_satellite", "announce")
    light = add_light(hass, device, "bed")
    await make(hass, Calendar(appointment()))
    sat = device.satellite
    hass.states.async_set(sat, "responding", {"supported_features": START_CONVERSATION})
    hass.states.async_set(light, "off")
    await settle(hass)
    async_dispatcher_send(
        hass,
        SIGNAL_ANSWER,
        {"device_id": device.device_id, "question": "weck mich um 7"},  # german-ok
    )  # the answer arrives before the satellite goes idle
    await settle(hass)
    assert not calls and not announce
    hass.states.async_set(sat, "idle", {"supported_features": START_CONVERSATION})
    await settle(hass)
    assert not calls  # the question names the alarm: nothing is suggested
    assert announce[0].data["message"] == "Morgen: A und B."  # german-ok


async def test_tool_uses_answer_question_for_alarm_words(hass, device) -> None:
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    announce = async_mock_service(hass, "assist_satellite", "announce")
    m = await make(hass, Calendar(appointment()))
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="08:30")
    tool = GoodNightTool(m, ToolConfig("good_night", "x", {"type": "object"}, builtin="good_night"))
    context = llm.LLMContext("test", None, "de", None, device.device_id)
    hass.states.async_set(
        device.satellite, "responding", {"supported_features": START_CONVERSATION}
    )
    assert (await tool.async_call(hass, llm.ToolInput("good_night", {}), context)).data == {
        "ok": True
    }
    await settle(hass)
    async_dispatcher_send(
        hass,
        SIGNAL_ANSWER,
        {"device_id": device.device_id, "question": "weck mich um 7, gute nacht"},  # german-ok
    )
    await settle(hass)
    hass.states.async_set(device.satellite, "idle", {"supported_features": START_CONVERSATION})
    await settle(hass)
    assert not calls
    assert announce[0].data["message"] == "Morgen: A und B."  # german-ok
