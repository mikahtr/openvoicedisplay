"""Runtime data of a stand-in assistant entry, for tests that need no real setup."""

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.data import AssistantData


def fake_assistant_data(hass: HomeAssistant, **fields: Any) -> AssistantData:
    """A loaded-looking assistant entry whose runtime data holds `fields` (others None)."""
    data = AssistantData(**{"brake": None, "command_history": None, **fields})
    entry = MockConfigEntry(
        domain="openvoicedisplay", unique_id="assistant", state=ConfigEntryState.LOADED
    )
    entry.add_to_hass(hass)
    entry.runtime_data = data
    return data
