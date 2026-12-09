"""Data sources of the main entry: reload when the weather entity appears (sensors: sensor.py,
the refresh service: services.py)."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_added_domain

from .. import settings
from ..const import CONF_WEATHER


@callback
def async_setup_data(hass: HomeAssistant, entry: ConfigEntry) -> None:
    if not settings.get(hass, entry.options, CONF_WEATHER):
        # derived from the first weather entity and none is loaded yet: reload when one appears
        remove: list[CALLBACK_TYPE] = []

        def unsubscribe() -> None:
            if remove:
                remove.pop()()

        @callback
        def weather_appeared(_event: object) -> None:
            if settings.get(hass, entry.options, CONF_WEATHER):
                unsubscribe()  # one reload, however many weather entities appear together
                hass.config_entries.async_schedule_reload(entry.entry_id)

        remove.append(async_track_state_added_domain(hass, "weather", weather_appeared))
        entry.async_on_unload(unsubscribe)
