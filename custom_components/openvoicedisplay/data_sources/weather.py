"""Weather node: current conditions, hourly and daily forecast in a compact shape."""

import logging
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from ..const import DOMAIN
from .node import DataNode

_LOGGER = logging.getLogger(__name__)

WET = ("rainy", "pouring", "lightning-rainy", "snowy-rainy", "snowy", "hail")


def _int(value: Any) -> int | None:
    try:
        return int(float(value))
    except TypeError, ValueError, OverflowError:
        return None


def weather_units(hass: HomeAssistant, attrs: dict[str, Any]) -> dict[str, str]:
    """Units of the forecast values: the entity's own, else Home Assistant's unit system."""
    units = hass.config.units
    return {
        "temp": str(attrs.get("temperature_unit") or units.temperature_unit),
        "wind": str(attrs.get("wind_speed_unit") or units.wind_speed_unit),
    }


def build_now(condition: str, attrs: dict[str, Any], rain: Any) -> dict[str, Any]:
    return {
        "c": condition,
        "temp": attrs.get("temperature"),
        "p": _int(rain) if rain is not None else None,
        "wet": condition in WET,
        "feels_like": attrs.get("apparent_temperature"),
        "humidity": attrs.get("humidity"),
        "wind": attrs.get("wind_speed"),
        "gust": attrs.get("wind_gust_speed"),
        "uv": attrs.get("uv_index"),
    }


def build_hourly(forecast: list[dict[str, Any]], hours: int) -> list[dict[str, Any]]:
    return [
        {
            "t": f.get("datetime"),
            "c": f.get("condition", "cloudy"),
            "temp": f.get("temperature"),
            "p": f.get("precipitation_probability", 0),
            "wet": f.get("condition", "") in WET,
            "gust": f.get("wind_gust_speed"),
        }
        for f in forecast[:hours]
    ]


def build_daily(forecast: list[dict[str, Any]], days: int) -> list[dict[str, Any]]:
    return [
        {
            "t": f.get("datetime"),
            "c": f.get("condition", "cloudy"),
            "max": f.get("temperature"),
            "min": f.get("templow"),
            "mm": f.get("precipitation"),
            "p": f.get("precipitation_probability"),
        }
        for f in forecast[:days]
    ]


class WeatherSensor(DataNode):
    """State = time of the last successful update; data in attributes (kept on failure)."""

    every_minutes = 5
    _attr_icon = "mdi:weather-partly-cloudy"
    _attr_unique_id = "data_weather"
    _attr_translation_key = "weather"

    def __init__(self, weather: str, hours: int, days: int) -> None:
        super().__init__()
        self.entity_id = f"sensor.{DOMAIN}_weather"
        self._weather, self._hours, self._days = weather, hours, days
        self._attrs: dict[str, Any] = {
            "now": None,
            "hourly": [],
            "daily": [],
            "units": None,
            "attribution": None,
        }
        self._attr_native_value: Any = None

    async def async_restore(self, last: Any) -> None:
        for key in self._attrs:
            if key in last.attributes:
                self._attrs[key] = last.attributes[key]
        self._attr_native_value = dt_util.parse_datetime(last.state)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._attrs

    async def _forecast(self, kind: str) -> list[dict[str, Any]]:
        try:
            response = await self.hass.services.async_call(
                "weather",
                "get_forecasts",
                {"entity_id": [self._weather], "type": kind},
                blocking=True,
                return_response=True,
            )
        except HomeAssistantError as err:
            _LOGGER.debug("weather.get_forecasts %s failed: %s", kind, err)
            return []
        data: Any = (response or {}).get(self._weather) or {}
        return list(data.get("forecast") or [])

    async def async_update_data(self) -> None:
        hourly = await self._forecast("hourly")
        daily = await self._forecast("daily")
        state = self.hass.states.get(self._weather)
        if state is not None and state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            rain = hourly[0].get("precipitation_probability") if hourly else None
            self._attrs["now"] = build_now(state.state, dict(state.attributes), rain)
            self._attrs["units"] = weather_units(self.hass, dict(state.attributes))
            self._attrs["attribution"] = state.attributes.get("attribution")
        if hourly:
            self._attrs["hourly"] = build_hourly(hourly, self._hours)
            self._attr_native_value = dt_util.now()
        if daily:
            self._attrs["daily"] = build_daily(daily, self._days)
        self.async_write_ha_state()
