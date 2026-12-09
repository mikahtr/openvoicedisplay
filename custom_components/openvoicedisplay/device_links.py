"""Find the entities that belong to a satellite's HA device."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_ALARM,
    CONF_AUTO_BRIGHTNESS,
    CONF_BRIGHTNESS,
    CONF_DND,
    CONF_LIGHT_SENSOR,
    CONF_MEDIA_PLAYER,
    CONF_MUSIC_PLAYER,
    CONF_MUTE,
    CONF_REFRESH,
    CONF_SATELLITE,
    CONF_WAKE_THRESHOLD,
)


@dataclass(frozen=True)
class DeviceLinks:
    """Entities openvoicedisplay uses on one satellite device."""

    satellite: str
    alarm: str | None
    media_player: str | None
    wake_threshold: str | None
    brightness: str | None = None
    mute: str | None = None
    music_player: str | None = None
    refresh: str | None = None
    stt: str | None = None
    light_sensor: str | None = None
    dnd: str | None = None
    auto_brightness: str | None = None
    wake_word: str | None = None
    wake_sound: str | None = None
    screen: str | None = None
    alarm_sound: str | None = None


def satellite_device_id(hass: HomeAssistant, satellite_entity_id: str) -> str | None:
    """HA device id of the satellite entity."""
    entry = er.async_get(hass).async_get(satellite_entity_id)
    return entry.device_id if entry else None


@dataclass(frozen=True)
class Rule:
    """How to recognise one kind of entity on a device. Tried in this order: translation key (or
    entity id suffix, the VACA way), original name, device class, then any entity of the domain if
    `any_of_domain`. Names compare lower case without spaces and underscores."""

    domains: tuple[str, ...]
    keys: tuple[str, ...] = ()
    names: tuple[str, ...] = ()
    device_classes: tuple[str, ...] = ()
    any_of_domain: bool = False


def normalize_name(name: str | None) -> str:
    return (name or "").lower().replace(" ", "").replace("_", "")


RULES = {
    "alarm": Rule(("switch",), keys=("alarm",)),
    "media_player": Rule(
        ("media_player",), keys=("media_player",), names=("mediaplayer",), any_of_domain=True
    ),
    "wake_threshold": Rule(("number",), keys=("wake_word_threshold",)),
    "brightness": Rule(
        ("number",),
        keys=("screen_brightness",),
        names=("screenbrightness", "displaybrightness", "brightness"),
    ),
    "mute": Rule(("switch",), keys=("mute",), names=("mute", "microphonemute", "micmute")),
    "refresh": Rule(("button",), keys=("refresh",), names=("refresh", "reload")),
    "stt": Rule(("sensor",), keys=("stt",)),
    "light_sensor": Rule(
        ("sensor",),
        keys=("light_level",),
        names=("lightlevel", "ambientlight"),
        device_classes=("illuminance",),
    ),
    "dnd": Rule(("switch",), keys=("do_not_disturb",), names=("donotdisturb",)),
    "auto_brightness": Rule(
        ("switch",),
        keys=("auto_brightness",),
        names=("autobrightness", "automaticbrightness", "adaptivebrightness"),
    ),
    "wake_word": Rule(("select",), keys=("wake_word",), names=("wakeword", "wakeword1")),
    "wake_sound": Rule(
        ("select", "switch"),
        keys=("wake_word_sound",),
        names=("wakesound", "wakewordsound"),
    ),
    "screen": Rule(("switch",), keys=("screen_on",), names=("screen", "display")),
    "alarm_sound": Rule(("select",), keys=("alarm_sound",), names=("alarmsound",)),
}


def find_entity(entries: list[er.RegistryEntry], rule: Rule) -> str | None:
    """The entity of the device that the rule recognises, best kind of match first."""
    candidates = [e for e in entries if e.domain in rule.domains and not e.disabled]
    tests = (
        lambda e: any(e.translation_key == k or e.entity_id.endswith(f"_{k}") for k in rule.keys),
        lambda e: normalize_name(e.original_name) in rule.names,
        lambda e: (e.original_device_class or e.device_class) in rule.device_classes,
        lambda e: rule.any_of_domain,
    )
    for test in tests:
        for entry in candidates:
            if test(entry):
                return entry.entity_id
    return None


def derive_links(hass: HomeAssistant, satellite_entity_id: str) -> DeviceLinks:
    """Find the entities openvoicedisplay uses on the satellite's device, whatever app provides
    it."""
    device_id = satellite_device_id(hass, satellite_entity_id)
    entries = er.async_entries_for_device(er.async_get(hass), device_id) if device_id else []
    found = {field: find_entity(entries, rule) for field, rule in RULES.items()}
    return DeviceLinks(satellite=satellite_entity_id, music_player=found["media_player"], **found)


def links_from_entry(hass: HomeAssistant, entry: ConfigEntry) -> DeviceLinks:
    """Derived links, overridden by whatever the user set in the options."""
    derived = derive_links(hass, entry.data[CONF_SATELLITE])
    options = entry.options
    return DeviceLinks(
        satellite=derived.satellite,
        alarm=options.get(CONF_ALARM, derived.alarm),
        media_player=options.get(CONF_MEDIA_PLAYER, derived.media_player),
        wake_threshold=options.get(CONF_WAKE_THRESHOLD, derived.wake_threshold),
        brightness=options.get(CONF_BRIGHTNESS, derived.brightness),
        mute=options.get(CONF_MUTE, derived.mute),
        music_player=options.get(CONF_MUSIC_PLAYER, derived.music_player),
        refresh=options.get(CONF_REFRESH, derived.refresh),
        stt=derived.stt,
        light_sensor=options.get(CONF_LIGHT_SENSOR, derived.light_sensor),
        dnd=options.get(CONF_DND, derived.dnd),
        auto_brightness=options.get(CONF_AUTO_BRIGHTNESS, derived.auto_brightness),
        wake_word=derived.wake_word,
        wake_sound=derived.wake_sound,
        screen=derived.screen,
        alarm_sound=derived.alarm_sound,
    )


LINK_FIELDS = {
    CONF_ALARM: "alarm",
    CONF_MEDIA_PLAYER: "media_player",
    CONF_WAKE_THRESHOLD: "wake_threshold",
    CONF_BRIGHTNESS: "brightness",
    CONF_MUTE: "mute",
    CONF_MUSIC_PLAYER: "music_player",
    CONF_REFRESH: "refresh",
    CONF_LIGHT_SENSOR: "light_sensor",
    CONF_DND: "dnd",
    CONF_AUTO_BRIGHTNESS: "auto_brightness",
}


def strip_derived_links(
    hass: HomeAssistant, satellite_entity_id: str, options: Mapping[str, Any]
) -> dict[str, Any]:
    """Options without the stored links that the derivation finds anyway or that name an entity
    that does not exist (the derived link or none is used then)."""
    derived = derive_links(hass, satellite_entity_id)
    registry = er.async_get(hass)
    out = dict(options)
    for key, field in LINK_FIELDS.items():
        value = out.get(key)
        if value is None:
            continue
        gone = registry.async_get(value) is None and hass.states.get(value) is None
        if value == getattr(derived, field) or gone:
            del out[key]
    return out
