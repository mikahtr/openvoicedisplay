"""The OpenAI client is borrowed from the official OpenAI Conversation integration."""

import pytest
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.ai.openai_client import openai_client


async def test_without_the_official_integration_it_is_an_error(hass) -> None:
    with pytest.raises(HomeAssistantError, match="openai_not_set_up"):
        openai_client(hass)


async def test_unloaded_entry_does_not_count(hass) -> None:
    MockConfigEntry(domain="openai_conversation").add_to_hass(hass)  # never set up
    with pytest.raises(HomeAssistantError):
        openai_client(hass)


async def test_returns_the_loaded_entrys_client(hass) -> None:
    from homeassistant.config_entries import ConfigEntryState

    client = object()
    entry = MockConfigEntry(domain="openai_conversation", state=ConfigEntryState.LOADED, data={})
    entry.runtime_data = client
    entry.add_to_hass(hass)
    assert openai_client(hass) is client
