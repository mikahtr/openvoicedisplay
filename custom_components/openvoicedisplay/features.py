"""Per-device features: typed options and one wiring point.

Each feature module has `async def async_setup(hass, entry) -> Callable[[], None] | None` and checks
itself whether it applies (e.g. display-only features return None without a display)."""

import datetime as dt
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from types import ModuleType
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ALARM_RETURN,
    CONF_ALARM_VIEW,
    CONF_BRIGHTNESS_FACTOR,
    CONF_BRIGHTNESS_MAX,
    CONF_BRIGHTNESS_MIN,
    CONF_BRIGHTNESS_OFFSET,
    CONF_BRIGHTNESS_TOLERANCE,
    CONF_BUSY,
    CONF_DAY_LUX,
    CONF_DAY_MINUTES,
    CONF_LIST_VIEW,
    CONF_LOCAL_ANSWER_VIEW,
    CONF_LUX_STABLE,
    CONF_NIGHT_END,
    CONF_NIGHT_LUX,
    CONF_NIGHT_START,
    CONF_PRESENCE,
    CONF_REMINDER_CHIME,
    DOMAIN,
)
from .data import device_name

_LOGGER = logging.getLogger(__name__)

# option key → default (the form, the stored options and FeatureOptions use these)
DEFAULTS: dict[str, Any] = {
    CONF_ALARM_VIEW: "alarm",
    CONF_ALARM_RETURN: 10,
    CONF_LOCAL_ANSWER_VIEW: "info",
    CONF_LIST_VIEW: "list",
    CONF_NIGHT_START: "22:00:00",
    CONF_NIGHT_END: "06:00:00",
    CONF_NIGHT_LUX: 2.5,
    CONF_DAY_LUX: 2.5,  # a bedroom on a winter day measures 3-5 lx
    CONF_DAY_MINUTES: 5,
    CONF_BRIGHTNESS_FACTOR: 5,
    CONF_BRIGHTNESS_OFFSET: -2,
    CONF_BRIGHTNESS_MIN: 3,
    CONF_BRIGHTNESS_MAX: 100,
    CONF_BRIGHTNESS_TOLERANCE: 4,
    CONF_LUX_STABLE: 20,
    CONF_PRESENCE: "",
    CONF_REMINDER_CHIME: "",
    CONF_BUSY: [],
}


def _time(value: Any, default: str) -> dt.time:
    return dt_util.parse_time(str(value or default)) or dt_util.parse_time(default) or dt.time()


@dataclass(frozen=True)
class FeatureOptions:
    alarm_view: str = DEFAULTS[CONF_ALARM_VIEW]
    alarm_return_seconds: float = DEFAULTS[CONF_ALARM_RETURN]
    local_answer_view: str = DEFAULTS[CONF_LOCAL_ANSWER_VIEW]
    list_view: str = DEFAULTS[CONF_LIST_VIEW]
    night_start: dt.time = dt.time(22)
    night_end: dt.time = dt.time(6)
    night_lux: float = DEFAULTS[CONF_NIGHT_LUX]
    day_lux: float = DEFAULTS[CONF_DAY_LUX]
    day_minutes: float = DEFAULTS[CONF_DAY_MINUTES]
    brightness_factor: float = DEFAULTS[CONF_BRIGHTNESS_FACTOR]
    brightness_offset: float = DEFAULTS[CONF_BRIGHTNESS_OFFSET]
    brightness_min: float = DEFAULTS[CONF_BRIGHTNESS_MIN]
    brightness_max: float = DEFAULTS[CONF_BRIGHTNESS_MAX]
    brightness_tolerance: float = DEFAULTS[CONF_BRIGHTNESS_TOLERANCE]
    lux_stable_seconds: float = DEFAULTS[CONF_LUX_STABLE]
    presence_entity: str = ""
    reminder_chime: str = ""
    busy_entities: list[str] = field(default_factory=list)

    @classmethod
    def from_entry(cls, entry: ConfigEntry) -> FeatureOptions:
        o = {**DEFAULTS, **{k: v for k, v in entry.options.items() if v is not None}}
        return cls(
            alarm_view=str(o[CONF_ALARM_VIEW] or DEFAULTS[CONF_ALARM_VIEW]),
            alarm_return_seconds=float(o[CONF_ALARM_RETURN]),
            local_answer_view=str(o[CONF_LOCAL_ANSWER_VIEW] or DEFAULTS[CONF_LOCAL_ANSWER_VIEW]),
            list_view=str(o[CONF_LIST_VIEW] or DEFAULTS[CONF_LIST_VIEW]),
            night_start=_time(o[CONF_NIGHT_START], DEFAULTS[CONF_NIGHT_START]),
            night_end=_time(o[CONF_NIGHT_END], DEFAULTS[CONF_NIGHT_END]),
            night_lux=float(o[CONF_NIGHT_LUX]),
            day_lux=float(o[CONF_DAY_LUX]),
            day_minutes=float(o[CONF_DAY_MINUTES]),
            brightness_factor=float(o[CONF_BRIGHTNESS_FACTOR]),
            brightness_offset=float(o[CONF_BRIGHTNESS_OFFSET]),
            brightness_min=float(o[CONF_BRIGHTNESS_MIN]),
            brightness_max=float(o[CONF_BRIGHTNESS_MAX]),
            brightness_tolerance=float(o[CONF_BRIGHTNESS_TOLERANCE]),
            lux_stable_seconds=float(o[CONF_LUX_STABLE]),
            presence_entity=str(o[CONF_PRESENCE] or ""),
            reminder_chime=str(o[CONF_REMINDER_CHIME] or ""),
            busy_entities=list(o[CONF_BUSY] or []),
        )


def _device_features() -> list[ModuleType]:
    """Feature modules, each with `async_setup(hass, entry)`."""
    # imported here: the feature modules import from this one
    from . import quiet, satellite
    from .display import alarm, auto_night, brightness, local_answer
    from .timers import reminders

    return [satellite, alarm, quiet, reminders, local_answer, auto_night, brightness]


async def async_setup_features(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """A failing feature is logged and raised as a repair issue; the others still set up."""
    for feature in _device_features():
        name = feature.__name__.rsplit(".", 1)[-1]
        issue = f"feature_failed_{name}_{entry.entry_id}"
        try:
            unsub: Callable[[], None] | None = await feature.async_setup(hass, entry)
        except Exception:
            _LOGGER.exception("Feature %s of %s failed to set up; continuing", name, entry.title)
            ir.async_create_issue(
                hass,
                DOMAIN,
                issue,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key="feature_failed",
                translation_placeholders={"feature": name, "device": device_name(hass, entry)},
            )
            continue
        ir.async_delete_issue(hass, DOMAIN, issue)
        if unsub:
            entry.async_on_unload(unsub)


async def async_setup_domain(hass: HomeAssistant) -> None:
    """Once per HA start: the stop service/intent and the watcher of HA's timers."""
    from .timers import stop, stop_sentences
    from .timers.ha_timers import HA_TIMERS, HaTimerWatcher

    await stop.async_setup(hass)
    stop_sentences.async_setup(hass)
    watcher = hass.data[HA_TIMERS] = HaTimerWatcher(hass)
    await watcher.async_start()

    @callback
    def stop_watcher(_event: Event) -> None:
        watcher.async_stop()

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop_watcher)
