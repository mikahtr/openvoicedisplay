"""Actions of the calendar tool (read, search, add, change, delete, undo). They work on the
calendar port only."""

import datetime as dt
import logging
import re
from typing import Any

from ...data_sources.calendar_port import CalendarEvent, CalendarPort, EventFields
from ...texts import text
from ...timeutil import (
    CalendarError,
    parse_date,
    parse_range,
    parse_time_of_day,
    tz,
    weekday_short,
)

_LOGGER = logging.getLogger(__name__)

SEARCH_DAYS = 365
MAX_LIST = 8


def matches(t: CalendarEvent, query: str | None) -> bool:
    w = [x for x in re.split(r"\W+", (query or "").lower()) if len(x) >= 2] or [
        (query or "").lower().strip()
    ]
    return all(x in t.title.lower() for x in w)


async def find(
    port: CalendarPort, a: dict[str, str], today: dt.date, language: str | None = None
) -> list[CalendarEvent]:
    if not a.get("query"):
        raise CalendarError(text(language, "calendar.query_missing"))
    day = parse_date(a.get("day"), today, language)
    start, end = (day, day) if day else (today, today + dt.timedelta(days=SEARCH_DAYS))
    found = [t for t in await port.events(start, end, writable_only=True) if matches(t, a["query"])]
    exact = [t for t in found if a["query"].lower().strip() in t.title.lower()]  # whole phrase
    return exact or found


def exactly_one(
    hits: list[CalendarEvent], a: dict[str, str], user: str, language: str | None = None
) -> CalendarEvent:
    if not hits:
        if a.get("day"):
            raise CalendarError(
                text(language, "calendar.not_found_day", query=a["query"], day=a["day"])
            )
        raise CalendarError(text(language, "calendar.not_found_year", query=a["query"]))
    if len(hits) > 1:
        listing = "\n".join(t.text(True, language) for t in hits[:MAX_LIST])
        raise CalendarError(text(language, "calendar.several", user=user, list=listing))
    return hits[0]


def times(
    day: Any,
    start_time: dt.time | None,
    end_time: dt.time | None,
    existing: CalendarEvent | None = None,
    language: str | None = None,
) -> Any:
    """New start/end. existing: the existing event (keeps its duration and missing parts)."""
    if existing and not day:
        day = existing.start.date()
    if existing and start_time is None and not existing.all_day:
        start_time = existing.start.time()
    if start_time is None:  # all-day
        return day, day + dt.timedelta(days=1), True
    s = dt.datetime.combine(day, start_time, tz())
    if end_time is not None:
        e = dt.datetime.combine(day, end_time, tz())
        if e <= s:
            raise CalendarError(text(language, "calendar.end_before_start"))
    else:
        e = s + (
            (existing.end - existing.start)
            if existing and not existing.all_day
            else dt.timedelta(hours=1)
        )
    return s, e, False


def _day_label(day: dt.date, language: str | None) -> str:
    return weekday_short(day.weekday(), language) + " " + day.isoformat()


async def _read(port: CalendarPort, a: dict[str, str], today: dt.date, language: str | None) -> str:
    start, end = parse_range(a.get("day"), a.get("until"), today, language)
    if (end - start).days > 31:
        raise CalendarError(text(language, "calendar.max_days"))
    found = await port.events(start, end)
    head = _day_label(start, language)
    if end != start:
        head += text(language, "calendar.range_to") + _day_label(end, language)
    if not found:
        return head + text(language, "calendar.no_events")
    return head + ":\n" + "\n".join(t.text(False, language) for t in found)


async def _search(
    port: CalendarPort, a: dict[str, str], today: dt.date, language: str | None
) -> str:
    found = await find(port, a, today, language)
    if not found:
        return text(language, "calendar.nothing_found")
    more = text(language, "calendar.more", n=len(found) - MAX_LIST) if len(found) > MAX_LIST else ""
    return "\n".join(t.text(True, language) for t in found[:MAX_LIST]) + more


async def _add(port: CalendarPort, a: dict[str, str], today: dt.date, language: str | None) -> str:
    if not a.get("title") or not a.get("day"):
        raise CalendarError(text(language, "calendar.title_day_needed"))
    s, e, all_day = times(
        parse_date(a["day"], today, language),
        parse_time_of_day(a.get("time"), language),
        parse_time_of_day(a.get("end"), language),
        language=language,
    )
    fields = EventFields(a["title"], s, e, all_day, a.get("location"), a.get("notes"))
    added = await port.add(
        a.get("calendar"), fields, text(language, "calendar.added_title", title=a["title"])
    )
    return text(language, "calendar.added", calendar=added.calendar) + added.text(False, language)


async def _delete(port: CalendarPort, t: CalendarEvent, only: str, language: str | None) -> str:
    deleted = text(language, "calendar.deleted") + t.text(True, language)
    await port.delete(t, deleted)
    return deleted + only


async def _change(
    port: CalendarPort,
    t: CalendarEvent,
    a: dict[str, str],
    today: dt.date,
    only: str,
    language: str | None,
) -> str:
    new_day = parse_date(a.get("new_day"), today, language)
    start_time = parse_time_of_day(a.get("time"), language)
    end_time = parse_time_of_day(a.get("end"), language)
    s = e = None
    all_day = t.all_day
    if new_day or start_time or end_time:
        if end_time and not start_time and not t.all_day:
            start_time = t.start.time()
        s, e, all_day = times(new_day, start_time, end_time, existing=t, language=language)
        if t.all_day and start_time is None:
            first = new_day or t.start.date()
            s, e = first, first + (t.end.date() - t.start.date())
    fields = EventFields(a.get("title"), s, e, all_day, a.get("location"), a.get("notes"))
    after = await port.change(
        t, fields, text(language, "calendar.changed") + t.text(True, language)
    )
    return text(
        language,
        "calendar.changed_answer",
        before=t.text(False, language),
        after=after.text(True, language),
        only=only,
    )


async def execute(
    port: CalendarPort,
    a: dict[str, str],
    today: dt.date,
    user: str,
    language: str | None = None,
) -> str:
    """One action; user: whom the model should ask on several hits (option user_name)."""
    action = a.get("action")
    if action == "read":
        return await _read(port, a, today, language)
    if action == "search":
        return await _search(port, a, today, language)
    if action == "add":
        return await _add(port, a, today, language)
    if action in ("change", "delete"):
        t = exactly_one(await find(port, a, today, language), a, user, language)
        only = text(language, "calendar.only_this") if t.series else ""
        if action == "delete":
            return await _delete(port, t, only, language)
        return await _change(port, t, a, today, only, language)
    if action == "undo":
        return await port.undo(a.get("id"), language)
    raise CalendarError(text(language, "calendar.unknown_action"))


def normalize(data: dict[str, Any]) -> dict[str, str]:
    """Tool arguments with empty and "None" values dropped, stripped."""
    return {k: str(v).strip() for k, v in data.items() if v not in (None, "", "None")}


async def call(
    port: CalendarPort,
    data: dict[str, Any],
    today: dt.date,
    user: str,
    language: str | None = None,
) -> str:
    """The answer text, errors as "Error: ..."."""
    try:
        answer = await execute(port, normalize(data), today, user, language)
    except CalendarError as e:
        answer = text(language, "calendar.error", message=str(e))
    except Exception as e:  # network, calendar server
        _LOGGER.warning("Calendar unreachable", exc_info=True)
        answer = text(language, "calendar.unreachable_error", error=type(e).__name__)
    return answer.strip()


def is_error(answer: str) -> bool:
    """Tool answer that reports an error (the marker word of any language)."""
    return answer.startswith(tuple(text(lang, "calendar.error_marker") for lang in ("de", "en")))
