# ruff: noqa: E501, RUF001
"""Good-night module: pure wake-up logic."""

import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from homeassistant.util import dt as dt_util

from custom_components.openvoicedisplay.assistant.good_night.logic import (
    Leads,
    add_sample,
    category,
    event_from,
    first_event,
    learned,
    mentions_alarm,
    suggestion,
    tomorrow_alarm,
)
from custom_components.openvoicedisplay.timeutil import evening_day

TZ = ZoneInfo("Europe/Berlin")
L = Leads(
    online=dt.timedelta(hours=1),
    unknown=dt.timedelta(hours=2),
    place=dt.timedelta(hours=2, minutes=30),
)
NA = dt.time(13, 0)
EARLIEST = dt.time(5, 0)


@pytest.fixture(autouse=True)
def berlin():
    old = dt_util.get_default_time_zone()
    dt_util.set_default_time_zone(TZ)
    yield
    dt_util.set_default_time_zone(old)


def t(s):
    return dt.datetime.fromisoformat(s).replace(tzinfo=TZ)


def ev(**kw):
    e = {
        "title": "X",
        "start": t("2026-10-19T09:00"),
        "all_day": False,
        "location": "",
        "calendar": "Uni",
        "url": "",
        "description": "",
    }
    e.update(kw)
    return e


def test_suggestion_rounds_down_to_quarter():  # 09:37 unknown -> 07:37 -> 07:30
    assert suggestion(ev(start=t("2026-10-19T09:37")), L, NA, EARLIEST) == dt.time(7, 30)


def test_suggestion_online():  # meeting link in URL property, no place
    e = ev(start=t("2026-10-19T09:00"), url="https://example.zoom.us/j/1")
    assert suggestion(e, L, NA, EARLIEST) == dt.time(8, 0)


def test_suggestion_place():
    e = ev(start=t("2026-10-19T10:00"), location="Main Station")
    assert suggestion(e, L, NA, EARLIEST) == dt.time(7, 30)


def test_no_suggestion_from_no_alarm_after():
    assert suggestion(ev(start=t("2026-10-19T13:00")), L, NA, EARLIEST) is None
    assert suggestion(ev(start=t("2026-10-19T16:00")), L, NA, EARLIEST) is None


def test_no_suggestion_without_event():
    assert suggestion(None, L, NA, EARLIEST) is None


def test_suggestion_never_before_five():
    assert suggestion(ev(start=t("2026-10-19T06:00")), L, NA, EARLIEST) == dt.time(5, 0)


def test_no_suggestion_for_an_appointment_before_five():
    assert suggestion(ev(start=t("2026-10-19T01:00")), L, NA, EARLIEST) is None
    assert suggestion(ev(start=t("2026-10-19T04:59")), L, NA, EARLIEST) is None
    assert suggestion(ev(start=t("2026-10-19T05:00")), L, NA, EARLIEST) == dt.time(5, 0)


def test_category_other_urls_are_not_online():
    e = ev(
        description="Quelle: Mail von gmx.de vom 16.10. – „Termin“\nhttps://example.org/info",  # german-ok
        url="https://example.org",
    )
    assert category(e) == "unknown"


def test_category_meeting_link_in_description_with_place_is_place():
    assert (
        category(ev(location="Room S05", description="https://teams.microsoft.com/l/x")) == "place"
    )


def test_category_location_is_meeting_link():
    assert category(ev(location="https://meet.google.com/abc")) == "online"


def test_category_real_address_with_meeting_link_is_place():
    assert category(ev(location="Room S05, https://zoom.us/j/1")) == "place"
    assert category(ev(location="https://zoom.us/j/1 https://meet.jit.si/x")) == "online"


def test_category_location_is_meeting_word():
    assert category(ev(location=" Zoom ", description="https://zoom.us/j/1")) == "online"
    assert category(ev(location="Online")) == "online"


def test_category_host_must_match_whole_domain():
    assert category(ev(url="https://notzoom.us/j/1")) == "unknown"


def test_first_event_skips_all_day_and_excluded():
    events = [
        ev(title="holiday", start=t("2026-10-19T00:00"), all_day=True),
        ev(title="read-only", start=t("2026-10-19T07:00"), calendar="Holidays"),
        ev(title="other day", start=t("2026-10-20T08:00")),
        ev(title="late", start=t("2026-10-19T11:00")),
        ev(title="real", start=t("2026-10-19T09:00")),
    ]
    first = first_event(events, dt.date(2026, 10, 19), {"Holidays"})
    assert first and first["title"] == "real"
    assert first_event([], dt.date(2026, 10, 19), ()) is None


def test_evening_day_rolls_over_at_four():
    assert evening_day(t("2026-10-19T00:30")) == dt.date(2026, 10, 18)
    assert evening_day(t("2026-10-19T04:00")) == dt.date(2026, 10, 19)


def test_mentions_alarm_de_and_en():
    assert mentions_alarm("Licht aus, Wecker brauch ich nicht", "de")  # german-ok
    assert mentions_alarm("weck mich um 7", "de")  # german-ok
    assert not mentions_alarm("Licht aus", "de")  # german-ok
    assert not mentions_alarm("Weckglas holen", "de")  # german-ok (whole words only)
    assert mentions_alarm("no alarm tomorrow", "en")
    assert not mentions_alarm(None, "en")


def test_learned_median_after_three_samples():
    s: list[int] = []
    for m in (90, 400, 120, 10, 100):
        s = add_sample(s, m)
    assert s == [90, 120, 100] and learned(s) == dt.timedelta(minutes=100)
    assert learned([90, 120]) is None


def test_add_sample_keeps_last_ten():
    s: list[int] = []
    for m in range(20, 35):
        s = add_sample(s, m)
    assert s == list(range(25, 35))


def test_tomorrow_alarm_after_midnight_is_same_day():  # now 00:30 on the 19th, alarm 07:00 on the 19th
    alarms = [t("2026-10-19T07:00"), t("2026-10-19T06:30"), t("2026-10-20T05:00")]
    assert tomorrow_alarm(alarms, t("2026-10-19T00:30")) == dt.time(6, 30)


def test_tomorrow_alarm_evening_and_none():
    alarms = [t("2026-10-19T07:00"), t("2026-10-20T05:00")]
    assert tomorrow_alarm(alarms, t("2026-10-18T21:00")) == dt.time(7, 0)
    assert tomorrow_alarm([t("2026-10-21T07:00")], t("2026-10-18T21:00")) is None


def test_event_from_ha_event():
    e = event_from(
        {
            "summary": "Dentist",
            "start": "2026-10-19T09:00:00+02:00",
            "end": "2026-10-19T10:00:00+02:00",
            "location": "Main Street",
            "description": None,
            "calendar": "Work",
            "url": "https://zoom.us/j/1",
        }
    )
    assert e["title"] == "Dentist" and e["start"] == t("2026-10-19T09:00") and not e["all_day"]
    assert e["description"] == "" and e["url"] == "https://zoom.us/j/1" and e["calendar"] == "Work"


def test_event_from_date_only_start_is_all_day():
    e = event_from({"summary": "Holiday", "start": "2026-10-19", "end": "2026-10-20"})
    assert e["all_day"] and e["start"] == t("2026-10-19T00:00") and e["url"] == ""


def test_earliest_wake_time_is_an_argument():
    e = ev(start=t("2026-10-19T08:00"), url="https://example.zoom.us/j/1")
    assert suggestion(e, L, NA, dt.time(7, 30)) == dt.time(7, 30)  # lead would give 07:00
    assert suggestion(ev(start=t("2026-10-19T06:00")), L, NA, dt.time(7, 0)) is None
