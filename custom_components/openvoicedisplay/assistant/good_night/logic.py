# ruff: noqa: E501
"""Wake-up rules of the good-night module: pure and synchronous, apart from HA's default time zone.

Python computes all times. The settings (leads, no-alarm time, earliest wake-up time) are parameters."""

import datetime as dt
import re
import statistics
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Any, Literal, TypedDict
from urllib.parse import urlparse

from ...resources import lang_data
from ...timeutil import evening_day, tz
from .const import (
    MEETING_HOSTS,
    QUARTER_MINUTES,
    SAMPLE_RANGE_MIN,
    SAMPLES_KEPT,
    SAMPLES_NEEDED,
)

URL = re.compile(r"https?://[^\s<>\"']+", re.I)


class Event(TypedDict):
    title: str
    start: dt.datetime
    all_day: bool
    location: str
    calendar: str
    url: str
    description: str


@dataclass(frozen=True)
class Leads:
    online: dt.timedelta
    unknown: dt.timedelta
    place: dt.timedelta


def event_from(event: dict[str, Any]) -> Event:
    """Event from a calendar event dict (calendar.get_events shape plus `calendar` and `url`);
    a start without a time is an all-day event."""
    raw = str(event["start"])
    all_day = len(raw) == 10
    start = (
        dt.datetime.combine(dt.date.fromisoformat(raw), dt.time(0))
        if all_day
        else dt.datetime.fromisoformat(raw)
    )
    if start.tzinfo is None:
        start = start.replace(tzinfo=tz())
    return {
        "title": str(event.get("summary") or ""),
        "start": start,
        "all_day": all_day,
        "location": str(event.get("location") or ""),
        "calendar": str(event.get("calendar") or ""),
        "url": str(event.get("url") or ""),
        "description": str(event.get("description") or ""),
    }


def first_event(events: Iterable[Event], day: dt.date, excluded: Collection[str]) -> Event | None:
    """Earliest non-all-day event starting on `day` whose calendar is not in `excluded`."""
    candidates = [
        e
        for e in events
        if not e["all_day"]
        and e["calendar"] not in excluded
        and e["start"].astimezone(tz()).date() == day
    ]
    return min(candidates, key=lambda e: e["start"], default=None)


def is_meeting_link(text: str) -> bool:
    """Any URL in `text` whose host is (a subdomain of) a known meeting service."""
    for url in URL.findall(text or ""):
        host = (urlparse(url).hostname or "").lower()
        if any(host == h or host.endswith("." + h) for h in MEETING_HOSTS):
            return True
    return False


def _meeting_words() -> set[str]:
    return {
        w.lower() for lang in ("de", "en") for w in lang_data(lang, "good_night")["meeting_words"]
    }


def category(event: Event) -> Literal["online", "unknown", "place"]:
    """ "place" = a real location; "online" = no other place and a meeting link (or a meeting word as location)."""
    location = event["location"].strip()
    is_word = location.lower() in _meeting_words()
    urls = URL.findall(location)
    link_only = (
        bool(urls)
        and not URL.sub("", location).strip(" ,;:-")
        and all(is_meeting_link(u) for u in urls)
    )
    if location and not is_word and not link_only:
        return "place"
    if is_word or any(is_meeting_link(s) for s in (event["url"], location, event["description"])):
        return "online"
    return "unknown"


def suggestion(
    event: Event | None,
    leads: Leads,
    no_alarm_after: dt.time,
    earliest: dt.time,
) -> dt.time | None:
    """Wake-up time for `event`: start minus lead, rounded down to the quarter hour, never before `earliest`."""
    if event is None:
        return None
    start = event["start"].astimezone(tz())
    at = start.timetz().replace(tzinfo=None)
    if at >= no_alarm_after or at < earliest:  # an alarm after the appointment is useless
        return None
    match category(event):
        case "online":
            lead = leads.online
        case "unknown":
            lead = leads.unknown
        case _:
            lead = leads.place
    target = start - lead
    if target.date() < start.date():
        return earliest
    return max(dt.time(target.hour, target.minute - target.minute % QUARTER_MINUTES), earliest)


def tomorrow_alarm(expiries: Iterable[dt.datetime], now: dt.datetime) -> dt.time | None:
    """Local time of the earliest alarm that falls on tomorrow (`evening_day(now) + 1`)."""
    tomorrow = evening_day(now) + dt.timedelta(days=1)
    times = [
        local.timetz().replace(tzinfo=None)
        for e in expiries
        if (local := e.astimezone(tz())).date() == tomorrow
    ]
    return min(times, default=None)


def mentions_alarm(sentence: str | None, language: str | None) -> bool:
    """Whole-word, case-insensitive match against the language's alarm words."""
    words = lang_data(language, "good_night")["alarm_words"]
    pattern = "|".join(re.escape(w) for w in words)
    return bool(re.search(rf"(?<!\w)(?:{pattern})(?!\w)", sentence or "", re.I))


def add_sample(samples: list[int], minutes: int) -> list[int]:
    """Append a learned lead in minutes (values outside 15...300 are ignored), keep the last 10."""
    low, high = SAMPLE_RANGE_MIN
    if not low <= minutes <= high:
        return samples
    return [*samples, minutes][-SAMPLES_KEPT:]


def learned(samples: list[int]) -> dt.timedelta | None:
    """Median of the samples once there are at least 3, else None."""
    if len(samples) < SAMPLES_NEEDED:
        return None
    return dt.timedelta(minutes=statistics.median(samples))
