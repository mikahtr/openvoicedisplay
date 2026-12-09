"""Quiet state per device: binary_sensor.<dev>_quiet."""

from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_STATE_CHANGED, STATE_ON
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback

from .areas import area_entities, device_area, entity_area
from .display.controller import Mode
from .features import FeatureOptions

# the stable reason codes (attribute of the quiet sensor) → states of the reason sensor
REASON_STATES = {
    "night": "night",
    "dnd": "do_not_disturb",
    "music": "music",
    "busy": "busy",
}


def reasons(hass: HomeAssistant, entry: ConfigEntry) -> list[str]:
    """Why the device should stay quiet: night, dnd, music, busy (empty = not quiet)."""
    data = entry.runtime_data
    links = data.links
    options = FeatureOptions.from_entry(entry)
    out = []
    if data.display and data.display.mode is Mode.NIGHT:
        out.append("night")
    if links.dnd and hass.states.is_state(links.dnd, STATE_ON):
        out.append("dnd")
    area_id = entity_area(hass, links.satellite) or device_area(hass, data.device_id)
    if area_id and any(
        e.startswith("media_player.")
        and e != links.media_player
        and hass.states.is_state(e, "playing")
        for e in area_entities(hass, area_id)
    ):
        out.append("music")
    if any(hass.states.is_state(e, STATE_ON) for e in options.busy_entities):
        out.append("busy")
    return out


@callback
def async_track(
    hass: HomeAssistant, entry: ConfigEntry, changed: Callable[[], None]
) -> Callable[[], None]:
    """Call `changed` whenever an input of `reasons` may have changed; returns the unsubscriber."""
    data = entry.runtime_data
    watched = {e for e in (data.links.dnd, *FeatureOptions.from_entry(entry).busy_entities) if e}

    @callback
    def relevant(event_data: EventStateChangedData) -> bool:
        entity_id = event_data["entity_id"]
        return entity_id in watched or entity_id.startswith("media_player.")

    @callback
    def state_changed(_event: Event[EventStateChangedData]) -> None:
        changed()

    unsubs = [hass.bus.async_listen(EVENT_STATE_CHANGED, state_changed, event_filter=relevant)]
    if data.display:
        unsubs.append(data.display.add_listener(changed))

    @callback
    def unsub() -> None:
        for u in unsubs:
            u()

    return unsub


async def async_setup(hass: HomeAssistant, entry: ConfigEntry) -> Callable[[], None] | None:
    return None  # nothing to wire: the sensor and the reminders call reasons()/async_track()
