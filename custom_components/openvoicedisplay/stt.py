"""Speech to text: the entities of the assistant entry's running modules (assistant/speech)."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .assistant.setup import assistant_stt
from .const import ASSISTANT_ID
from .data import OpenVoiceDisplayConfigEntry

PARALLEL_UPDATES = 0  # the transcriptions of several satellites run side by side


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OpenVoiceDisplayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    if entry.unique_id == ASSISTANT_ID and (entities := assistant_stt(hass)):
        async_add_entities(entities)
