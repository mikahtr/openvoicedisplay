"""The config a display panel gets when it subscribes."""

from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .. import settings
from ..const import (
    ASSISTANT_ID,
    BUILTIN_PREFIX,
    CONF_BACKGROUND,
    CONF_CHIP_TITLES,
    CONF_EVENT_AHEAD_MIN,
    CONF_LANGUAGE,
    CONF_RAIN_AHEAD_H,
    CONF_RAIN_THRESHOLD,
    CONF_REMINDER_AHEAD_H,
    CONF_TIME_FORMAT,
    DOMAIN,
    user_agent,
)
from ..data import OpenVoiceDisplayData
from ..hint_sources import hint_sources


def panel_config(
    hass: HomeAssistant, data: OpenVoiceDisplayData, options: Mapping[str, Any]
) -> dict[str, Any]:
    """What the panel needs to render this device's views."""
    assert data.display is not None
    main_options = settings.main_options(hass)
    home = {
        "lat": hass.config.latitude,
        "lon": hass.config.longitude,
        "name": hass.config.location_name,
    }
    language = settings.get(hass, main_options, CONF_LANGUAGE)
    return {
        "home_view": data.display.home_view,
        "views": [_with_home(v.as_dict(), home) for v in data.display.views],
        "satellite": data.links.satellite,
        "mute": data.links.mute,
        "media_player": data.links.media_player,
        "music_player": data.links.music_player,
        "stt": data.links.stt,
        "refresh": data.links.refresh,
        "sources": sources(hass, data.device_id),
        "background": options.get(CONF_BACKGROUND) or None,
        "language": language,
        "locale": f"{language.split('-')[0]}-{hass.config.country}"
        if hass.config.country
        else None,
        "country": hass.config.country,
        "user_agent": user_agent(hass),  # sent as Api-User-Agent to Wikimedia
        "time_format": settings.get(hass, main_options, CONF_TIME_FORMAT),
        "chip_titles": settings.get(hass, main_options, CONF_CHIP_TITLES),
        "display": {
            key: settings.get(hass, main_options, key)
            for key in (
                CONF_RAIN_THRESHOLD,
                CONF_EVENT_AHEAD_MIN,
                CONF_RAIN_AHEAD_H,
                CONF_REMINDER_AHEAD_H,
            )
        },
    }


def sources(hass: HomeAssistant, device_id: str) -> dict[str, Any]:
    """Entity ids of the cards' data, found by unique id; None when its module is off."""
    wanted = {
        "weather": ("sensor", "data_weather"),
        "calendar": ("sensor", "data_calendar"),
        "speakers": ("sensor", f"{ASSISTANT_ID}_speakers"),
        "timers": ("sensor", f"{device_id}_timers"),
        "return_seconds": ("number", f"{ASSISTANT_ID}_return_seconds"),
        "display_size": ("number", f"{device_id}_display_size"),
    }
    registry = er.async_get(hass)
    out: dict[str, str | list[str] | None] = {}
    for key, (platform, unique_id) in wanted.items():
        entity_id = registry.async_get_entity_id(platform, DOMAIN, unique_id)
        entity = registry.async_get(entity_id) if entity_id else None
        state = hass.states.get(entity_id) if entity_id else None
        # a module that is off leaves an orphaned registry entry (restored state) behind
        off = entity is None or entity.disabled or (state and state.attributes.get("restored"))
        out[key] = None if off else entity_id
    out["hints"] = hint_sources(hass)  # entities with hint chips (another integration's)
    return out


def _with_home(view: dict[str, Any], home: dict[str, Any]) -> dict[str, Any]:
    """A visual card without its own `home` shows Home Assistant's location."""
    card = view["card"]
    if card.get("type") == f"{BUILTIN_PREFIX}visual" and "home" not in card:
        return {**view, "card": {**card, "home": home}}
    return view
