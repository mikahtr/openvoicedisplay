# ruff: noqa: E501
"""GoodNightModule: compose, speak once per evening, learning, preview. Fakes for calendar and satellite."""

import asyncio
import datetime as dt
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.openvoicedisplay.assistant.good_night.setup import GoodNightModule
from custom_components.openvoicedisplay.const import (
    CONF_BUSY,
    CONF_PRESENCE,
    CONF_SATELLITE,
    DOMAIN,
    SIGNAL_ANSWER,
)
from custom_components.openvoicedisplay.data_sources.calendar import CALENDAR_SOURCE
from custom_components.openvoicedisplay.satellite import START_CONVERSATION, speaking_lock
from custom_components.openvoicedisplay.timers.engine import ENGINE
from custom_components.openvoicedisplay.timers.models import Kind

from .running_module import run_module

TZ = ZoneInfo("Europe/Berlin")
EVENING = dt.datetime(2026, 10, 10, 22, 30, tzinfo=TZ)


CALENDAR = "Termine"  # german-ok


def appointment(start="2026-10-11T09:00", location="", calendar=CALENDAR, all_day=False):
    """An event dict as the registered calendar source delivers it."""
    when = dt.datetime.fromisoformat(start).replace(tzinfo=TZ)
    return {
        "summary": "Zahnarzt",  # german-ok
        "start": when.date().isoformat() if all_day else when.isoformat(),
        "end": when.isoformat(),
        "location": location,
        "description": "",
        "calendar": calendar,
        "_when": when,
    }


class Calendar:
    """The registered source: (start, end) -> events."""

    def __init__(self, *events):
        self.events = list(events)
        self.down = False

    async def fetch(self, start, end):
        if self.down:
            raise OSError("down")
        return [
            {k: v for k, v in e.items() if k != "_when"}
            for e in self.events
            if start <= e["_when"] < end
        ]


@pytest.fixture(autouse=True)
def no_settle():
    """The clock is frozen, so a real settle time would never pass."""
    with patch("custom_components.openvoicedisplay.assistant.good_night.setup.SETTLE", 0):
        yield


@pytest.fixture
async def device(hass, freezer, satellite):
    await hass.config.async_set_time_zone("Europe/Berlin")
    hass.config.language = "de"
    freezer.move_to(EVENING)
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
    hass.states.async_set(satellite.satellite, "idle", {"supported_features": START_CONVERSATION})
    return satellite


async def make(hass, calendar=None, items=("A", "B"), assistant_calendar=None) -> GoodNightModule:
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={"calendar_list": [{"entity": "calendar.holidays", "skip_good_night": True}]},
    )
    entry.add_to_hass(hass)
    hass.states.async_set("calendar.holidays", "off", {"friendly_name": "Feiertage"})  # german-ok
    if calendar is not False:
        hass.data[CALENDAR_SOURCE] = (calendar or Calendar()).fetch
    module = GoodNightModule(
        hass,
        entry,
        lambda: ["calendar.holidays", "calendar.work"],
        "Alex",
        (lambda: list(items)) if items is not None else None,
        assistant_calendar=assistant_calendar,
    )
    await module.async_setup()
    run_module(hass, "good_night", module)
    return module


async def compose(module, sentence, good_night):
    """The routine for this evening; None when it is done or there is nothing to say."""
    routine = await module._build(sentence, good_night, preview=False)
    return routine if routine and routine.text else None


async def test_compose_suggests_with_items(hass, device) -> None:
    m = await make(hass, Calendar(appointment()))
    r = await compose(m, None, False)
    assert r is not None and r.ask
    assert (
        r.text
        == (
            "Morgen: A und B. Dein erster Termin ist um 9 Uhr. Soll ich dir einen Wecker für 7 Uhr stellen?"  # german-ok
        )
    )
    assert "alarm (action set" in r.context and "07:00" in r.context and "Alex" in r.context


async def test_assistant_calendar_is_not_the_first_appointment(hass, device) -> None:
    slot = appointment("2026-10-11T06:00", calendar="Assistent")
    m = await make(hass, Calendar(slot, appointment()), assistant_calendar="Assistent")
    r = await compose(m, None, False)
    assert r is not None and "7 Uhr" in r.text and "6 Uhr" not in r.text  # german-ok
    m = await make(hass, Calendar(slot, appointment()))
    r = await compose(m, None, False)
    assert r is not None and "Wecker für 4 Uhr" not in r.text and "5 Uhr" in r.text  # german-ok


async def test_good_night_prefix(hass, device) -> None:
    m = await make(hass, Calendar(appointment()))
    r = await compose(m, "Gute Nacht", True)  # german-ok
    assert r is not None and r.text.startswith("Gute Nacht. Morgen: A und B.")  # german-ok


async def test_good_night_alone_is_none(hass, device) -> None:
    m = await make(hass, Calendar(appointment("2026-10-11T16:00")), items=())
    assert await compose(m, None, True) is None


async def test_afternoon_event_no_question(hass, device) -> None:
    m = await make(hass, Calendar(appointment("2026-10-11T16:00")), items=())
    assert await compose(m, None, False) is None
    m = await make(hass, Calendar(appointment("2026-10-11T16:00")), items=("A",))
    r = await compose(m, None, False)
    assert r is not None and not r.ask and "Wecker" not in r.text  # german-ok


async def test_no_events_only_without_good_night(hass, device) -> None:
    m = await make(hass, Calendar(), items=None)
    r = await compose(m, None, False)
    assert r is not None and not r.ask
    assert r.text == "Morgen hast du keine festen Termine."  # german-ok
    assert await compose(m, None, True) is None


async def test_alarm_words_skip_question(hass, device) -> None:
    m = await make(hass, Calendar(appointment()))
    r = await compose(m, "Licht aus, Wecker brauch ich nicht", False)  # german-ok
    assert r is not None and r.text == "Morgen: A und B." and not r.ask  # german-ok


async def test_alarm_set_in_same_turn_settles(hass, device) -> None:
    announce = async_mock_service(hass, "assist_satellite", "announce")
    m = await make(hass, Calendar(appointment()))
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="07:00")
    r = await compose(m, "Gute Nacht", True)  # german-ok
    assert r is not None and not r.ask
    assert r.text.endswith("Dein Wecker steht auf 7 Uhr.")  # german-ok
    assert m._store.data["samples"] == {}  # compose saves nothing
    assert await m.run(device.device_id, "Gute Nacht", True)  # german-ok
    assert await m.run(device.device_id, "Gute Nacht", True) is False  # german-ok
    assert len(announce) == 1
    assert m._store.data["samples"] == {"unknown": [120]}  # the alarm was set in this turn


async def test_alarm_later_than_suggestion_asks_to_move(hass, device, freezer) -> None:
    m = await make(hass, Calendar(appointment()), items=())
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="08:00")
    freezer.tick(dt.timedelta(minutes=10))
    r = await compose(m, None, False)
    assert r is not None and r.ask
    assert (
        r.text
        == (
            "Dein Wecker steht auf 8 Uhr, dein erster Termin ist um 9 Uhr. Soll ich ihn auf 7 Uhr vorziehen?"  # german-ok
        )
    )
    assert "07:00" in r.context and "08:00" not in r.context.split("löschen")[0]  # german-ok


async def test_once_per_evening_after_midnight(hass, device, freezer) -> None:
    async_mock_service(hass, "assist_satellite", "start_conversation")
    freezer.move_to(dt.datetime(2026, 10, 10, 23, 30, tzinfo=TZ))
    m = await make(hass, Calendar(appointment()))
    assert await m.run(device.device_id, None, False)
    freezer.move_to(dt.datetime(2026, 10, 11, 0, 30, tzinfo=TZ))
    assert await compose(m, None, True) is None
    freezer.move_to(dt.datetime(2026, 10, 11, 4, 30, tzinfo=TZ))
    assert await compose(m, None, False) is not None


async def test_calendar_down(hass, device) -> None:
    calendar = Calendar(appointment())
    calendar.down = True
    m = await make(hass, calendar, items=())
    assert await compose(m, None, False) is None
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="07:00")
    r = await compose(m, None, False)
    assert r is not None and r.text == "Dein Wecker steht auf 7 Uhr." and not r.ask  # german-ok


async def test_run_waits_for_idle_and_starts_conversation(hass, device) -> None:
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    m = await make(hass, Calendar(appointment()))
    sat = device.satellite
    hass.states.async_set(sat, "responding", {"supported_features": START_CONVERSATION})
    task = asyncio.create_task(m.run(device.device_id, None, False))
    for _ in range(10):  # the frozen clock does not let real time pass
        await asyncio.sleep(0)
    assert not calls and not task.done()
    hass.states.async_set(sat, "idle", {"supported_features": START_CONVERSATION})
    assert await task
    assert len(calls) == 1
    data = calls[0].data
    assert data["entity_id"] == [sat] and data["preannounce"] is False
    assert data["start_message"].startswith("Morgen: A und B.")  # german-ok
    assert "alarm (action set" in data["extra_system_prompt"]


async def test_run_announces_without_question(hass, device) -> None:
    announce = async_mock_service(hass, "assist_satellite", "announce")
    m = await make(hass, Calendar(appointment("2026-10-11T16:00")))
    assert await m.run(device.device_id, None, False)
    assert announce[0].data["message"] == "Morgen: A und B."  # german-ok


async def test_run_respects_quiet_and_presence(hass, device) -> None:
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    m = await make(hass, Calendar(appointment()))
    hass.states.async_set("input_boolean.home", "not_home")
    assert not await m.run(device.device_id, None, False)
    hass.states.async_set("input_boolean.home", "home")
    hass.states.async_set("input_boolean.busy", "on")
    assert not await m.run(device.device_id, None, False)
    assert not calls
    hass.states.async_set("input_boolean.busy", "off")
    assert await m.run(device.device_id, None, False)
    assert len(calls) == 1


async def test_run_needs_start_conversation(hass, device) -> None:
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    m = await make(hass, Calendar(appointment()))
    hass.states.async_set(device.satellite, "idle", {"supported_features": 0})
    assert not await m.run(device.device_id, None, False)
    assert not calls and m._store.data["evening_date"] is None


async def test_learning_records_chosen_alarm(hass, device, freezer, hass_storage) -> None:
    async_mock_service(hass, "assist_satellite", "start_conversation")
    m = await make(hass, Calendar(appointment()))
    assert await m.run(device.device_id, None, False)
    assert m._store.data["open"]["category"] == "unknown"
    freezer.tick(dt.timedelta(seconds=5))
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="06:45")
    await hass.async_block_till_done()
    assert m._store.data["samples"]["unknown"] == [135]
    assert m._store.data["open"] is None
    await hass.async_block_till_done()
    assert hass_storage["openvoicedisplay.good_night"]["data"]["samples"] == {"unknown": [135]}


async def test_learning_drops_open_after_the_evening(hass, device, freezer) -> None:
    async_mock_service(hass, "assist_satellite", "start_conversation")
    m = await make(hass, Calendar(appointment()))
    assert await m.run(device.device_id, None, False)
    freezer.move_to(dt.datetime(2026, 10, 11, 4, 30, tzinfo=TZ))
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="06:45")
    await hass.async_block_till_done()
    assert m._store.data["samples"] == {} and m._store.data["open"] is None


async def test_learned_lead_changes_suggestion(hass, device) -> None:
    m = await make(hass, Calendar(appointment()), items=())
    m._store.data["samples"] = {"unknown": [90, 90, 90]}
    r = await compose(m, None, False)
    assert r is not None and "für 7:30" in r.text  # german-ok


async def test_last_question(hass, device, freezer) -> None:
    m = await make(hass)
    assert m.last_question(device.device_id) is None
    question = "Licht aus"  # german-ok
    async_dispatcher_send(
        hass, SIGNAL_ANSWER, {"device_id": device.device_id, "question": question}
    )
    await hass.async_block_till_done()
    assert m.last_question(device.device_id) == question
    freezer.tick(dt.timedelta(seconds=61))
    assert m.last_question(device.device_id) is None


async def test_preview_service(hass, device) -> None:
    await make(hass, Calendar(appointment()))
    r = await hass.services.async_call(
        DOMAIN,
        "good_night_preview",
        {},
        blocking=True,
        return_response=True,
    )
    assert r["ask"] is True and r["text"].startswith("Morgen: A und B.")  # german-ok
    assert "alarm (action set" in r["context"]
    again = await hass.services.async_call(
        DOMAIN,
        "good_night_preview",
        {},
        blocking=True,
        return_response=True,
    )
    assert again == r  # no side effects: not marked done, nothing remembered


async def test_learning_counts_a_moved_alarm_once(hass, device, freezer) -> None:
    async_mock_service(hass, "assist_satellite", "start_conversation")
    m = await make(hass, Calendar(appointment()))
    assert await m.run(device.device_id, None, False)
    freezer.tick(dt.timedelta(seconds=5))
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="06:45")
    m._on_timers(device.device_id)  # two engine calls (move = delete + set) -> two listener tasks
    m._on_timers(device.device_id)
    await hass.async_block_till_done()
    assert m._store.data["samples"] == {"unknown": [135]}


async def test_failed_speak_keeps_only_the_sample(hass, device) -> None:
    async def fail(call):
        raise HomeAssistantError("down")

    hass.services.async_register("assist_satellite", "announce", fail)
    hass.services.async_register("assist_satellite", "start_conversation", fail)
    m = await make(hass, Calendar(appointment()))
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="07:00")
    assert not await m.run(device.device_id, None, False)
    assert m._store.data["open"] is None and m._store.data["evening_date"] is None
    assert m._store.data["samples"] == {"unknown": [120]}  # what the user did stays
    async_mock_service(
        hass, "assist_satellite", "announce"
    )  # the retry within 2 min counts it once
    assert await m.run(device.device_id, None, False)
    assert m._store.data["samples"] == {"unknown": [120]}


async def test_registered_source_is_used_with_its_url(hass, device) -> None:
    seen = []

    async def source(start, end):
        seen.append((start, end))
        return [{**_plain(appointment()), "url": "https://zoom.us/j/1"}]

    m = await make(hass, False)
    hass.data[CALENDAR_SOURCE] = source
    r = await compose(m, None, False)
    assert r is not None
    assert "8 Uhr" in r.text  # german-ok
    assert seen == [(dt.datetime(2026, 10, 11, tzinfo=TZ), dt.datetime(2026, 10, 12, tzinfo=TZ))]


def _plain(e):
    return {k: v for k, v in e.items() if k != "_when"}


async def test_falls_back_to_calendar_entities(hass, device) -> None:
    asked = []

    async def get_events(call):
        asked.append(call.data["entity_id"])
        return {
            "calendar.work": {
                "events": [
                    {
                        "summary": "Zahnarzt",  # german-ok
                        "start": "2026-10-11T09:00:00+02:00",
                        "end": "x",
                    }
                ]
            }
        }

    hass.services.async_register(
        "calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY
    )
    m = await make(hass, False)
    r = await compose(m, None, False)
    assert asked == [["calendar.work"]]  # the ignored calendar is not read
    assert r is not None and "9 Uhr" in r.text  # german-ok


async def test_ignored_calendar_events_of_the_source_are_skipped(hass, device) -> None:
    m = await make(hass, Calendar(appointment(calendar="Feiertage")), items=())  # german-ok
    r = await compose(m, None, False)
    assert r is not None and r.text == "Morgen hast du keine festen Termine."  # german-ok


async def test_slow_compose_does_not_hold_the_speaking_lock(hass, device) -> None:
    release = asyncio.Event()

    async def slow(start, end):
        await release.wait()
        return []

    m = await make(hass, False)
    hass.data[CALENDAR_SOURCE] = slow
    announce = async_mock_service(hass, "assist_satellite", "announce")
    task = asyncio.create_task(m.run(device.device_id, None, False))
    for _ in range(5):
        await asyncio.sleep(0)
    assert not task.done()  # still composing
    assert not speaking_lock(hass, device.satellite).locked()  # a reminder is not delayed
    release.set()
    assert await task
    assert len(announce) == 1


async def test_evening_done_meanwhile_is_not_spoken_twice(hass, device) -> None:
    announce = async_mock_service(hass, "assist_satellite", "announce")
    m = await make(hass, Calendar(appointment("2026-10-11T16:00")), items=("A",))
    first, second = await asyncio.gather(
        m.run(device.device_id, None, False), m.run(device.device_id, None, False)
    )
    assert sorted([first, second]) == [False, True] and len(announce) == 1


async def test_alarm_created_during_blocking_start_conversation_is_learned(
    hass, device, freezer
) -> None:
    async def converse(call):  # returns only after the follow-up turn: the alarm exists by then
        freezer.tick(dt.timedelta(seconds=5))
        hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="06:45")

    hass.services.async_register("assist_satellite", "start_conversation", converse)
    m = await make(hass, Calendar(appointment()))
    assert await m.run(device.device_id, None, False)
    await hass.async_block_till_done()
    assert m._store.data["samples"] == {"unknown": [135]}
    assert m._store.data["open"] is None


async def test_done_flag_notifies_listeners_and_follows_the_evening(hass, device, freezer) -> None:
    async_mock_service(hass, "assist_satellite", "start_conversation")
    m = await make(hass, Calendar(appointment()))
    changes = []
    m.add_listener(lambda: changes.append(m.done_today()))
    assert not m.done_today()
    assert await m.run(device.device_id, None, False)
    assert changes and changes[-1] is True and m.done_today()
    freezer.move_to(EVENING + dt.timedelta(days=1))
    assert not m.done_today()


async def make_with_place(hass) -> GoodNightModule:
    entry = MockConfigEntry(domain=DOMAIN, options={})
    entry.add_to_hass(hass)
    hass.data[CALENDAR_SOURCE] = Calendar(appointment(location="Springfield")).fetch
    m = GoodNightModule(hass, entry, list, "Alex", None)
    await m.async_setup()
    run_module(hass, "good_night", m)
    return m


async def test_learning_a_place(hass, device, freezer) -> None:
    async_mock_service(hass, "assist_satellite", "start_conversation")
    m = await make_with_place(hass)
    assert await m.run(device.device_id, None, False)
    freezer.tick(dt.timedelta(seconds=5))
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="06:45")
    await hass.async_block_till_done()
    assert m._store.data["samples"] == {"place": [135]}  # 09:00 - 06:45


async def test_alarm_set_in_the_same_turn_for_a_place_counts(hass, device) -> None:
    async_mock_service(hass, "assist_satellite", "announce")
    m = await make_with_place(hass)
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="06:15")
    assert await m.run(device.device_id, None, False)
    assert m._store.data["samples"] == {"place": [165]}


async def test_no_new_alarm_keeps_the_suggestion_open_for_later(hass, device, freezer) -> None:
    async_mock_service(hass, "assist_satellite", "start_conversation")
    m = await make(hass, Calendar(appointment()))
    assert await m.run(device.device_id, None, False)
    freezer.tick(dt.timedelta(seconds=5))
    m._on_timers(device.device_id)  # some other timer change: no new alarm
    await hass.async_block_till_done()
    assert m._store.data["open"] is not None and m._store.data["samples"] == {}
    freezer.tick(dt.timedelta(seconds=5))
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="06:45")
    await hass.async_block_till_done()
    assert m._store.data["samples"] == {"unknown": [135]} and m._store.data["open"] is None


# ---------- whether the alarm question is worth it (proactive.py) ----------


def judged(m) -> list:
    """(helpful, not helpful) of every bucket the alarm question has."""
    return m._proactive.data["counts"].get("evening_alarm", {})


async def evening(hass, device, freezer, m, day: int, sentence: str | None):
    """Lights off on evening `day` with the last question `sentence`; what was spoken."""
    calls = async_mock_service(hass, "assist_satellite", "start_conversation")
    announce = async_mock_service(hass, "assist_satellite", "announce")
    freezer.move_to(dt.datetime(2026, 10, day, 22, 30, tzinfo=TZ))
    await m.run(device.device_id, sentence, False)
    return [c.data["start_message"] for c in calls] + [c.data["message"] for c in announce]


async def test_saying_no_alarm_each_evening_stops_the_question(hass, device, freezer) -> None:
    events = [appointment(f"2026-10-{d:02d}T09:00") for d in range(11, 20)]
    m = await make(hass, Calendar(*events), items=("A",))
    no = "Licht aus, kein Wecker"  # german-ok
    for day in (10, 11):
        assert await evening(hass, device, freezer, m, day, no) == ["Morgen: A."]  # german-ok
    assert sum(not_helpful for _, not_helpful in judged(m).values()) > 0
    spoken = await evening(hass, device, freezer, m, 12, None)
    assert spoken == ["Morgen: A."]  # german-ok  # learned: no question any more


async def test_without_learning_the_question_stays(hass, device, freezer) -> None:
    m = await make(hass, Calendar(appointment("2026-10-11T09:00")), items=("A",))
    (spoken,) = await evening(hass, device, freezer, m, 10, None)
    assert spoken.endswith("Soll ich dir einen Wecker für 7 Uhr stellen?")  # german-ok
    assert m._store.data["open"]["features"] == {
        "category": "unknown",
        "wake": "morning",
        "day": "weekend",
    }


async def test_asked_and_alarm_set_counts_as_helpful(hass, device, freezer) -> None:
    m = await make(hass, Calendar(appointment("2026-10-11T09:00")), items=("A",))
    await evening(hass, device, freezer, m, 10, None)
    freezer.tick(dt.timedelta(seconds=5))
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="07:00")
    await hass.async_block_till_done()
    assert judged(m)[""] == [1, 0]


async def test_asked_without_alarm_counts_as_declined_next_evening(hass, device, freezer) -> None:
    events = [appointment("2026-10-11T09:00"), appointment("2026-10-12T09:00")]
    m = await make(hass, Calendar(*events), items=("A",))
    await evening(hass, device, freezer, m, 10, None)
    assert judged(m) == {}
    await evening(hass, device, freezer, m, 11, None)
    assert judged(m)[""] == [0, 1]


async def test_alarm_set_unasked_counts_once_as_not_needed(hass, device, freezer) -> None:
    m = await make(hass, Calendar(appointment("2026-10-11T09:00")), items=("A",))
    freezer.move_to(EVENING)
    hass.data[ENGINE].start(device.device_id, Kind.ALARM, at="06:30")
    await m.run(device.device_id, "Wecker auf 6:30", False)  # german-ok
    hass.states.async_set(device.satellite, "idle", {"supported_features": START_CONVERSATION})
    await m.run(device.device_id, "Wecker auf 6:30", False)  # german-ok
    assert judged(m)[""] == [0, 1]
