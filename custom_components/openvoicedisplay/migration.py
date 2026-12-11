"""Config entry migration. Entries of the first release (minor `FIRST_MINOR`) and later migrate
step by step; older ones (from before the first release) have to be added again.

A step takes hass and the options of the assistant entry (the household's options) and returns
the new ones. Changing a default? Add a step that writes the old default explicitly when the key is
absent, so only new installs get the new default. Removing an option? Drop it in a step. Bump
`OpenVoiceDisplayConfigFlow.MINOR_VERSION` together with the new step."""

import logging
from collections.abc import Callable
from typing import Any

from homeassistant.core import HomeAssistant

from .config_flow import OpenVoiceDisplayConfigFlow
from .const import ASSISTANT_ID
from .data import OpenVoiceDisplayConfigEntry

_LOGGER = logging.getLogger(__name__)

FIRST_MINOR = 9

Options = dict[str, Any]
Step = Callable[[HomeAssistant, Options], Options]


# index i migrates minor FIRST_MINOR + i to FIRST_MINOR + i + 1
STEPS: list[Step] = []


async def async_migrate_entry(hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> bool:
    if entry.version != OpenVoiceDisplayConfigFlow.VERSION or not (
        FIRST_MINOR <= entry.minor_version <= OpenVoiceDisplayConfigFlow.MINOR_VERSION
    ):
        _LOGGER.error(
            "Cannot migrate config entry %s from version %s.%s; remove it and add it again",
            entry.title,
            entry.version,
            entry.minor_version,
        )
        return False
    options: Options = dict(entry.options)
    if entry.unique_id == ASSISTANT_ID:
        for step in STEPS[entry.minor_version - FIRST_MINOR :]:
            options = step(hass, options)
    if entry.minor_version != OpenVoiceDisplayConfigFlow.MINOR_VERSION:
        hass.config_entries.async_update_entry(
            entry, options=options, minor_version=OpenVoiceDisplayConfigFlow.MINOR_VERSION
        )
    return True
