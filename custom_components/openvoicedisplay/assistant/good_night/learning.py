"""Learning the user's real wake-up leads: the open suggestion and the samples of the store record.

Pure: the callers hold the store lock and pass the record (`d`) and the alarms."""

import datetime as dt
from typing import Any

from homeassistant.util import dt as dt_util

from ...timeutil import evening_day
from . import logic

# an alarm this young belongs to the turn that triggered the routine
SAME_TURN = dt.timedelta(minutes=2)
LEARN_UNTIL = dt.time(4, 0)  # the evening ends here (EVENING_ROLLOVER_HOURS)
KIND = "evening_alarm"  # the alarm question in proactive.py
PRIOR = 0.8  # the rule before anything is learned: ask whenever there is a suggestion


def features(category: str, wake: dt.time, day: dt.date) -> dict[str, str]:
    """The moment of an alarm question, most important first (proactive.py buckets)."""
    when = "early" if wake < dt.time(7) else "morning" if wake < dt.time(9) else "late"
    return {
        "category": category,
        "wake": when,
        "day": "weekend" if day.weekday() >= 5 else "weekday",
    }


def lead_minutes(start: dt.datetime, alarm: dt.datetime) -> int:
    """`start - alarm` in minutes: the lead the user really chose."""
    return round((start - alarm).total_seconds() / 60)


def open_record(
    now: dt.datetime,
    tomorrow: dt.date,
    first: logic.Event,
    category: str,
    wake: dt.time,
) -> dict[str, Any]:
    """The suggestion to learn from until the evening ends."""
    until = dt.datetime.combine(tomorrow, LEARN_UNTIL, tzinfo=now.tzinfo)
    return {
        "features": features(category, wake, tomorrow),
        "category": category,
        "start": first["start"].isoformat(),
        "suggested": wake.strftime("%H:%M"),
        "until": until.isoformat(),
        "at": dt_util.utcnow().isoformat(),
    }


def same_turn_sample(
    alarms: list[Any],
    now: dt.datetime,
    first: logic.Event,
    category: str,
) -> tuple[str, int, str] | None:
    """(category, lead, alarm id) of an alarm for tomorrow set moments ago (in the turn that
    triggered the routine)."""
    tomorrow = evening_day(now) + dt.timedelta(days=1)
    fresh = [
        t
        for t in alarms
        if dt_util.utcnow() - t.created <= SAME_TURN
        and t.expires.astimezone(now.tzinfo).date() == tomorrow
    ]
    if not fresh:
        return None
    alarm = min(fresh, key=lambda t: t.expires)
    return category, lead_minutes(first["start"], alarm.expires), alarm.id


def add_sample(d: dict[str, Any], category: str, minutes: int) -> None:
    d["samples"][category] = logic.add_sample(d["samples"].get(category, []), minutes)


def learn_open(d: dict[str, Any], alarms: list[Any], local: dt.tzinfo) -> str | None:
    """A new alarm for the suggested day before the evening ends: remember the lead it implies.
    Returns how the question ended: "acted", "declined" (the evening ended without an alarm)
    or None (still open, or nothing was asked)."""
    pending = d["open"]
    if pending is None:
        return None
    if dt_util.utcnow() > dt.datetime.fromisoformat(pending["until"]):
        d["open"] = None
        return "declined"
    start = dt.datetime.fromisoformat(pending["start"])
    asked = dt.datetime.fromisoformat(pending["at"])
    new = [
        t
        for t in alarms
        if t.created > asked
        and t.expires.astimezone(local).date() == start.astimezone(local).date()
    ]
    if not new:
        return None
    minutes = lead_minutes(start, min(t.expires for t in new))
    add_sample(d, pending["category"], minutes)
    d["open"] = None
    return "acted"
