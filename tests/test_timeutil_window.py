import datetime as dt

from custom_components.openvoicedisplay.timeutil import in_window

T = dt.time


def test_in_window_same_day() -> None:
    assert in_window(T(9), T(8), T(10))
    assert in_window(T(8), T(8), T(10))  # start inclusive
    assert not in_window(T(10), T(8), T(10))  # end exclusive
    assert not in_window(T(7), T(8), T(10))


def test_in_window_across_midnight() -> None:
    assert in_window(T(23), T(22), T(6)) and in_window(T(2), T(22), T(6))
    assert in_window(T(22), T(22), T(6)) and not in_window(T(6), T(22), T(6))
    assert not in_window(T(12), T(22), T(6))


def test_in_window_start_equals_end_is_empty() -> None:
    for now in (T(0), T(6), T(12)):
        assert not in_window(now, T(6), T(6))
