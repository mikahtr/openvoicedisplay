"""Whether Home Assistant knows an entity id."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er


def entity_exists(hass: HomeAssistant, entity_id: str) -> bool:
    """Known to the entity registry or at least present as a state (calendars, weather)."""
    return er.async_get(hass).async_get(entity_id) is not None or (
        hass.states.get(entity_id) is not None
    )
