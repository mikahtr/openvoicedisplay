# ruff: noqa: RUF001  (answers with typographic dashes)
"""Actions of the calendar tool (read, search, add, change, delete, undo, errors) on the calendar
entities of Home Assistant, and the `calendar` service of a running assistant entry."""

import datetime as dt
from typing import Any

import pytest
import voluptuous as vol
from homeassistant.components.calendar import DATA_COMPONENT, CalendarEvent
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events

from custom_components.openvoicedisplay.assistant.calendar import setup as calendar_setup
from custom_components.openvoicedisplay.assistant.calendar.tool import call, is_error
from custom_components.openvoicedisplay.const import DOMAIN
from custom_components.openvoicedisplay.data_sources.calendar_ha import HaCalendar

from .test_calendar_ha import FakeCalendar, at

TODAY = dt.date(2026, 10, 15)  # Thursday
ROWS = [{"entity": "calendar.holidays", "read_only": True}]


@pytest.fixture
async def calendars(hass: HomeAssistant) -> tuple[FakeCalendar, FakeCalendar, FakeCalendar]:
    await hass.config.async_set_time_zone("Europe/Berlin")
    assert await async_setup_component(hass, "calendar", {})
    home, work, holidays = FakeCalendar("Home"), FakeCalendar("Work"), FakeCalendar("Holidays")
    await hass.data[DATA_COMPONENT].async_add_entities([home, work, holidays])
    return home, work, holidays


@pytest.fixture
def ask(hass: HomeAssistant, calendars):
    entry = MockConfigEntry(domain=DOMAIN, options={"calendar_list": ROWS})
    entry.add_to_hass(hass)
    port = HaCalendar(hass, entry)

    async def ask(**data: Any) -> str:
        return await call(port, data, TODAY, "Alex", "en")

    return ask


def event(title: str, start, end, **kw: Any) -> CalendarEvent:
    return CalendarEvent(start, end, title, uid=kw.pop("uid", title), **kw)


async def test_read_one_day_a_range_and_an_empty_day(ask, calendars) -> None:
    home, work, _ = calendars
    home.events = [event("Lecture", at(15, 10), at(15, 12), location="H1\nCampus")]
    work.events = [event("Trip", dt.date(2026, 10, 16), dt.date(2026, 10, 18))]

    assert await ask(action="read") == "Thu 2026-10-15:\nThu 2026-10-15 10:00–12:00 Lecture (H1)"
    r = await ask(action="read", day="2026-10-15", until="2026-10-17")
    assert r.startswith("Thu 2026-10-15 to Sat 2026-10-17:\nThu 2026-10-15 10:00–12:00 Lecture")
    assert "Trip" in r
    assert await ask(action="read", day="2026-10-20") == "Tue 2026-10-20: no events"


async def test_read_refuses_more_than_a_month(ask) -> None:
    r = await ask(action="read", day="2026-10-15", until="2026-12-01")
    assert r == "Error: At most 31 days at once"


async def test_search_finds_words_skips_read_only_and_limits_the_list(ask, calendars) -> None:
    home, _, holidays = calendars
    holidays.events = [event("Dentist day", at(16, 0), at(16, 23))]
    home.events = [event(f"Dentist {i}", at(16 + i, 9), at(16 + i, 10)) for i in range(10)]

    r = await ask(action="search", query="dentist")
    lines = r.split("\n")
    assert lines[0] == "Fri 2026-10-16 09:00–10:00 Dentist 0 [Home]"
    assert len(lines) == 9 and lines[-1] == "(+2 more)"
    assert "Dentist day" not in r  # read-only calendars are not searched
    assert await ask(action="search", query="cinema") == "Nothing found (next 12 months)."
    assert await ask(action="search") == "Error: query is missing (keyword from the title)"
    assert await ask(action="search", query="dentist", day="2026-10-17") == (
        "Sat 2026-10-17 09:00–10:00 Dentist 1 [Home]"
    )


async def test_search_prefers_the_whole_phrase(ask, calendars) -> None:
    home, _, _ = calendars
    home.events = [
        event("Call mum back", at(16, 9), at(16, 10)),
        event("Call with mum", at(17, 9), at(17, 10)),
    ]
    assert await ask(action="search", query="call mum") == (
        "Fri 2026-10-16 09:00–10:00 Call mum back [Home]"
    )


async def test_add_timed_all_day_and_errors(ask, calendars) -> None:
    home, _, _ = calendars
    r = await ask(action="add", title="Dentist", day="2026-10-20", time="9", location="Main St")
    assert r == "Added to Home: Tue 2026-10-20 09:00–10:00 Dentist (Main St)"
    assert home.events[-1].end == at(20, 10)
    r = await ask(action="add", title="Trip", day="2026-10-21", calendar="Work")
    assert r == "Added to Work: Wed 2026-10-21 all day Trip"
    r = await ask(action="add", title="Talk", day="2026-10-22", time="10:00", end="11:30")
    assert r.endswith("10:00–11:30 Talk")

    assert await ask(action="add", title="Dentist") == "Error: title and day required"
    r = await ask(action="add", title="Late", day="2026-10-20", time="10", end="9")
    assert r == "Error: End is before the start"
    r = await ask(action="add", title="X", day="someday")
    assert r.startswith("Error: Date not understood")
    r = await ask(action="add", title="X", day="2026-10-20", time="25:99")
    assert r.startswith("Error: Time not understood")
    r = await ask(action="add", title="X", day="2026-10-20", calendar="Holidays")
    assert r == "Added to Home: Tue 2026-10-20 all day X"  # never into a read-only calendar


async def test_change_keeps_duration_moves_and_sets_notes(ask, calendars) -> None:
    home, _, _ = calendars
    home.events = [event("Dentist", at(20, 9), at(20, 10, 30), description="old")]

    r = await ask(action="change", query="dentist", time="11")
    assert r == (
        "Changed, before: Tue 2026-10-20 09:00–10:30 Dentist\n"
        "now: Tue 2026-10-20 11:00–12:30 Dentist [Home]"
    )
    r = await ask(action="change", query="dentist", new_day="2026-10-21")
    assert "now: Wed 2026-10-21 11:00–12:30 Dentist" in r
    r = await ask(action="change", query="dentist", end="13")
    assert "now: Wed 2026-10-21 11:00–13:00 Dentist" in r
    await ask(action="change", query="dentist", notes="bring card")
    assert home.events[0].description == "bring card"
    await ask(action="change", query="dentist", title="Doctor")
    assert home.events[0].description == "bring card"  # not given: kept
    assert home.events[0].summary == "Doctor"


async def test_change_moves_a_multi_day_all_day_event(ask, calendars) -> None:
    home, _, _ = calendars
    home.events = [event("Trip", dt.date(2026, 10, 20), dt.date(2026, 10, 23))]
    r = await ask(action="change", query="trip", new_day="2026-10-27")
    assert "now: Tue 2026-10-27" in r
    assert (home.events[0].start, home.events[0].end) == (
        dt.date(2026, 10, 27),
        dt.date(2026, 10, 30),
    )
    r = await ask(action="change", query="trip", time="9")  # gets a time: one hour
    assert "now: Tue 2026-10-27 09:00–10:00 Trip" in r


async def test_series_changes_only_this_event(ask, calendars) -> None:
    home, _, _ = calendars
    home.events = [event("Standup", at(16, 9), at(16, 10), rrule="FREQ=DAILY")]
    r = await ask(action="change", query="standup", day="2026-10-16", time="10")
    assert r.endswith(" (this event only, the series stays)")
    home.events = [
        event("Standup", at(16, 10), at(16, 11), rrule="FREQ=DAILY")
    ]  # the fake drops it
    r = await ask(action="delete", query="standup", day="2026-10-16")
    assert r == (
        "Deleted: Fri 2026-10-16 10:00–11:00 Standup [Home, series] "
        "(this event only, the series stays)"
    )


async def test_several_hits_ask_the_user_and_no_hit_says_where(ask, calendars) -> None:
    home, work, _ = calendars
    home.events = [event("Meeting", at(16, 9), at(16, 10))]
    work.events = [event("Meeting", at(17, 9), at(17, 10), uid="m2")]
    r = await ask(action="delete", query="meeting")
    assert r.startswith("Error: Several matches, narrow down with day or ask Alex:\n")
    assert "[Home]" in r and "[Work]" in r
    assert len(home.events) == len(work.events) == 1
    r = await ask(action="delete", query="cinema", day="2026-10-16")
    assert r == 'Error: No event with "cinema" on 2026-10-16 found.'
    r = await ask(action="change", query="cinema")
    assert r == 'Error: No event with "cinema" in the next year found.'


async def test_delete_and_undo(ask, calendars) -> None:
    home, _, _ = calendars
    home.events = [event("Dentist", at(20, 9), at(20, 10))]
    r = await ask(action="delete", query="dentist")
    assert r == "Deleted: Tue 2026-10-20 09:00–10:00 Dentist [Home]"
    assert home.events == []
    r = await ask(action="undo")
    assert r == "Undone: Deleted: Tue 2026-10-20 09:00–10:00 Dentist [Home]"
    assert [e.summary for e in home.events] == ["Dentist"]
    assert await ask(action="undo") == "Error: Nothing to undo"
    assert await ask(action="undo", id="7") == (
        "Error: Nothing to undo (ID 7 unknown or older than 30 days)"
    )


async def test_unknown_action_and_a_failing_calendar(ask, calendars, monkeypatch) -> None:
    home, _, _ = calendars
    assert await ask(action="move") == "Error: unknown action"
    assert await ask() == "Error: unknown action"

    async def broken(*args: Any) -> list[CalendarEvent]:
        raise ConnectionError("down")

    monkeypatch.setattr(home, "async_get_events", broken)
    r = await ask(action="read")
    assert r == "Error: Calendar currently unreachable (ConnectionError)"
    assert is_error(r) and not is_error("Thu 2026-10-15: no events")


# ---------- the service of the assistant entry ----------


@pytest.fixture
async def assistant(hass: HomeAssistant, calendars, freezer) -> MockConfigEntry:
    freezer.move_to("2026-10-15 12:00:00+02:00")
    hass.config.language = "en"
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        options={"calendar": True, "calendar_list": ROWS, "user_name": "Sam"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def service(hass: HomeAssistant, **data: Any) -> Any:
    return await hass.services.async_call(
        DOMAIN, "calendar", data, blocking=True, return_response=True
    )


async def test_service_answers_announces_changes_and_refreshes(
    hass: HomeAssistant, assistant, calendars, monkeypatch
) -> None:
    events = async_capture_events(hass, "openvoicedisplay_calendar_changed")
    refreshed: list[ServiceCall] = []

    async def refresh(c: ServiceCall) -> None:
        refreshed.append(c)

    hass.services.async_register(DOMAIN, "refresh_calendar", refresh)
    r = await service(hass, action="add", title="Dentist", day="2026-10-20", time="9")
    assert r == {"result": "Added to Home: Tue 2026-10-20 09:00–10:00 Dentist"}
    await hass.async_block_till_done()
    assert len(events) == 1 and len(refreshed) == 1

    r = await service(hass, action="read", day="2026-10-20", until="", location=None)
    assert r == {"result": "Tue 2026-10-20:\nTue 2026-10-20 09:00–10:00 Dentist"}
    r = await service(hass, action="delete", query="cinema")  # an error: nothing announced
    assert r["result"].startswith("Error:")
    await hass.async_block_till_done()
    assert len(events) == 1 and len(refreshed) == 1


async def test_service_names_the_user_on_several_hits(
    hass: HomeAssistant, assistant, calendars
) -> None:
    home, work, _ = calendars
    home.events = [event("Meeting", at(16, 9), at(16, 10))]
    work.events = [event("Meeting", at(17, 9), at(17, 10), uid="m2")]
    r = await service(hass, action="change", query="meeting", time="11")
    assert r["result"].startswith("Error: Several matches, narrow down with day or ask Sam:")


async def test_service_without_response_and_unknown_action(
    hass: HomeAssistant, assistant, calendars
) -> None:
    home, _, _ = calendars
    await hass.services.async_call(
        DOMAIN, "calendar", {"action": "add", "title": "Gym", "day": "2026-10-20"}, blocking=True
    )
    assert [e.summary for e in home.events] == ["Gym"]
    with pytest.raises(vol.Invalid, match="action"):
        await service(hass, action="explode")
    for old in ({"aktion": "lesen"}, {"tag": "morgen"}, {"suche": "x"}):  # german-ok
        with pytest.raises(vol.Invalid):  # German field names are not accepted
            await service(hass, **old)


async def test_service_timeout_and_crash_answer_unreachable(
    hass: HomeAssistant, assistant, calendars, monkeypatch
) -> None:
    events = async_capture_events(hass, "openvoicedisplay_calendar_changed")

    async def crash(*args: Any, **kwargs: Any) -> str:
        raise RuntimeError("boom")

    monkeypatch.setattr(calendar_setup, "call", crash)
    assert await service(hass, action="read") == {"result": "Calendar currently unreachable."}

    async def too_slow(*args: Any, **kwargs: Any) -> str:
        raise TimeoutError  # what the 60 s limit raises (time is frozen here)

    monkeypatch.setattr(calendar_setup, "call", too_slow)
    r = await service(hass, action="add", title="A", day="2026-10-20")
    assert r == {"result": "Calendar currently unreachable."}
    await hass.async_block_till_done()
    assert len(events) == 1  # the fallback is no error answer, so it is announced


async def test_service_refuses_when_the_module_is_off(hass: HomeAssistant, assistant) -> None:
    hass.config_entries.async_update_entry(assistant, options={"calendar": False})
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError) as err:
        await service(hass, action="read")
    assert err.value.translation_key == "module_not_running"
    assert await hass.config_entries.async_unload(assistant.entry_id)
    with pytest.raises(ServiceValidationError):
        await service(hass, action="read")
