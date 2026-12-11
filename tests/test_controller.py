"""Mode, navigation and the quiet rule."""

from datetime import UTC, datetime, timedelta

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import (
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.openvoicedisplay.const import EVENT_DISPLAY_ACTIVITY
from custom_components.openvoicedisplay.data import Household
from custom_components.openvoicedisplay.display.controller import DisplayController, Mode
from custom_components.openvoicedisplay.display.views import parse_views
from custom_components.openvoicedisplay.timers.engine import TimerEngine
from custom_components.openvoicedisplay.timers.models import Kind

T0 = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)


@pytest.fixture
async def ctl(hass: HomeAssistant, freezer):
    freezer.move_to(T0)
    engine = TimerEngine(hass, lambda d: 0)
    await engine.async_load()
    controller = DisplayController(
        hass,
        "dev1",
        Household(),
        "clock",
        parse_views([{"name": "info", "card": {"type": "builtin:info"}}]),
        engine,
    )
    await controller.async_start()
    sent: list[dict] = []
    controller.subscribe(sent.append)
    controller.sent = sent  # type: ignore[attr-defined]
    controller.engine = engine  # type: ignore[attr-defined]
    yield controller
    controller.async_stop()
    engine.async_shutdown()


async def advance(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_returns_home_after_quiet(hass, freezer, ctl) -> None:
    ctl.navigate("weather")
    await advance(hass, freezer, 14)
    assert ctl.view == "weather"
    await advance(hass, freezer, 1)
    assert ctl.view == "clock"
    assert ctl.sent[-1] == {"type": "navigate", "view": "clock"}


async def test_touch_extends(hass, freezer, ctl) -> None:
    ctl.navigate("weather")
    await advance(hass, freezer, 10)
    ctl.touch()
    await advance(hass, freezer, 10)
    assert ctl.view == "weather"
    await advance(hass, freezer, 5)
    assert ctl.view == "clock"


async def test_no_return_while_speaking(hass, freezer, ctl) -> None:
    ctl.show("info", {"message": "Hallo"})
    ctl.satellite_state("responding")
    await advance(hass, freezer, 60)
    assert ctl.view == "info"
    ctl.satellite_state("idle")
    await advance(hass, freezer, 14)
    assert ctl.view == "info"
    await advance(hass, freezer, 1)
    assert ctl.view == "clock"


async def test_no_return_while_ringing(hass, freezer, ctl) -> None:
    timer = ctl.engine.start("dev1", Kind.TIMER, seconds=1)
    await advance(hass, freezer, 1)
    ctl.navigate("alarm")
    await advance(hass, freezer, 60)
    assert ctl.view == "alarm"
    ctl.engine.cancel(timer.id)
    await advance(hass, freezer, 15)
    assert ctl.view == "clock"


async def test_hold_never_returns_and_normal_goes_home(hass, freezer, ctl) -> None:
    ctl.set_mode(Mode.HOLD)
    ctl.navigate("webpage")
    await advance(hass, freezer, 600)
    assert ctl.view == "webpage"
    ctl.set_mode(Mode.NORMAL)
    assert ctl.view == "clock"
    assert {"type": "mode", "mode": "normal"} in ctl.sent


async def test_night_returns_like_normal(hass, freezer, ctl) -> None:
    ctl.set_mode(Mode.NIGHT)
    ctl.navigate("weather")
    await advance(hass, freezer, 15)
    assert ctl.view == "clock"
    assert ctl.mode is Mode.NIGHT


async def test_show_stores_data_and_navigates(hass, ctl) -> None:
    ctl.show("info", {"message": "42"})
    assert ctl.data["info"] == {"message": "42"}
    assert ctl.sent[-2:] == [
        {"type": "data", "view": "info", "data": {"message": "42"}},
        {"type": "navigate", "view": "info"},
    ]
    assert ctl.snapshot()["data"]["info"] == {"message": "42"}


async def test_last_navigation_wins_and_restarts_timer(hass, freezer, ctl) -> None:
    ctl.show("weather", {})
    await advance(hass, freezer, 1)
    ctl.show("info", {"message": "x"})
    await advance(hass, freezer, 14)
    assert ctl.view == "info"
    await advance(hass, freezer, 1)
    assert ctl.view == "clock"


async def test_return_seconds_setting_applies(hass, freezer, ctl) -> None:
    ctl._household.return_seconds = 5
    ctl.navigate("weather")
    await advance(hass, freezer, 5)
    assert ctl.view == "clock"


async def test_navigate_home_does_not_start_timer(hass, freezer, ctl) -> None:
    ctl.navigate("clock")
    await advance(hass, freezer, 30)
    assert [m for m in ctl.sent if m["type"] == "navigate"] == [
        {"type": "navigate", "view": "clock"}
    ]


async def test_touch_fires_activity_throttled(hass, freezer, ctl) -> None:
    events = async_capture_events(hass, EVENT_DISPLAY_ACTIVITY)
    ctl.touch()
    ctl.touch()
    await advance(hass, freezer, 4)
    ctl.touch()
    await hass.async_block_till_done()
    assert len(events) == 2


def overlays(ctl):
    return [m["state"] for m in ctl.sent if m["type"] == "overlay"]


async def test_overlay_follows_satellite(hass, freezer, ctl) -> None:
    for state in ("listening", "processing", "responding", "idle"):
        ctl.satellite_state(state)
        await advance(hass, freezer, 3)
    assert overlays(ctl) == ["listening", "processing", "idle"]


async def test_continue_conversation_keeps_overlay(hass, freezer, ctl) -> None:
    ctl.satellite_state("listening")
    await advance(hass, freezer, 1)
    ctl.satellite_state("idle")  # Wyoming bug: idle while still listening
    await advance(hass, freezer, 1)
    ctl.satellite_state("listening")
    await advance(hass, freezer, 30)
    assert overlays(ctl) == ["listening", "listening"]


async def test_spurious_idle_closes_after_fallback(hass, freezer, ctl) -> None:
    ctl.satellite_state("listening")
    await advance(hass, freezer, 1)
    ctl.satellite_state("idle")
    await advance(hass, freezer, 9)
    assert overlays(ctl) == ["listening"]
    await advance(hass, freezer, 1)
    assert overlays(ctl) == ["listening", "idle"]
    assert ctl.snapshot()["overlay"] == "idle"


async def test_long_answer_to_a_follow_up_keeps_overlay_and_view(hass, freezer, ctl) -> None:
    """17.10. 21:25: Wyoming said idle 1 s into a follow-up; a 14 s answer lost the overlay and the
    display went back to the clock while the pipeline still listened."""
    ctl.show("info", {"message": "Hallo"})
    ctl.satellite_state("listening")
    ctl.stt_stream(True)
    await advance(hass, freezer, 1)
    ctl.satellite_state("idle")
    await advance(hass, freezer, 40)
    assert set(overlays(ctl)) == {"listening"}  # repeated "listening" is fine (no flicker)
    assert ctl.view == "info"
    ctl.stt_stream(False)
    ctl.satellite_state("processing")
    await advance(hass, freezer, 1)
    assert overlays(ctl)[-1] == "processing"


async def test_stream_end_without_question_closes_overlay(hass, freezer, ctl) -> None:
    ctl.show("info", {"message": "Hallo"})
    ctl.satellite_state("listening")
    ctl.stt_stream(True)
    await advance(hass, freezer, 1)
    ctl.satellite_state("idle")
    await advance(hass, freezer, 20)
    ctl.stt_stream(False)  # nothing recognized: no processing follows
    await advance(hass, freezer, 2)
    assert overlays(ctl)[-1] == "idle"
    await advance(hass, freezer, 13)
    assert ctl.view == "clock"


async def test_new_question_clears_old_answer(hass, freezer, ctl) -> None:
    ctl.show("info", {"message": "alt"})
    ctl.satellite_state("listening")
    ctl.satellite_state("processing")
    assert ctl.view == "clock"
    assert ctl.data["info"] == {"loading": True}


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "data:text/html,x", "//evil.example/x", "/relative", "ftp://h/x"]
)
async def test_show_rejects_a_non_http_url_for_a_url_field(ctl, url) -> None:
    ctl.views = parse_views(None)
    with pytest.raises(ServiceValidationError):
        ctl.show("webpage", {"url": url})
    assert "webpage" not in ctl.data


async def test_show_accepts_http_urls_and_other_fields(ctl) -> None:
    ctl.views = parse_views(None)
    ctl.show("webpage", {"url": "https://example.com/a?b=1"})
    ctl.show("webpage", {"url": "http://192.168.1.2:8123/x"})
    ctl.show("list", {"entity": "javascript:not-a-url-field"})
    assert ctl.data["webpage"]["url"] == "http://192.168.1.2:8123/x"
