"""Small helpers shared by the assistant modules."""

import os
import re
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .. import settings
from ..const import CONF_PAUSE_ENTITY
from ..data import assistant_data

_WORD = re.compile(r"\w+")  # Jinja's wordcount


def paused(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Optional AI calls (memory, display agent, ...) are skipped while the pause entity is on
    or the cost level is save or stop."""
    if (data := assistant_data(hass)) and data.brake.saving():
        return True
    pause = settings.get(hass, entry.options, CONF_PAUSE_ENTITY)
    return bool(pause and hass.states.is_state(pause, "on"))


def in_config_dir(hass: HomeAssistant, path: str) -> str | None:
    """Absolute path if it lies inside the config folder (relative paths start there). Blocking."""
    base = os.path.realpath(hass.config.config_dir)
    full = os.path.realpath(os.path.join(base, path))
    return full if full.startswith(base + os.sep) else None


def is_trivial(tool_calls: list[dict[str, Any]], answer: str, action_tools: list[str]) -> bool:
    """Short answers, or short confirmations of pure actions, are not worth remembering/showing."""
    tools = [c.get("name") for c in tool_calls or []]
    words = len(_WORD.findall((answer or "").strip()))
    return words < 4 or (words <= 12 and bool(tools) and all(t in action_tools for t in tools))
