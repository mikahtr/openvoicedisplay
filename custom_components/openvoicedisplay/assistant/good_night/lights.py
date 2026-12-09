"""Lights of a satellite's area for the evening routine: its trigger (the last light goes off) and
the good night's lights-off."""

import logging

from homeassistant.const import STATE_ON
from homeassistant.core import EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from ... import data
from ...areas import area_entities, entity_area

_LOGGER = logging.getLogger(__name__)


def satellites(hass: HomeAssistant) -> list[tuple[str, str]]:
    """(device id, satellite entity) of the loaded openvoicedisplay devices."""
    out = []
    for entry in data.device_entries(hass, loaded=True):
        device = entry.runtime_data
        if device.links.satellite:
            out.append((device.device_id, device.links.satellite))
    return out


def area_lights(hass: HomeAssistant, satellite: str | None) -> list[str]:
    area_id = entity_area(hass, satellite) if satellite else ""
    entities = area_entities(hass, area_id) if area_id else []
    return [e for e in entities if e.startswith("light.")]


@callback
def is_light(event_data: EventStateChangedData) -> bool:
    return event_data["entity_id"].startswith("light.")


def went_dark(hass: HomeAssistant, event_data: EventStateChangedData) -> list[str]:
    """Devices whose area's last light this state change turned off."""
    new, old = event_data["new_state"], event_data["old_state"]
    if new is None or old is None or new.state != "off" or old.state != STATE_ON:
        return []
    out = []
    for device_id, satellite in satellites(hass):
        lights = area_lights(hass, satellite)
        if new.entity_id in lights and not any(hass.states.is_state(e, STATE_ON) for e in lights):
            out.append(device_id)
    return out


async def async_lights_off(hass: HomeAssistant, device_id: str) -> None:
    """Turn off the lights that are on in the device's area; failures are only logged."""
    lights = [
        e
        for e in area_lights(hass, dict(satellites(hass)).get(device_id))
        if hass.states.is_state(e, STATE_ON)
    ]
    if not lights:
        return
    try:
        await hass.services.async_call("light", "turn_off", {"entity_id": lights}, blocking=True)
    except HomeAssistantError as err:  # the routine goes on without them
        _LOGGER.warning("Good night: lights could not be turned off: %s", err)
