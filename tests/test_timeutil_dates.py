# ruff: noqa: E501  (German test data lines carry a german-ok marker)
"""Date words of the calendar tool (dates, ranges, times of day)."""

import datetime as dt

import pytest

from custom_components.openvoicedisplay.timeutil import (
    WEEKDAYS,
    CalendarError,
    parse_date,
    parse_range,
    parse_time_of_day,
    weekday_short,
)

TODAY = dt.date(2026, 10, 15)  # Thursday


def d(m: int, t: int, j: int = 2026) -> dt.date:
    return dt.date(j, m, t)


def test_konstanten() -> None:
    assert WEEKDAYS[0] == "montag" and WEEKDAYS[6] == "sonntag" and len(WEEKDAYS) == 7  # german-ok
    assert [weekday_short(i, "de") for i in range(7)] == ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
    assert [weekday_short(i, "en") for i in range(3)] == ["Mon", "Tue", "Wed"]


@pytest.mark.parametrize(
    ("text", "erwartet"),
    [
        ("", None),
        (None, None),
        ("  ", None),
        ("heute", TODAY),  # german-ok
        ("Heute", TODAY),  # german-ok
        ("am heute", TODAY),  # german-ok
        ("morgen", d(10, 16)),  # german-ok
        ("übermorgen", d(10, 17)),  # german-ok
        ("in 3 tagen", d(10, 18)),  # german-ok
        ("in einer woche", d(10, 22)),  # german-ok
        ("in zwei wochen", d(10, 29)),  # german-ok
        ("in einem tag", d(10, 16)),  # german-ok
        ("donnerstag", d(10, 22)),  # never today german-ok
        ("Freitag", d(10, 16)),  # german-ok
        ("am samstag", d(10, 17)),  # german-ok
        ("nächsten montag", d(10, 19)),  # german-ok
        ("dieser sonntag", d(10, 18)),  # german-ok
        ("freitag nächste woche", d(10, 23)),  # german-ok
        ("montag in einer woche", d(10, 26)),  # german-ok
        ("2026-12-24", d(12, 24)),
        ("17.10.", d(10, 17)),
        ("17.10", d(10, 17)),
        ("1.3.", d(3, 1, 2027)),  # past → next year
        ("15.10.", TODAY),
        ("14.10.", d(10, 14, 2027)),
        ("17.10.27", d(10, 17, 2027)),
        ("17.10.2028", d(10, 17, 2028)),
        ("3. märz", d(3, 3, 2027)),  # german-ok
        ("3 März", d(3, 3, 2027)),  # german-ok
        ("24. dezember 2030", d(12, 24, 2030)),
        ("den 1. november", d(11, 1)),
        ("bis 2.11.", d(11, 2)),
    ],
)
def test_datum(text: str | None, erwartet: dt.date | None) -> None:
    assert parse_date(text, TODAY) == erwartet


def test_datum_unverstanden() -> None:
    with pytest.raises(CalendarError) as err:
        parse_date("irgendwann", TODAY, "de")
    assert (
        str(err.value)
        == (
            "Datum nicht verstanden: „irgendwann“ (z. B. morgen, Samstag, 17.10., 3. März, 2026-10-17)"  # german-ok
        )
    )


def test_datum_ungueltig_ist_value_error() -> None:
    with pytest.raises(ValueError):
        parse_date("31.2.", TODAY, "de")


@pytest.mark.parametrize(
    ("text", "until", "erwartet"),
    [
        ("", None, (TODAY, TODAY)),
        ("heute", "", (TODAY, TODAY)),  # german-ok
        ("diese woche", None, (TODAY, d(10, 18))),  # german-ok
        ("die woche", None, (TODAY, d(10, 18))),  # german-ok
        ("nächste woche", None, (d(10, 19), d(10, 25))),  # german-ok
        ("Wochenende", None, (d(10, 17), d(10, 18))),  # german-ok
        ("am wochenende", None, (d(10, 17), d(10, 18))),  # german-ok
        ("die nächsten tage", None, (TODAY, d(10, 21))),  # german-ok
        ("morgen", "samstag", (d(10, 16), d(10, 17))),  # german-ok
        ("17.10.", None, (d(10, 17), d(10, 17))),
        ("heute", "übermorgen", (TODAY, d(10, 17))),  # german-ok
    ],
)
def test_zeitraum(text: str, until: str | None, erwartet: tuple[dt.date, dt.date]) -> None:
    assert parse_range(text, until, TODAY) == erwartet


def test_weekend_on_sunday_and_saturday() -> None:
    sunday, saturday = d(10, 18), d(10, 17)
    assert parse_range("wochenende", None, sunday) == (  # german-ok
        sunday,
        d(10, 24) + dt.timedelta(days=1),
    )  # german-ok
    assert parse_range("wochenende", None, saturday) == (saturday, sunday)  # german-ok


def test_period_until_before_start() -> None:
    with pytest.raises(CalendarError, match=r"^„bis“ liegt vor dem Starttag$"):  # german-ok
        parse_range("samstag", "freitag", TODAY, "de")  # german-ok


@pytest.mark.parametrize(
    ("text", "erwartet"),
    [
        ("", None),
        (None, None),
        ("uhr", None),  # german-ok
        ("9", dt.time(9)),
        ("9 Uhr", dt.time(9)),  # german-ok
        ("09:30", dt.time(9, 30)),
        ("14.15", dt.time(14, 15)),
        ("23:59", dt.time(23, 59)),
    ],
)
def test_time_of_day(text: str | None, erwartet: dt.time | None) -> None:
    assert parse_time_of_day(text) == erwartet


@pytest.mark.parametrize("text", ["24:00", "9:60", "halb drei", "9:5"])
def test_time_of_day_not_understood(text: str) -> None:
    with pytest.raises(CalendarError) as err:
        parse_time_of_day(text, "de")
    assert str(err.value) == "Uhrzeit nicht verstanden: „" + text + "“ (HH:MM)"  # german-ok


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("today", TODAY),
        ("on tomorrow", d(10, 16)),
        ("day after tomorrow", d(10, 17)),
        ("in 3 days", d(10, 18)),
        ("in two weeks", d(10, 29)),
        ("monday", d(10, 19)),
        ("next friday", d(10, 16)),
        ("thursday", d(10, 22)),
        ("monday next week", d(10, 26)),
        ("17 october", d(10, 17)),
        ("1 march", d(3, 1, 2027)),
        ("2026-12-24", d(12, 24)),
    ],
)
def test_english_date_words(text: str, expected: dt.date) -> None:
    assert parse_date(text, TODAY, "en") == expected


def test_english_ranges_and_times() -> None:
    assert parse_range("this week", None, TODAY, "en") == (TODAY, d(10, 18))
    assert parse_range("next week", None, TODAY, "en") == (d(10, 19), d(10, 25))
    assert parse_range("weekend", None, TODAY, "en") == (d(10, 17), d(10, 18))
    assert parse_range("the next few days", None, TODAY, "en") == (TODAY, d(10, 21))
    assert parse_time_of_day("9 o'clock", "en") == dt.time(9, 0)
    assert parse_time_of_day("9:30", "en") == dt.time(9, 30)


def test_german_words_are_not_read_in_english_and_the_default_stays_german() -> None:
    with pytest.raises(CalendarError):
        parse_date("morgen", TODAY, "en")  # german-ok
    assert parse_date("morgen", TODAY) == d(10, 16)  # german-ok
