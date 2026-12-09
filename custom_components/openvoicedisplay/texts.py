"""Runtime texts (spoken answers, notifications) per language.

Files: ``texts/<lang>.json``, flat dotted keys (``music.playing``), ``{placeholder}`` templates.
Fallback language is ``en``. Policy: docs/conventions.md.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

from . import resources, settings
from .const import CONF_USER_NAME

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

FALLBACK = "en"


def normalize(language: str | None) -> str:
    """``de-DE`` -> ``de``; a language without texts -> fallback."""
    base = resources.normalize(language)
    return base if base in resources.languages("texts") else FALLBACK


def text(language: str | None, key: str, **values: object) -> str:
    """Template for ``key`` in ``language`` (fallback ``en``, ``de``) filled with ``values``."""
    found = resources.find("texts", language, key)
    if found is None:
        raise KeyError(key)
    template = found[1]
    return template.format(**values) if values else template


def clock(language: str | None, value: dt.time | dt.datetime, short: bool = False) -> str:
    """Spoken time; short has no "o'clock" word for other than full hours (alarm times)."""
    if value.minute == 0:
        return text(language, "clock.hour", hour=value.hour)
    if short:
        return f"{value.hour}:{value.minute:02d}"
    return text(language, "clock.hour_minute", hour=value.hour, minute=value.minute)


def join_and(language: str | None, parts: list[str]) -> str:
    """ "a, b and c"."""
    if len(parts) < 2:
        return "".join(parts)
    return f"{', '.join(parts[:-1])} {text(language, 'list.and')} {parts[-1]}"


def user_name(hass: HomeAssistant, entry: ConfigEntry, language: str | None = None) -> str:
    """Whom the assistant speaks about: the option user_name (else the only person of Home
    Assistant), else a neutral word."""
    return str(settings.get(hass, entry.options, CONF_USER_NAME)).strip() or text(
        language, "user.default_name"
    )
