"""Prices of usage events, levels and the daily books."""

import pytest

from custom_components.openvoicedisplay.ai.pricing import checked_prices, event_usd
from custom_components.openvoicedisplay.costs.ledger import HISTORY_DAYS, Ledger, level_for

MINUTE = 0.0045


def usd(**data):
    return event_usd(data, [], MINUTE)


def test_tokens_cached_and_flex() -> None:
    event = {"model": "gpt-5.4-mini", "input_tokens": 1000, "cached_tokens": 400}
    assert usd(**event, output_tokens=100) == pytest.approx(
        (600 * 0.75 + 400 * 0.075 + 100 * 4.5) / 1e6
    )
    assert usd(**event, output_tokens=100, flex=True) == pytest.approx(
        (600 * 0.75 + 400 * 0.075 + 100 * 4.5) / 2e6
    )


def test_library_prices_openai_google_and_cached_tokens() -> None:
    openai = {"model": "gpt-4.1-mini", "input_tokens": 1000, "cached_tokens": 400}
    assert usd(**openai, output_tokens=100) == pytest.approx(
        (600 * 0.40 + 400 * 0.10 + 100 * 1.60) / 1e6
    )
    assert usd(model="gpt-4.1-mini-2025-04-14", input_tokens=1000) == pytest.approx(0.0004)
    assert usd(model="text-embedding-3-small", input_tokens=1_000_000) == pytest.approx(0.02)
    assert usd(model="gemini-2.5-flash", input_tokens=1000, output_tokens=100) == pytest.approx(
        (1000 * 0.30 + 100 * 2.50) / 1e6
    )
    assert usd(model="models/gemini-2.5-flash", input_tokens=1_000_000) == pytest.approx(0.30)
    assert usd(model="claude-haiku-4-5", input_tokens=1000, cached_tokens=1000) == pytest.approx(
        1000 * 0.10 / 1e6
    )


def test_price_row_wins_over_the_library() -> None:
    row = [{"model": "gpt-4.1-mini", "input": 9, "cached": 3, "output": 1}]
    event = {"model": "gpt-4.1-mini", "input_tokens": 1_000_000, "cached_tokens": 500_000}
    assert event_usd(event, row, MINUTE) == pytest.approx(6)
    assert usd(**event) == pytest.approx(0.25)


def test_longest_model_prefix_wins_and_unknown_has_no_price() -> None:
    prices = [
        {"model": "gpt-5", "input": 1, "cached": 1, "output": 1},
        {"model": "gpt-5.4-mini", "input": 2, "cached": 2, "output": 2},
    ]
    event = {"model": "gpt-5.4-mini-2026", "input_tokens": 1_000_000}
    assert event_usd(event, prices, MINUTE) == 2
    assert usd(model="other", input_tokens=5) is None
    assert usd(model="llama3.2:3b", input_tokens=5) is None  # local model
    assert usd(input_tokens=5) is None  # agent turn without a model name


def test_missing_cached_price_uses_the_input_price() -> None:
    prices = [{"model": "m", "input": 1.0, "cached": None, "output": 0}]
    assert event_usd({"model": "m", "input_tokens": 10, "cached_tokens": 4}, prices, 0) == 10 / 1e6


def test_speech_minutes_and_extra_fee() -> None:
    assert usd(model="gpt-transcribe", seconds=30) == pytest.approx(MINUTE / 2)
    assert usd(model="gpt-5.4-nano", input_tokens=0, extra_usd=0.01) == pytest.approx(0.01)


def test_checked_prices() -> None:
    assert checked_prices([{"model": " m ", "input": "1", "output": 2, "cached": None}]) == [
        {"model": "m", "input": 1.0, "output": 2.0}
    ]
    assert checked_prices([]) == []
    for bad in (
        "x", [{"model": "", "input": 1, "output": 1}], [{"model": "m", "input": 1}],
        [{"model": "m", "input": -1, "output": 1}], [{"model": "m", "input": "a", "output": 1}],
        [5],
    ):  # fmt: skip
        assert checked_prices(bad) is None


def test_levels_are_percent_of_the_limit() -> None:
    p = (15, 50, 100)
    assert [level_for(e, 2.0, p) for e in (0, 0.29, 0.3, 0.99, 1.0, 1.99, 2.0, 9)] == [
        "ok", "ok", "notice", "notice", "save", "save", "stop", "stop",
    ]  # fmt: skip


def test_ledger_books_per_source_and_keeps_unpriced_apart() -> None:
    ledger = Ledger()
    ledger.roll("2026-10-18", lambda usd: "ok")
    ledger.book("memory", "m", 0.25, {"input_tokens": 10, "cached_tokens": 2, "output_tokens": 3})
    ledger.book("memory", "m", 0.25, {"input_tokens": 1})
    ledger.book("speech", "x", 0.5, {"seconds": 12.34})
    ledger.book("agent", "mystery", None, {"input_tokens": 7})
    assert ledger.usd == 1.0
    assert ledger.sources["memory"] == {
        "calls": 2, "input": 11, "cached": 2, "output": 3, "seconds": 0.0, "usd": 0.5,
    }  # fmt: skip
    assert ledger.sources["speech"]["seconds"] == 12.3
    assert ledger.sources["agent"]["usd"] == 0 and ledger.unpriced == {"mystery": 1}


def test_ledger_rolls_over_into_a_bounded_history() -> None:
    ledger = Ledger()
    for day in range(HISTORY_DAYS + 5):
        ledger.roll(f"d{day:03}", lambda usd: "notice")
        ledger.book("agent", "m", 0.1, {})
    assert not ledger.roll(f"d{HISTORY_DAYS + 4:03}", lambda usd: "ok")  # same day
    assert len(ledger.history) == HISTORY_DAYS
    assert ledger.history[-1] == {
        "day": f"d{HISTORY_DAYS + 3:03}", "usd": 0.1, "level": "notice", "sources": {"agent": 0.1},
    }  # fmt: skip
    assert ledger.usd == 0.1  # the current day


def test_ledger_survives_a_save_and_load() -> None:
    ledger = Ledger()
    ledger.roll("d1", lambda usd: "ok")
    ledger.book("agent", "m", 0.1, {})
    assert Ledger(ledger.as_dict()).as_dict() == ledger.as_dict()
