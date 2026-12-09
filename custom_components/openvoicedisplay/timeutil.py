"""Time helpers shared by the assistant modules: evening day, windows, and the date words of the
calendar tool and extensions (text -> date, time).

Date words ("tomorrow", a weekday, 17.10., 3 March, next week ...) are resolved here, not by the
model. The words themselves are language data in ``lang/<language>.json`` (section ``calendar``);
error texts are in ``texts/``.
"""

import datetime as dt
import re
from typing import Any

from homeassistant.util import dt as dt_util

from .resources import lang_data
from .texts import text

EVENING_ROLLOVER_HOURS = (
    4  # after midnight the evening still belongs to the day before (until 3:00)
)


def evening_day(now: dt.datetime) -> dt.date:
    """Date of the evening `now` belongs to (00:30 is still the day before); tomorrow = this + 1."""
    return (now - dt.timedelta(hours=EVENING_ROLLOVER_HOURS)).date()


def in_window(now: dt.time, start: dt.time, end: dt.time) -> bool:
    """`now` is within start..end; the window may cross midnight (21:00-03:00).
    start == end is an empty window: never."""
    return start <= now < end if start <= end else now >= start or now < end


# German names, lower case, Monday first (an extension may read German texts)
WEEKDAYS: list[str] = lang_data("de", "calendar")["weekdays"]


def _words(language: str | None) -> dict[str, Any]:
    """Date words of ``language`` (none: German)."""
    return lang_data(language or "de", "calendar")


class CalendarError(Exception):
    """Error text for the model; the tool answers "Error: <text>" in the user's language."""


def tz() -> dt.tzinfo:
    """HA's time zone."""
    return dt_util.get_default_time_zone()


def weekday_short(index: int, language: str | None) -> str:
    """Short weekday name (0 = Monday) in ``language``."""
    return text(language, f"calendar.weekday_short.{index}")


def parse_date(value: str | None, today: dt.date, language: str | None = None) -> dt.date | None:
    """One day from text. None if empty."""
    t = (value or "").strip().lower()
    if not t:
        return None
    data = _words(language)
    weekdays, months = data["weekdays"], data["months"]
    t = re.sub(data["leading_words"], "", t)
    if t == data["today"]:
        return today
    if t == data["tomorrow"]:
        return today + dt.timedelta(days=1)
    if t == data["day_after_tomorrow"]:
        return today + dt.timedelta(days=2)
    m = re.fullmatch(data["in_n_days"], t)
    if m:
        n = data["number_words"].get(m.group(1)) or int(m.group(1))
        week = m.group(2).startswith(data["week_word"])
        return today + dt.timedelta(days=n * (7 if week else 1))
    m = re.fullmatch(
        data["weekday_prefix"] + "(" + "|".join(weekdays) + ")" + data["weekday_suffix"], t
    )
    if m:
        target = weekdays.index(m.group(2))
        days = (target - today.weekday()) % 7 or 7  # always the next one, never today
        if data["week_word"] in t:
            days += 7
        return today + dt.timedelta(days=days)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.fullmatch(r"(\d{1,2})\.\s*(\d{1,2})\.?(?:\s*(\d{2,4}))?", t) or re.fullmatch(
        r"(\d{1,2})\.?\s*(" + "|".join(months) + r")(?:\s*(\d{4}))?", t
    )
    if m:
        day = int(m.group(1))
        mon = int(m.group(2)) if m.group(2).isdigit() else months.index(m.group(2)) + 1
        if m.group(3):
            y = int(m.group(3))
            return dt.date(y + 2000 if y < 100 else y, mon, day)
        d = dt.date(today.year, mon, day)
        return d if d >= today else dt.date(today.year + 1, mon, day)
    raise CalendarError(text(language, "calendar.date_not_understood", text=str(value)))


def parse_range(
    value: str | None, until: str | None, today: dt.date, language: str | None = None
) -> tuple[dt.date, dt.date]:
    """Day or period to read: (from, until) inclusive."""
    data = _words(language)
    t = (value or "").strip().lower()
    start: Any
    if t in ("", data["today"]):
        start = today
    elif t in data["this_week"]:
        return today, today + dt.timedelta(days=6 - today.weekday())
    elif t == data["next_week"]:
        mo = today + dt.timedelta(days=7 - today.weekday())
        return mo, mo + dt.timedelta(days=6)
    elif t in data["weekend"]:
        sa = today + dt.timedelta(days=(5 - today.weekday()) % 7)
        return (today if today.weekday() == 6 else sa), sa + dt.timedelta(days=1)
    elif t in data["next_days"]:
        return today, today + dt.timedelta(days=6)
    else:
        start = parse_date(value, today, language)
    end: Any = parse_date(until, today, language) if until else start
    if end < start:
        raise CalendarError(text(language, "calendar.range_before_start"))
    return start, end


def parse_time_of_day(value: str | None, language: str | None = None) -> dt.time | None:
    t = (value or "").strip().lower().replace(_words(language)["clock_word"], "").strip()
    if not t:
        return None
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?", t)
    if not m or int(m.group(1)) > 23 or int(m.group(2) or 0) > 59:
        raise CalendarError(text(language, "calendar.time_not_understood", text=str(value)))
    return dt.time(int(m.group(1)), int(m.group(2) or 0))
