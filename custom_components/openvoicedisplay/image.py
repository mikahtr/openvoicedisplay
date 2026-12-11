"""Latest display-agent photo of a display device (served by HA's authenticated image proxy)."""

from homeassistant.components.image import ImageEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import ASSISTANT_ID
from .data import OpenVoiceDisplayConfigEntry
from .entity import OpenVoiceDisplayEntity

PARALLEL_UPDATES = 0  # push entities, nothing polled


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OpenVoiceDisplayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    if entry.unique_id == ASSISTANT_ID or entry.runtime_data.display is None:
        return
    entry.runtime_data.photo = photo = DisplayPhoto(hass, entry)
    async_add_entities([photo])


class DisplayPhoto(OpenVoiceDisplayEntity, ImageEntity):
    """Holds the bytes of the newest photo only; cards read `entity_picture` from the state."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC  # not on generated dashboards

    def __init__(self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
        OpenVoiceDisplayEntity.__init__(self, hass, entry, "photo")
        ImageEntity.__init__(self, hass)
        self._data: bytes | None = None

    def set_photo(self, data: bytes, content_type: str) -> None:
        self._data = data
        self._attr_content_type = content_type
        self._attr_image_last_updated = dt_util.utcnow()
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        return self._data
