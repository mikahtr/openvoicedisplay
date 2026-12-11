"""Runtime data per config entry (device entries, the assistant entry) and the household values."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.util.hass_dict import HassKey

from .const import (
    CONF_SATELLITE,
    DEFAULT_ALARM_THRESHOLD,
    DEFAULT_ALARM_VOLUME,
    DEFAULT_DISPLAY_SIZE,
    DEFAULT_EXTEND_MINUTES,
    DEFAULT_NIGHT_BRIGHTNESS,
    DEFAULT_RETURN_SECONDS,
    DEFAULT_RING_TIMEOUT_MINUTES,
    DEFAULT_SNOOZE_MINUTES,
    DEFAULT_WARNING_SECONDS,
    DOMAIN,
)
from .device_links import DeviceLinks
from .settings import main_entry

if TYPE_CHECKING:
    from .assistant.brake import Brake
    from .assistant.command_history import CommandHistory
    from .assistant.turn_log import TurnLog
    from .data_sources.calendar import CalendarSensor
    from .display.controller import DisplayController
    from .display.night import NightBrightness
    from .end_of_turn import StartTimeout, TurnSettings
    from .entity import SatelliteAvailability
    from .image import DisplayPhoto
    from .timers.ringer import Ringer


@dataclass
class DeviceSettings:
    """Values the user tunes through number and switch entities."""

    alarm_wake_threshold: float = DEFAULT_ALARM_THRESHOLD
    night_brightness: int = DEFAULT_NIGHT_BRIGHTNESS
    display_size: int = DEFAULT_DISPLAY_SIZE
    alarm_volume: int = DEFAULT_ALARM_VOLUME
    night_auto: bool = False
    announce_reminders: bool = True
    local_answers: bool = True
    auto_brightness: bool = False


@dataclass
class Household:
    """Values that hold for the whole household: number entities of the central device."""

    snooze_minutes: int = DEFAULT_SNOOZE_MINUTES
    warning_seconds: int = DEFAULT_WARNING_SECONDS
    ring_timeout_minutes: int = DEFAULT_RING_TIMEOUT_MINUTES
    extend_minutes: int = DEFAULT_EXTEND_MINUTES
    return_seconds: int = DEFAULT_RETURN_SECONDS


HOUSEHOLD: HassKey[Household] = HassKey(f"{DOMAIN}_household")


def household(hass: HomeAssistant) -> Household:
    return hass.data.setdefault(HOUSEHOLD, Household())


@dataclass
class OpenVoiceDisplayData:
    device_id: str
    links: DeviceLinks
    settings: DeviceSettings = field(default_factory=DeviceSettings)
    ringer: Ringer | None = None
    browser_id: str = ""
    display: DisplayController | None = None
    photo: DisplayPhoto | None = None
    night: NightBrightness | None = None
    satellite: SatelliteAvailability | None = None  # for the entities that follow it


type OpenVoiceDisplayConfigEntry = ConfigEntry[OpenVoiceDisplayData]


def device_name(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """The current name of a device entry's device in HA (the user's rename first), as the entry
    title is only the name at setup time."""
    device = dr.async_get(hass).async_get(entry.unique_id or "")
    return (device and (device.name_by_user or device.name)) or entry.title


def device_entries(hass: HomeAssistant, loaded: bool = False) -> list[OpenVoiceDisplayConfigEntry]:
    """The device entries: not the assistant entry, not ignored discoveries (the satellite is in
    their data). `loaded`: only those that are set up, whose `runtime_data` is
    `OpenVoiceDisplayData`."""
    entries = (
        hass.config_entries.async_loaded_entries(DOMAIN)
        if loaded
        else hass.config_entries.async_entries(DOMAIN)
    )
    return [e for e in entries if CONF_SATELLITE in e.data]


def entry_for_device(hass: HomeAssistant, device_id: str) -> OpenVoiceDisplayConfigEntry | None:
    """Loaded openvoicedisplay entry of a satellite device."""
    entry = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, device_id)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        return None
    return entry


@dataclass
class AssistantData:
    """Runtime data of the assistant entry; the modules fill their slots while they start."""

    brake: Brake
    command_history: CommandHistory
    turn_log: TurnLog | None = None
    calendar_sensor: CalendarSensor | None = None  # sensor platform
    start_timeout: StartTimeout | None = None  # speech module
    turn: TurnSettings | None = None  # smart turn module, once its model is loaded


# a failed setup keeps its runtime_data; only these states have live data
_LIVE = (
    ConfigEntryState.SETUP_IN_PROGRESS,
    ConfigEntryState.LOADED,
    ConfigEntryState.UNLOAD_IN_PROGRESS,
)


def assistant_data(hass: HomeAssistant) -> AssistantData | None:
    """Runtime data of the assistant entry while it sets up, runs or unloads, else None."""
    entry = main_entry(hass)
    if entry is None or entry.state not in _LIVE:
        return None
    data: AssistantData | None = getattr(entry, "runtime_data", None)
    return data
