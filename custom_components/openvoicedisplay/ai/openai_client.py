"""OpenAI client of the official OpenAI Conversation integration (its key and HA's HTTP client)."""

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from ..const import DOMAIN


def openai_client(hass: HomeAssistant) -> Any:
    client = next(
        (e.runtime_data for e in hass.config_entries.async_loaded_entries("openai_conversation")),
        None,
    )
    if client is None:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="openai_not_set_up")
    return client
