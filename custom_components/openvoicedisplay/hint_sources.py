"""Hint sources: entities whose `chips` attribute the clock shows as hint chips.

Another integration adds its entity with `register_hint_source`. A chip is a text or
``{text, calendar?, early?, event?, confirm?}``; ``event`` (an event title) leaves the chip out
while that event has its own chip; ``confirm = {id, service, data, ask}`` makes it ask for a
second tap (`ask` is shown) and then call `service` (``domain.name``) with `data`."""

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

HINT_SOURCES: HassKey[list[str]] = HassKey(f"{DOMAIN}_hint_sources")


def register_hint_source(hass: HomeAssistant, entity_id: str) -> CALLBACK_TYPE:
    """Show the chips of `entity_id`; returns the function that removes it again."""
    sources = hass.data.setdefault(HINT_SOURCES, [])
    sources.append(entity_id)

    @callback
    def remove() -> None:
        if entity_id in sources:
            sources.remove(entity_id)

    return remove


def hint_sources(hass: HomeAssistant) -> list[str]:
    # HassDict.get is typed for HassKey[Iterable[str]], and HassKey is invariant
    return list(hass.data.get(HINT_SOURCES, []))  # type: ignore[arg-type]
