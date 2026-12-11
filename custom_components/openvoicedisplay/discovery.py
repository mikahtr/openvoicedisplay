"""Offer every assist_satellite that has no OpenVoiceDisplay device as a discovered device."""

from collections.abc import Callable

from homeassistant.config_entries import SOURCE_INTEGRATION_DISCOVERY
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import discovery_flow
from homeassistant.helpers import entity_registry as er

from .const import CONF_SATELLITE, DOMAIN


@callback
def async_discover(hass: HomeAssistant) -> None:
    """Start a discovery flow for each enabled satellite whose device has no entry (an ignored
    one counts as having one)."""
    for entity in er.async_get(hass).entities.values():
        if entity.domain != "assist_satellite" or entity.disabled or not entity.device_id:
            continue
        if hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, entity.device_id):
            continue
        discovery_flow.async_create_flow(
            hass,
            DOMAIN,
            {"source": SOURCE_INTEGRATION_DISCOVERY},
            {CONF_SATELLITE: entity.entity_id},
        )


@callback
def async_watch_satellites(hass: HomeAssistant) -> Callable[[], None]:
    """Discover again when an assist_satellite entity is registered. Returns the unsubscribe."""

    @callback
    def registered(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if event.data["action"] == "create" and event.data["entity_id"].startswith(
            "assist_satellite."
        ):
            async_discover(hass)

    return hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, registered)
