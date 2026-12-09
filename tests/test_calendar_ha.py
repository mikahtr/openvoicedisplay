"""Calendar port, Home Assistant adapter: a real calendar entity in the test hass."""

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from homeassistant.components.calendar import (
    DATA_COMPONENT,
    CalendarEntity,
    CalendarEntityFeature,
    CalendarEvent,
)
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import DOMAIN
from custom_components.openvoicedisplay.data_sources.calendar_ha import HaCalendar
from custom_components.openvoicedisplay.data_sources.calendar_port import EventFields
from custom_components.openvoicedisplay.timeutil import CalendarError

BERLIN = ZoneInfo("Europe/Berlin")
ALL = (
    CalendarEntityFeature.CREATE_EVENT
    | CalendarEntityFeature.DELETE_EVENT
    | CalendarEntityFeature.UPDATE_EVENT
)


class FakeCalendar(CalendarEntity):
    """A calendar that keeps its events in a list, as a real integration keeps them in a store."""

    def __init__(self, name: str, features: CalendarEntityFeature = ALL) -> None:
        self._attr_name = name
        self._attr_supported_features = features
        self.events: list[CalendarEvent] = []
        self.calls: list[tuple[str, Any]] = []
        self._next = 0

    @property
    def event(self) -> CalendarEvent | None:
        return None

    async def async_get_events(self, hass, start_date, end_date) -> list[CalendarEvent]:
        return [
            e
            for e in self.events
            if e.end_datetime_local > start_date and e.start_datetime_local < end_date
        ]

    async def async_create_event(self, **kwargs: Any) -> None:
        self.calls.append(("create", kwargs))
        self._next += 1
        self.events.append(
            CalendarEvent(
                start=kwargs["dtstart"],
                end=kwargs["dtend"],
                summary=kwargs["summary"],
                description=kwargs.get("description"),
                location=kwargs.get("location"),
                uid=f"uid{self._next}",
            )
        )

    async def async_delete_event(self, uid, recurrence_id=None, recurrence_range=None) -> None:
        self.calls.append(("delete", uid))
        self.events = [e for e in self.events if e.uid != uid]

    async def async_update_event(self, uid, event, recurrence_id=None, recurrence_range=None):
        self.calls.append(("update", uid))
        old = next(e for e in self.events if e.uid == uid)
        new = CalendarEvent(
            start=event["dtstart"],
            end=event["dtend"],
            summary=event["summary"],
            description=event.get("description"),
            location=event.get("location"),
            uid=uid,
        )
        self.events[self.events.index(old)] = new


def at(day: int, h: int, m: int = 0) -> dt.datetime:
    return dt.datetime(2026, 10, day, h, m, tzinfo=BERLIN)


async def make(
    hass: HomeAssistant, rows: list[dict[str, Any]], *calendars: FakeCalendar
) -> tuple[HaCalendar, list[FakeCalendar]]:
    await hass.config.async_set_time_zone("Europe/Berlin")
    assert await async_setup_component(hass, "calendar", {})
    await hass.data[DATA_COMPONENT].async_add_entities(list(calendars))
    entry = MockConfigEntry(domain=DOMAIN, options={"calendar_list": rows})
    entry.add_to_hass(hass)
    return HaCalendar(hass, entry), list(calendars)


def fields(title: str = "Dentist", day: int = 20, hour: int = 9) -> EventFields:
    return EventFields(title=title, start=at(day, hour), end=at(day, hour + 1))


async def test_events_of_all_calendars_in_time_order(hass: HomeAssistant) -> None:
    home, work = FakeCalendar("Home"), FakeCalendar("Work")
    home.events = [
        CalendarEvent(at(20, 14), at(20, 15), "Call", location="Office\nsecond line", uid="a"),
        CalendarEvent(dt.date(2026, 10, 20), dt.date(2026, 10, 21), "Holiday", uid="b"),
    ]
    work.events = [CalendarEvent(at(20, 9), at(20, 10), "Standup", rrule="FREQ=DAILY", uid="c")]
    port, _ = await make(hass, [], home, work)

    found = await port.events(dt.date(2026, 10, 20), dt.date(2026, 10, 20))

    assert [(e.title, e.calendar, e.all_day, e.series) for e in found] == [
        ("Holiday", "Home", True, False),
        ("Standup", "Work", False, True),
        ("Call", "Home", False, False),
    ]
    assert found[0].start == at(20, 0) and found[0].end == at(21, 0)
    assert found[2].location == "Office"
    assert found[2].text(True, "en") == "Tue 2026-10-20 14:00–15:00 Call (Office) [Home]"  # noqa: RUF001


async def test_read_only_calendar_is_read_but_not_searched(hass: HomeAssistant) -> None:
    home, holidays = FakeCalendar("Home"), FakeCalendar("Holidays")
    holidays.events = [CalendarEvent(at(20, 0), at(20, 23), "Fest", uid="h")]
    port, _ = await make(hass, [{"entity": "calendar.holidays", "read_only": True}], home, holidays)
    day = dt.date(2026, 10, 20)

    assert [e.title for e in await port.events(day, day)] == ["Fest"]
    assert await port.events(day, day, writable_only=True) == []


async def test_add_goes_to_default_calendar_else_named_else_first_writable(
    hass: HomeAssistant,
) -> None:
    home, work, holidays = FakeCalendar("Home"), FakeCalendar("Work"), FakeCalendar("Holidays")
    rows = [
        {"entity": "calendar.holidays", "read_only": True, "default": True},
        {"entity": "calendar.work", "default": True},
    ]
    port, _ = await make(hass, rows, home, work, holidays)

    added = await port.add(None, fields(), "Added")
    assert added.calendar == "Work" and [e.summary for e in work.events] == ["Dentist"]
    assert added.start == at(20, 9) and added.end == at(20, 10)
    await port.add("HOME", fields("Run"), "Added")  # name: any case
    assert [e.summary for e in home.events] == ["Run"]
    await port.add("Holidays", fields("Nope"), "Added")  # read-only: the default instead
    assert holidays.events == [] and len(work.events) == 2


async def test_add_without_default_uses_first_writable_and_all_day_keeps_days(
    hass: HomeAssistant,
) -> None:
    only_read = FakeCalendar("Plain", CalendarEntityFeature(0))
    home = FakeCalendar("Home")
    port, _ = await make(hass, [], only_read, home)

    day = dt.date(2026, 10, 20)
    added = await port.add(
        None, EventFields("Trip", day, day + dt.timedelta(days=1), True, "Rome", "notes"), "Added"
    )

    assert added.all_day and added.start == at(20, 0) and added.location == "Rome"
    assert home.events[0].start == day and home.events[0].description == "notes"
    assert only_read.events == []


async def test_add_without_writable_calendar_fails(hass: HomeAssistant) -> None:
    port, _ = await make(hass, [], FakeCalendar("Plain", CalendarEntityFeature(0)))
    with pytest.raises(CalendarError):
        await port.add(None, fields(), "Added")


async def test_change_keeps_what_is_not_given_and_undo_restores(hass: HomeAssistant) -> None:
    home = FakeCalendar("Home")
    home.events = [CalendarEvent(at(20, 9), at(20, 10), "Dentist", "Bring card", "Clinic", uid="a")]
    port, _ = await make(hass, [], home)
    day = dt.date(2026, 10, 20)
    (event,) = await port.events(day, day)

    after = await port.change(
        event, EventFields(start=at(21, 11), end=at(21, 12), location="Town"), "Changed"
    )

    assert after.start == at(21, 11) and after.location == "Town" and after.title == "Dentist"
    (stored,) = home.events
    assert (stored.summary, stored.description, stored.start) == (
        "Dentist",
        "Bring card",
        at(21, 11),
    )
    assert await port.undo(None, "en") == "Undone: Changed"
    assert home.events[0].start == at(20, 9) and home.events[0].location == "Clinic"


async def test_delete_then_undo_recreates_the_event(hass: HomeAssistant) -> None:
    home = FakeCalendar("Home")
    home.events = [CalendarEvent(at(20, 9), at(20, 10), "Dentist", uid="a")]
    port, _ = await make(hass, [], home)
    day = dt.date(2026, 10, 20)
    (event,) = await port.events(day, day)

    await port.delete(event, "Deleted: Dentist")
    assert home.events == []
    assert await port.undo(None, "en") == "Undone: Deleted: Dentist"
    assert [(e.summary, e.start) for e in home.events] == [("Dentist", at(20, 9))]


async def test_undo_of_add_deletes_the_new_event(hass: HomeAssistant) -> None:
    home = FakeCalendar("Home")
    port, _ = await make(hass, [], home)
    await port.add(None, fields(), "Added: Dentist")
    assert await port.undo(None, "en") == "Undone: Added: Dentist"
    assert home.events == []


async def test_undo_only_once_and_never_with_an_id(hass: HomeAssistant) -> None:
    home = FakeCalendar("Home")
    port, _ = await make(hass, [], home)
    with pytest.raises(CalendarError, match="Nothing to undo"):
        await port.undo(None, "en")
    await port.add(None, fields(), "Added")
    with pytest.raises(CalendarError, match="ID abc"):
        await port.undo("abc", "en")
    await port.undo(None, "en")
    with pytest.raises(CalendarError, match="Nothing to undo"):
        await port.undo(None, "en")


async def test_calendar_without_the_feature_is_read_only_for_that_action(
    hass: HomeAssistant,
) -> None:
    home = FakeCalendar("Home", CalendarEntityFeature.CREATE_EVENT)
    home.events = [CalendarEvent(at(20, 9), at(20, 10), "Dentist", uid="a")]
    port, _ = await make(hass, [], home)
    day = dt.date(2026, 10, 20)
    (event,) = await port.events(day, day)

    with pytest.raises(CalendarError, match="Home is read-only"):
        await port.delete(event, "Deleted")
    with pytest.raises(CalendarError, match="Home is read-only"):
        await port.change(event, EventFields(title="x"), "Changed")
    assert len(home.events) == 1 and home.calls == []
