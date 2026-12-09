"""Setup of the display part of a satellite entry: controller, night brightness, listeners."""

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_state_change_event

from ..const import SIGNAL_MAIN_OPTIONS, SIGNAL_STT_STREAM
from ..data import OpenVoiceDisplayConfigEntry, household
from ..timers.engine import ENGINE
from . import websocket
from .controller import DisplayController, Mode
from .night import NightBrightness
from .views import stored_views


async def async_setup_display(
    hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry, browser_id: str
) -> None:
    data = entry.runtime_data
    home_view, views = stored_views(hass)
    display = DisplayController(
        hass,
        data.device_id,
        household(hass),
        home_view,
        views,
        hass.data[ENGINE],
    )
    await display.async_start()
    night = NightBrightness(hass, entry.entry_id, data.links, data.settings)
    await night.async_load()
    data.browser_id, data.display, data.night = browser_id, display, night
    entry.async_on_unload(display.async_stop)

    @callback
    def views_changed() -> None:
        if stored_views(hass) != (home_view, views):
            hass.async_create_task(hass.config_entries.async_reload(entry.entry_id))

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_MAIN_OPTIONS, views_changed))

    @callback
    def satellite_changed(event: Event[EventStateChangedData]) -> None:
        if new := event.data["new_state"]:
            display.satellite_state(new.state)

    entry.async_on_unload(
        async_track_state_change_event(hass, data.links.satellite, satellite_changed)
    )
    if (current := hass.states.get(data.links.satellite)) is not None:
        display.satellite_state(current.state)  # e.g. setup while the satellite listens

    @callback
    def stt_stream(device_id: str | None, active: bool) -> None:
        if device_id == entry.unique_id:  # the satellite device
            display.stt_stream(active)

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_STT_STREAM, stt_stream))
    last_mode = display.mode

    @callback
    def mode_changed() -> None:
        nonlocal last_mode
        if display.mode is last_mode:
            return
        if display.mode is Mode.NIGHT:
            hass.async_create_task(night.entered())
        elif last_mode is Mode.NIGHT:
            hass.async_create_task(night.left())
        last_mode = display.mode

    entry.async_on_unload(display.add_listener(mode_changed))

    @callback
    def loaded() -> None:
        if entry.state is ConfigEntryState.LOADED:
            websocket.async_display_ready(hass)

    entry.async_on_unload(entry.async_on_state_change(loaded))
