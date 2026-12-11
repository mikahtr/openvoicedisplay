"""Calendar port: the one way the calendar tool reads and writes events.

The default adapter works on the calendar entities of Home Assistant (`calendar_ha.py`). A module
with better data registers its own adapter in CALENDAR_PORT (an extension may). Both hand
the tool the same event shape, so the tool logic exists once.

Other modules add named actions to the calendar tool through CALENDAR_ACTIONS."""

import datetime as dt
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN, EVENT_CALENDAR_CHANGED, SERVICE_REFRESH_CALENDAR
from ..texts import text
from ..timeutil import weekday_short

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class CalendarEvent:
    """One appointment. `ref` is the adapter's handle to change or delete it."""

    title: str
    start: dt.datetime  # local; all-day: midnight of the first day
    end: dt.datetime  # all-day: midnight after the last day
    all_day: bool
    calendar: str
    location: str = ""
    series: bool = False
    ref: Any = None

    def text(self, with_calendar: bool = False, language: str | None = None) -> str:
        s = weekday_short(self.start.weekday(), language) + " " + self.start.date().isoformat()
        if self.all_day:
            last = (self.end - dt.timedelta(days=1)).date()
            s += (
                text(language, "calendar.all_day")
                if last <= self.start.date()
                else "–" + weekday_short(last.weekday(), language) + " " + last.isoformat()  # noqa: RUF001
            )
        else:
            s += " " + self.start.strftime("%H:%M") + "–" + self.end.strftime("%H:%M")  # noqa: RUF001
        s += " " + self.title + (" (" + self.location + ")" if self.location else "")
        if with_calendar:
            series = text(language, "calendar.series") if self.series else ""
            s += " [" + self.calendar + series + "]"
        return s


@dataclass(frozen=True)
class EventFields:
    """What to write. A new event has all of it; on a change None means unchanged. `start` and
    `end` are days for an all-day event, else aware datetimes."""

    title: str | None = None
    start: dt.date | dt.datetime | None = None
    end: dt.date | dt.datetime | None = None
    all_day: bool = False
    location: str | None = None
    notes: str | None = None


class CalendarPort(Protocol):
    async def events(
        self, first: dt.date, last: dt.date, writable_only: bool = False
    ) -> list[CalendarEvent]:
        """Events of the days first..last (inclusive) in time order; writable_only leaves out the
        calendars the assistant never changes."""
        ...

    async def add(
        self, calendar: str | None, fields: EventFields, description: str
    ) -> CalendarEvent:
        """New event in the calendar of that name (else the default one). `description` names
        the write for undo."""
        ...

    async def change(
        self, event: CalendarEvent, fields: EventFields, description: str
    ) -> CalendarEvent:
        """Change an event (a series: only this occurrence); returns its new state."""
        ...

    async def delete(self, event: CalendarEvent, description: str) -> None:
        """Delete an event (a series: only this occurrence)."""
        ...

    async def undo(self, backup_id: str | None, language: str | None) -> str:
        """Reverse the last write (or that of `backup_id`); the answer text for the user."""
        ...


CALENDAR_PORT = HassKey[CalendarPort](f"{DOMAIN}_calendar_port")


def calendar_port(hass: HomeAssistant, fallback: CalendarPort) -> CalendarPort:
    """The registered adapter, else `fallback` (the Home Assistant one)."""
    return hass.data.get(CALENDAR_PORT) or fallback


@dataclass(frozen=True)
class CalendarAction:
    """An action another module adds to the calendar tool. The handler gets the tool arguments
    and answers with text; `changes_calendar`: a successful answer means the calendar changed."""

    handler: Callable[[dict[str, str]], Awaitable[str]]
    changes_calendar: bool = False


CALENDAR_ACTIONS = HassKey[dict[str, CalendarAction]](f"{DOMAIN}_calendar_actions")


def calendar_actions(hass: HomeAssistant) -> dict[str, CalendarAction]:
    return hass.data.get(CALENDAR_ACTIONS) or {}


def register_calendar_action(
    hass: HomeAssistant, entry: ConfigEntry, name: str, action: CalendarAction
) -> None:
    """Offer `name` as an action of the calendar tool until the entry unloads."""
    hass.data.setdefault(CALENDAR_ACTIONS, {})[name] = action

    def forget() -> None:
        calendar_actions(hass).pop(name, None)

    entry.async_on_unload(forget)


async def announce_change(hass: HomeAssistant) -> None:
    """The calendar changed: tell listeners and refresh the calendar sensor."""
    hass.bus.async_fire(EVENT_CALENDAR_CHANGED)
    if hass.services.has_service(DOMAIN, SERVICE_REFRESH_CALENDAR):
        try:
            await hass.services.async_call(DOMAIN, SERVICE_REFRESH_CALENDAR, blocking=True)
        except Exception as err:  # continue_on_error
            _LOGGER.warning("Calendar refresh failed: %s", err)
