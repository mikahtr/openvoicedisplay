"""The options of the main entry with their recommended default: the core options here, those of a
module in its option section (`defaults` merges them).

The options store only values that differ from the default (strip); readers use get. A default
can be a function of hass for values Home Assistant knows itself."""

from collections import ChainMap
from collections.abc import Callable, Mapping
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    ASSISTANT_ID,
    CHIP_TITLES_FEWER,
    CONF_ANSWER_VIEW,
    CONF_ASSISTANT_TOOLS,
    CONF_CALENDAR,
    CONF_CALENDAR_DAYS,
    CONF_CALENDAR_LIST,
    CONF_CHIP_TASK,
    CONF_CHIP_TITLES,
    CONF_DAYS,
    CONF_DEBUG,
    CONF_DEFAULT_TASK,
    CONF_DISPLAY_VIEWS,
    CONF_EVENT_AHEAD_MIN,
    CONF_EXPERT,
    CONF_FALLBACK_AGENT,
    CONF_GEOCODER_URL,
    CONF_GEOCODING,
    CONF_HOME_VIEW,
    CONF_HOURS,
    CONF_HOUSEHOLD_WAKE_SOUND,
    CONF_HOUSEHOLD_WAKE_WORD,
    CONF_LANGUAGE,
    CONF_LLM_WARMUP,
    CONF_MAIN_AGENT,
    CONF_MAX_EVENTS,
    CONF_OWN_TIMER_TOOLS,
    CONF_PAUSE_ENTITY,
    CONF_PIPELINE,
    CONF_PROMPT_TAIL,
    CONF_PROMPTS,
    CONF_RAIN_AHEAD_H,
    CONF_RAIN_THRESHOLD,
    CONF_REMINDER_AHEAD_H,
    CONF_SEARCH_CITY,
    CONF_TIME_FORMAT,
    CONF_TURN_LOG,
    CONF_USER_NAME,
    CONF_VIEWS,
    CONF_WEATHER,
    DEFAULT_ANSWER_VIEW,
    DEFAULT_CALENDAR_DAYS,
    DEFAULT_DAYS,
    DEFAULT_DISPLAY_VIEWS,
    DEFAULT_EVENT_AHEAD_MIN,
    DEFAULT_FALLBACK_AGENT,
    DEFAULT_GEOCODER_URL,
    DEFAULT_HOME_VIEW,
    DEFAULT_HOURS,
    DEFAULT_MAX_EVENTS,
    DEFAULT_RAIN_AHEAD_H,
    DEFAULT_RAIN_THRESHOLD,
    DEFAULT_REMINDER_AHEAD_H,
    DOMAIN,
)


def _user_name(hass: HomeAssistant) -> str:
    """The name of the only person; with none or several there is nobody to pick."""
    people = hass.states.async_all("person")
    return str(people[0].name) if len(people) == 1 else ""


def _weather_entity(hass: HomeAssistant) -> str:
    entity_ids = sorted(hass.states.async_entity_ids("weather"))
    return entity_ids[0] if entity_ids else ""


DEFAULTS: dict[str, Any | Callable[[HomeAssistant], Any]] = {
    CONF_LANGUAGE: lambda hass: hass.config.language,
    CONF_TIME_FORMAT: "auto",
    CONF_RAIN_THRESHOLD: DEFAULT_RAIN_THRESHOLD,
    CONF_EVENT_AHEAD_MIN: DEFAULT_EVENT_AHEAD_MIN,
    CONF_RAIN_AHEAD_H: DEFAULT_RAIN_AHEAD_H,
    CONF_REMINDER_AHEAD_H: DEFAULT_REMINDER_AHEAD_H,
    CONF_DEBUG: False,
    CONF_EXPERT: False,
    CONF_HOME_VIEW: DEFAULT_HOME_VIEW,
    CONF_HOUSEHOLD_WAKE_WORD: "",
    CONF_HOUSEHOLD_WAKE_SOUND: "",
    CONF_PROMPT_TAIL: "",
    CONF_PROMPTS: {},
    CONF_VIEWS: [],
    CONF_ASSISTANT_TOOLS: [],
    CONF_CALENDAR: False,  # the calendar tool
    CONF_CALENDAR_LIST: [],
    CONF_PIPELINE: "",
    CONF_MAIN_AGENT: None,
    CONF_LLM_WARMUP: False,
    CONF_TURN_LOG: False,
    CONF_OWN_TIMER_TOOLS: True,
    CONF_FALLBACK_AGENT: DEFAULT_FALLBACK_AGENT,
    CONF_USER_NAME: _user_name,
    CONF_PAUSE_ENTITY: None,
    CONF_SEARCH_CITY: "",
    CONF_DISPLAY_VIEWS: DEFAULT_DISPLAY_VIEWS,
    CONF_ANSWER_VIEW: DEFAULT_ANSWER_VIEW,
    CONF_WEATHER: _weather_entity,
    CONF_HOURS: DEFAULT_HOURS,
    CONF_DAYS: DEFAULT_DAYS,
    CONF_CALENDAR_DAYS: DEFAULT_CALENDAR_DAYS,
    CONF_MAX_EVENTS: DEFAULT_MAX_EVENTS,
    CONF_GEOCODING: True,
    CONF_GEOCODER_URL: DEFAULT_GEOCODER_URL,
    CONF_CHIP_TITLES: CHIP_TITLES_FEWER,
    CONF_CHIP_TASK: None,
    CONF_DEFAULT_TASK: None,
}


def main_entry(hass: HomeAssistant) -> ConfigEntry | None:
    """The assistant entry that holds the household's options."""
    return hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, ASSISTANT_ID)


def main_options(hass: HomeAssistant) -> Mapping[str, Any]:
    """Options of the assistant entry; empty without one."""
    main = main_entry(hass)
    return main.options if main else {}


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def defaults(hass: HomeAssistant) -> Mapping[str, Any]:
    """The defaults of the core and of the option sections of the modules."""
    from .assistant.modules import option_defaults  # imported here: the modules import this file

    return ChainMap(DEFAULTS, option_defaults(hass))


def get(hass: HomeAssistant, options: Mapping[str, Any], key: str) -> Any:
    """The override if set (None, "" and {} count as not set), else the default (None for an
    option without one, e.g. of a module of another integration)."""
    value = options.get(key)
    if value is not None and value != "" and value != {}:
        return value
    default = defaults(hass).get(key)
    return default(hass) if callable(default) else default


def strip(hass: HomeAssistant, options: Mapping[str, Any]) -> dict[str, Any]:
    """Only the overrides: values equal to the default or emptied are dropped, unknown keys stay.
    A value equal to what Home Assistant gives now is dropped too, so it keeps following HA."""
    known = defaults(hass)
    out: dict[str, Any] = {}
    for key, value in options.items():
        if key in known:
            default = known[key]
            if _empty(value) and (callable(default) or _empty(default)):
                continue
            if value == (default(hass) if callable(default) else default):
                continue
        out[key] = value
    return out
