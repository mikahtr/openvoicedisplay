"""Household defaults for the satellites: the wake word and wake sound chosen once in the main
settings are written into the entities of the linked devices. The device entity stays the truth;
nothing is written back and an empty default touches nothing."""

import logging

from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant

from . import settings
from .const import (
    CONF_HOUSEHOLD_WAKE_SOUND,
    CONF_HOUSEHOLD_WAKE_WORD,
)
from .data import device_entries
from .device_links import DeviceLinks, normalize_name

_LOGGER = logging.getLogger(__name__)

SOUND_ON = "on"
SOUND_OFF = "off"
NO_SOUND = {"none", "off"}  # options of a select that mean "no wake sound"
NO_WORD = {"none", "nowakeword"}  # options of a wake-word select that mean "no wake word"


def _options(hass: HomeAssistant, entity_id: str | None) -> list[str]:
    state = hass.states.get(entity_id) if entity_id else None
    return [str(o) for o in state.attributes.get("options", [])] if state else []


def _match(options: list[str], wanted: str) -> str | None:
    """The option that is the wanted one, ignoring case, spaces and underscores."""
    return next((o for o in options if normalize_name(o) == normalize_name(wanted)), None)


def loaded_links(hass: HomeAssistant) -> list[DeviceLinks]:
    """The links of every loaded satellite device of OpenVoiceDisplay."""
    return [e.runtime_data.links for e in device_entries(hass, loaded=True)]


def wake_word_choices(hass: HomeAssistant) -> dict[str, bool]:
    """Every wake word the linked devices offer (first spelling seen), True if all devices with a
    wake-word select offer it."""
    offered = [
        {
            normalize_name(o): o
            for o in _options(hass, links.wake_word)
            if normalize_name(o) not in NO_WORD
        }
        for links in loaded_links(hass)
        if links.wake_word
    ]
    words: dict[str, str] = {}
    for device in offered:
        for key, word in device.items():
            words.setdefault(key, word)
    return {word: all(key in device for device in offered) for key, word in words.items()}


def wake_sound_choices(hass: HomeAssistant) -> list[str]:
    """On and off (as a switch or a select offers them) and every sound name the selects offer."""
    sounds: dict[str, str] = {}
    for links in loaded_links(hass):
        for option in _options(hass, links.wake_sound):
            if normalize_name(option) not in NO_SOUND:
                sounds.setdefault(normalize_name(option), option)
    return [SOUND_OFF, SOUND_ON, *sounds.values()]


async def _call(hass: HomeAssistant, domain: str, service: str, **data: str) -> None:
    await hass.services.async_call(domain, service, data, blocking=True)


async def _apply_wake_word(hass: HomeAssistant, links: DeviceLinks, wanted: str) -> None:
    option = _match(_options(hass, links.wake_word), wanted)
    entity_id = links.wake_word
    state = hass.states.get(entity_id) if entity_id else None
    if entity_id and option and state and state.state != option:
        await _call(hass, "select", "select_option", entity_id=entity_id, option=option)


async def _apply_wake_sound(hass: HomeAssistant, links: DeviceLinks, wanted: str) -> None:
    entity_id = links.wake_sound
    state = hass.states.get(entity_id) if entity_id else None
    if not entity_id or state is None:
        return
    if entity_id.startswith("switch."):
        on = wanted != SOUND_OFF
        if (state.state == STATE_ON) != on:
            await _call(hass, "switch", "turn_on" if on else "turn_off", entity_id=entity_id)
        return
    options = _options(hass, entity_id)
    if wanted == SOUND_OFF:
        option = next((o for o in options if normalize_name(o) in NO_SOUND), None)
    else:
        option = _match(options, wanted)
    if option and state.state != option:
        await _call(hass, "select", "select_option", entity_id=entity_id, option=option)


async def async_apply_defaults(hass: HomeAssistant, links: list[DeviceLinks] | None = None) -> None:
    """Write the household defaults into the given devices (all loaded ones by default)."""
    main = settings.main_entry(hass)
    if main is None:
        return
    word = settings.get(hass, main.options, CONF_HOUSEHOLD_WAKE_WORD)
    sound = settings.get(hass, main.options, CONF_HOUSEHOLD_WAKE_SOUND)
    for device in loaded_links(hass) if links is None else links:
        for apply, wanted in ((_apply_wake_word, word), (_apply_wake_sound, sound)):
            if wanted:
                try:
                    await apply(hass, device, wanted)
                except Exception:
                    _LOGGER.warning("Household default for %s failed", device.satellite)
