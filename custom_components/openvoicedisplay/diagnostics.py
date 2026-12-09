"""Diagnostics of both entry types (satellite, main entry); secrets redacted."""

import dataclasses
import re
from collections.abc import Iterator
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant

from .const import ASSISTANT_ID, CONF_BROWSER_ID, CONF_TAVILY_KEY
from .timers.engine import ENGINE

# credentials, account logins and URLs (a URL may carry a token), also of options another
# integration left in the entry; the browser id identifies a display. Diagnostics end up in
# public issues, so what users wrote about themselves goes too: names (theirs, of timers),
# city, notes, prompts.
TO_REDACT = {CONF_TAVILY_KEY, CONF_BROWSER_ID}
SECRET_KEY = re.compile(r"key|token|password|secret|username|url|name|city|notes|prompt", re.I)


def _keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _keys(item)


def _redact(value: Any) -> Any:
    secret = {k for k in _keys(value) if SECRET_KEY.search(k)}
    return async_redact_data(value, TO_REDACT | secret)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "entry": {
            "title": entry.title,
            "unique_id": entry.unique_id,
            "version": entry.version,
            "state": entry.state.value,
            "data": _redact(dict(entry.data)),
            "options": _redact(dict(entry.options)),
        }
    }
    if entry.unique_id == ASSISTANT_ID or entry.state is not ConfigEntryState.LOADED:
        return out
    data = entry.runtime_data
    display = data.display
    out["runtime"] = _redact(
        {
            "device_id": data.device_id,
            "links": dataclasses.asdict(data.links),
            "settings": dataclasses.asdict(data.settings),
            "browser_id": data.browser_id,
            "display": {"view": display.view, "mode": display.mode.value} if display else None,
            "timers": [t.as_dict() for t in hass.data[ENGINE].list(data.device_id)],
        }
    )
    return out
