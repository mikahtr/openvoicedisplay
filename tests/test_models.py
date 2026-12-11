"""Timer model and time resolution."""

from datetime import UTC, datetime

import pytest
from homeassistant.util import dt as dt_util

from custom_components.openvoicedisplay.timers.models import Kind, Status, Timer, resolve_at


@pytest.fixture(autouse=True)
def berlin():
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Berlin"))


def test_resolve_at_future_time_is_today() -> None:
    now = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)  # 07:00 Berlin
    assert resolve_at("08:30", now) == datetime(2026, 10, 15, 6, 30, tzinfo=UTC)


def test_resolve_at_past_time_is_tomorrow() -> None:
    now = datetime(2026, 10, 15, 5, 0, 30, tzinfo=UTC)  # 07:00:30 Berlin
    assert resolve_at("7:00", now) == datetime(2026, 10, 16, 5, 0, tzinfo=UTC)


def test_resolve_at_across_dst() -> None:
    now = datetime(2026, 10, 24, 20, 0, tzinfo=UTC)  # Sat 22:00 CEST, DST ends Sun 03:00
    assert resolve_at("07:00", now) == datetime(2026, 10, 25, 6, 0, tzinfo=UTC)  # 07:00 CET


def test_resolve_at_absolute_datetime() -> None:
    now = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)
    assert resolve_at("2026-10-20T09:15:00", now) == datetime(2026, 10, 20, 7, 15, tzinfo=UTC)


def test_resolve_at_rejects_garbage() -> None:
    with pytest.raises(ValueError):
        resolve_at("morgen früh", datetime(2026, 10, 15, tzinfo=UTC))  # german-ok


def test_timer_roundtrip() -> None:
    t0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)
    timer = Timer("id1", "dev1", Kind.ALARM, "Uni", t0, t0, t0, Status.SNOOZED)
    data = timer.as_dict(now=t0)
    assert data["kind"] == "alarm"
    assert data["status"] == "snoozed"
    assert data["expires"] == "2026-10-15T05:00:00+00:00"
    assert data["remaining"] == 0
    restored = Timer.from_dict({k: v for k, v in data.items() if k != "remaining"})
    assert restored == timer
    assert "announced" not in data and "mentioned" not in data  # only pending reminders have them


def test_pending_reminder_roundtrip() -> None:
    t0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)
    timer = Timer("id1", "dev1", Kind.REMINDER, "Milch", t0, t0, t0, Status.PENDING, t0, True)
    data = timer.as_dict()
    assert data["status"] == "pending"
    assert data["announced"] == "2026-10-15T05:00:00+00:00" and data["mentioned"] is True
    assert Timer.from_dict(data) == timer


def test_resolve_at_rejects_past_datetime() -> None:
    now = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)
    with pytest.raises(ValueError):
        resolve_at("2026-10-14T09:00:00", now)
