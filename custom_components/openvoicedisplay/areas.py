"""Area helpers shared by the core and the modules."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er


def area_entities(hass: HomeAssistant, area_id: str) -> list[str]:
    """Like the template function: entities in the area, or on a device in it without own area."""
    ents, devs = er.async_get(hass), dr.async_get(hass)
    out = [e.entity_id for e in er.async_entries_for_area(ents, area_id)]
    for d in dr.async_entries_for_area(devs, area_id):
        out += [
            e.entity_id
            for e in er.async_entries_for_device(ents, d.id)
            if e.area_id is None and e.entity_id not in out
        ]
    return out


def device_area(hass: HomeAssistant, device_id: str | None) -> str:
    device = dr.async_get(hass).async_get(device_id) if device_id else None
    return (device.area_id if device else None) or ""


def entity_area(hass: HomeAssistant, entity_id: str) -> str:
    """Area of the entity, else of its device (as HA templates do); "" without one."""
    entity = er.async_get(hass).async_get(entity_id)
    if entity is None:
        return ""
    return entity.area_id or device_area(hass, entity.device_id)
