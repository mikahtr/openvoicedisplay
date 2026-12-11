"""Data sources: weather and calendar sensors with their attributes."""

import re
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.openvoicedisplay.data_sources.calendar import (
    PALETTE,
    build_events,
    calendars_from_entry,
)
from custom_components.openvoicedisplay.data_sources.weather import (
    build_daily,
    build_hourly,
    build_now,
)
from tests.rows import calendar_rows
from tests.settings_nav import open_page

DOMAIN = "openvoicedisplay"
WEATHER = "sensor.openvoicedisplay_weather"
CALENDAR = "sensor.openvoicedisplay_calendar"


# ---------- pure builders ----------


def test_build_now() -> None:
    attrs = {
        "temperature": 12.5,
        "apparent_temperature": 11,
        "humidity": 80,
        "wind_speed": 9,
        "wind_gust_speed": 25,
        "uv_index": 1,
    }
    assert build_now("rainy", attrs, "45") == {
        "c": "rainy",
        "temp": 12.5,
        "p": 45,
        "wet": True,
        "feels_like": 11,
        "humidity": 80,
        "wind": 9,
        "gust": 25,
        "uv": 1,
    }
    assert build_now("sunny", {}, None)["p"] is None
    assert build_now("sunny", {}, "unknown")["p"] is None
    assert build_now("sunny", {}, "45.0")["p"] == 45


def test_build_hourly_defaults_and_limit() -> None:
    src = [
        {
            "datetime": f"t{i}",
            "condition": "pouring",
            "temperature": i,
            "precipitation_probability": 70,
            "wind_gust_speed": 30,
        }
        for i in range(50)
    ]
    src[0] = {"datetime": "t0"}  # everything else missing
    out = build_hourly(src, 48)
    assert len(out) == 48
    assert out[0] == {"t": "t0", "c": "cloudy", "temp": None, "p": 0, "wet": False, "gust": None}
    assert out[1] == {"t": "t1", "c": "pouring", "temp": 1, "p": 70, "wet": True, "gust": 30}


def test_build_hourly_keeps_explicit_none_probability() -> None:
    # Jinja default() only replaces missing keys, not None
    assert build_hourly([{"datetime": "t", "precipitation_probability": None}], 48)[0]["p"] is None


def test_build_daily() -> None:
    src = [
        {
            "datetime": "d0",
            "condition": "sunny",
            "temperature": 19,
            "templow": 10,
            "precipitation": 0.4,
            "precipitation_probability": 10,
        },
        {"datetime": "d1"},
    ]
    assert build_daily(src, 7) == [
        {"t": "d0", "c": "sunny", "max": 19, "min": 10, "mm": 0.4, "p": 10},
        {"t": "d1", "c": "cloudy", "max": None, "min": None, "mm": None, "p": None},
    ]


def test_build_events() -> None:
    def ev(entity, **kw):
        return {"entity": entity, **kw}

    responses = [
        ev(
            "calendar.b",
            start="2026-10-16T10:00:00+02:00",
            end="2026-10-16T11:00:00+02:00",
            summary="x" * 130,
            location="Weg 1\n12345 Musterstadt, Deutschland",  # german-ok
        ),
        ev("calendar.a", start="2026-10-15", end="2026-10-16", summary="Ganztag"),  # german-ok
        ev(
            "calendar.a",
            start="2026-10-16T08:00:00+02:00",
            end="2026-10-16T09:00:00+02:00",
            summary=None,
            location="  Uni, Germany ",
        ),
    ]
    colors = {"calendar.a": "#111111"}
    out = build_events(responses, colors, 60)
    assert [e["start"] for e in out] == [
        "2026-10-15",
        "2026-10-16T08:00:00+02:00",
        "2026-10-16T10:00:00+02:00",
    ]
    assert out[0] == {
        "start": "2026-10-15",
        "end": "2026-10-16",
        "title": "Ganztag",
        "location": "",
        "color": "#111111",
    }
    assert (
        out[1]["title"] == "" and out[1]["location"] == "Uni, Germany"
    )  # the card drops the home country
    assert out[2]["title"] == "x" * 120
    assert out[2]["location"] == "Weg 1, 12345 Musterstadt, Deutschland"  # german-ok
    assert out[2]["color"] is None
    assert len(build_events(responses, colors, 2)) == 2


# ---------- entry and sensors ----------


@pytest.fixture
def sources(hass: HomeAssistant):
    """Fake weather and calendar services like HA's."""
    state = {"fail": False, "calls": 0}

    async def forecasts(call: ServiceCall):
        if state["fail"]:
            raise HomeAssistantError("down")
        kind = call.data["type"]
        item = {"datetime": "t", "condition": "rainy", "temperature": 10}
        if kind == "hourly":
            item["precipitation_probability"] = state.get("rain", 40)
        return {
            e: {"forecast": [item] * (60 if kind == "hourly" else 9)}
            for e in call.data["entity_id"]
        }

    async def events(call: ServiceCall):
        state["calls"] += 1
        if state["fail"]:
            raise HomeAssistantError("down")
        if state.get("empty"):
            return {}
        return {
            e: {"events": [{"start": "2026-10-16", "end": "2026-10-17", "summary": e}]}
            for e in call.data["entity_id"]
        }

    hass.services.async_register(
        "weather", "get_forecasts", forecasts, supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(
        "calendar", "get_events", events, supports_response=SupportsResponse.ONLY
    )
    hass.states.async_set("weather.home", "rainy", {"temperature": 11})
    hass.states.async_set("calendar.work", "off", {"friendly_name": "Work"})
    hass.states.async_set("calendar.family", "off", {"friendly_name": "Familie"})
    return state


OPTIONS = {
    "weather_entity": "weather.home",
    "hours": 48,
    "days": 7,
    "calendar_days": 10,
    "max_events": 60,
}


def calendar_row(entity: str, color: str | None = None) -> dict[str, Any]:
    return calendar_rows([{"entity": entity, **({"color": color} if color else {})}])[0]


async def setup_data(hass) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        title="OpenVoiceDisplay",
        version=2,
        options={**OPTIONS, "calendar_list": [calendar_row("calendar.work", "#b18cff")]},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_weather_sensor(hass, sources) -> None:
    await setup_data(hass)
    state = hass.states.get(WEATHER)
    assert state.attributes["now"]["p"] == 40
    assert state.attributes["now"]["wet"] is True
    assert len(state.attributes["hourly"]) == 48
    assert len(state.attributes["daily"]) == 7
    assert state.state not in ("unknown", "unavailable")


async def test_weather_units_come_from_the_entity(hass, sources) -> None:
    hass.states.async_set(
        "weather.home",
        "rainy",
        {"temperature": 52, "temperature_unit": "°F", "wind_speed_unit": "mph"},
    )
    await setup_data(hass)
    assert hass.states.get(WEATHER).attributes["units"] == {"temp": "°F", "wind": "mph"}


async def test_weather_attribution_comes_from_the_entity(hass, sources) -> None:
    hass.states.async_set("weather.home", "rainy", {"attribution": "Data: DWD"})
    await setup_data(hass)
    assert hass.states.get(WEATHER).attributes["attribution"] == "Data: DWD"


async def test_weather_units_fall_back_to_the_unit_system(hass, sources) -> None:
    hass.config.units = US_CUSTOMARY_SYSTEM
    await setup_data(hass)
    assert hass.states.get(WEATHER).attributes["units"] == {"temp": "°F", "wind": "mph"}


async def test_rain_hint_is_the_first_hourly_probability(hass, sources) -> None:
    sources["rain"] = 65
    await setup_data(hass)
    assert hass.states.get(WEATHER).attributes["now"]["p"] == 65


async def test_rain_hint_is_none_without_a_probability(hass, sources) -> None:
    sources["rain"] = None
    await setup_data(hass)
    assert hass.states.get(WEATHER).attributes["now"]["p"] is None


async def test_weather_entity_defaults_to_the_first_one(hass, sources) -> None:
    hass.states.async_remove("weather.home")
    hass.states.async_set("weather.zzz", "sunny")
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", version=2)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(WEATHER).attributes["now"]["c"] == "sunny"


async def test_weather_failure_keeps_values(hass, freezer, sources) -> None:
    await setup_data(hass)
    before = hass.states.get(WEATHER)
    sources["fail"] = True
    hass.states.async_set("weather.home", "unavailable")
    freezer.tick(timedelta(minutes=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    after = hass.states.get(WEATHER)
    assert after.attributes == before.attributes
    assert after.state == before.state


async def test_calendar_sensor_and_refresh_service(hass, sources) -> None:
    await setup_data(hass)
    state = hass.states.get(CALENDAR)
    assert state.attributes["days"] == 10
    assert state.attributes["colors"] == {"Work": "#b18cff", "Familie": PALETTE[1]}
    assert [e["title"] for e in state.attributes["events"]] == ["calendar.work", "calendar.family"]
    assert state.attributes["events"][0]["color"] == "#b18cff"
    calls = sources["calls"]
    await hass.services.async_call(DOMAIN, "refresh_calendar", {}, blocking=True)
    await hass.async_block_till_done()
    assert sources["calls"] == calls + 1


async def test_calendar_failure_keeps_values(hass, freezer, sources) -> None:
    await setup_data(hass)
    before = hass.states.get(CALENDAR)
    sources["fail"] = True
    freezer.tick(timedelta(minutes=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    after = hass.states.get(CALENDAR)
    assert after.attributes["events"] == before.attributes["events"] != []
    assert after.state == before.state


async def test_calendar_empty_response_keeps_values(hass, freezer, sources) -> None:
    await setup_data(hass)
    before = hass.states.get(CALENDAR)
    sources["empty"] = True
    freezer.tick(timedelta(minutes=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    after = hass.states.get(CALENDAR)
    assert after.attributes["events"] == before.attributes["events"] != []
    assert after.state == before.state  # the timestamp stays too


async def test_waits_for_ha_start_then_refreshes(hass, sources) -> None:
    from homeassistant.const import EVENT_HOMEASSISTANT_START
    from homeassistant.core import CoreState

    hass.set_state(CoreState.not_running)  # entries are set up before HA starts
    await setup_data(hass)
    assert hass.states.get(WEATHER).attributes["hourly"] == []  # sources maybe not loaded yet
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_START)
    await hass.async_block_till_done()
    assert len(hass.states.get(WEATHER).attributes["hourly"]) == 48
    assert len(hass.states.get(CALENDAR).attributes["events"]) == 2


async def test_unexpected_error_does_not_lose_the_sensor(hass, sources) -> None:
    async def broken(call):
        raise ValueError("caldav exploded")

    hass.services.async_register(
        "calendar", "get_events", broken, supports_response=SupportsResponse.ONLY
    )
    await setup_data(hass)
    assert hass.states.get(CALENDAR) is not None


def test_large_attributes_are_not_recorded() -> None:
    from homeassistant.const import MATCH_ALL

    from custom_components.openvoicedisplay.data_sources.calendar import CalendarSensor
    from custom_components.openvoicedisplay.data_sources.weather import WeatherSensor

    assert MATCH_ALL in WeatherSensor._unrecorded_attributes
    assert MATCH_ALL in CalendarSensor._unrecorded_attributes


async def test_refresh_on_clock_quarter(hass, freezer, sources) -> None:
    from datetime import datetime

    from homeassistant.util import dt as dt_util

    freezer.move_to(datetime(2026, 10, 15, 23, 52, tzinfo=dt_util.get_default_time_zone()))
    await setup_data(hass)
    calls = sources["calls"]
    freezer.move_to(datetime(2026, 10, 16, 0, 0, 1, tzinfo=dt_util.get_default_time_zone()))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert sources["calls"] == calls + 1  # midnight, not 15 min after start


def test_int_overflow_is_none() -> None:
    assert build_now("sunny", {}, "inf")["p"] is None


async def test_missing_calendar_has_no_colour_entry(hass, sources) -> None:
    hass.states.async_remove("calendar.work")
    await setup_data(hass)
    assert hass.states.get(CALENDAR).attributes["colors"] == {"Familie": PALETTE[0]}


async def test_calendars_shown_hidden_and_ordered(hass) -> None:
    for entity in ("calendar.z", "calendar.a", "calendar.sub", "calendar.off", "light.x"):
        hass.states.async_set(entity, "off")
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        options={
            "calendar_list": [
                {"entity": "calendar.off", "hidden": True},
                calendar_row("calendar.sub", "#112233"),
                calendar_row("calendar.gone", "#445566"),  # not in HA: not shown
            ]
        },
    )
    assert calendars_from_entry(hass, entry) == [
        {"entity": "calendar.sub", "color": "#112233"},
        {"entity": "calendar.a", "color": PALETTE[1]},
        {"entity": "calendar.z", "color": PALETTE[2]},
    ]


def test_palette_has_eight_distinct_hex_colours() -> None:
    assert len(set(PALETTE)) == len(PALETTE) == 8
    assert all(re.fullmatch(r"#[0-9a-f]{6}", c) for c in PALETTE)


async def test_calendar_sensor_follows_appearing_calendars(hass, sources) -> None:
    await setup_data(hass)
    assert len(hass.states.get(CALENDAR).attributes["events"]) == 2
    hass.states.async_set("calendar.new", "off", {"friendly_name": "New"})
    await hass.async_block_till_done()
    assert len(hass.states.get(CALENDAR).attributes["events"]) == 3
    calls = sources["calls"]
    hass.states.async_set("calendar.new", "on")  # a plain change does not refresh
    await hass.async_block_till_done()
    assert sources["calls"] == calls
    hass.states.async_remove("calendar.new")
    await hass.async_block_till_done()
    assert sources["calls"] == calls + 1
    assert len(hass.states.get(CALENDAR).attributes["events"]) == 2


async def test_optional_entity_can_be_cleared(hass, sources) -> None:
    entry = await setup_data(hass)
    r = await open_page(hass, entry, "weather")
    without_weather = {k: OPTIONS[k] for k in ("hours", "days")}
    done = await hass.config_entries.options.async_configure(r["flow_id"], without_weather)
    assert done["type"] is FlowResultType.MENU
    assert "weather_entity" not in entry.options
