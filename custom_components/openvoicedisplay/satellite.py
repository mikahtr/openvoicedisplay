"""Satellite activity events and last used satellite."""

import asyncio
from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util.hass_dict import HassKey

from . import quiet
from .const import DOMAIN, EVENT_SATELLITE
from .features import FeatureOptions

LAST_DEVICE_KEY = HassKey[str](
    f"{DOMAIN}_last_device"
)  # device id of the last satellite that listened
WORKING = ("responding", "processing")
ANNOUNCE = 1  # AssistSatelliteEntityFeature.ANNOUNCE
START_CONVERSATION = 2  # AssistSatelliteEntityFeature.START_CONVERSATION (its module needs mutagen)
LOCKS = HassKey[dict[str, asyncio.Lock]](f"{DOMAIN}_speaking_locks")


def speaking_lock(hass: HomeAssistant, satellite: str) -> asyncio.Lock:
    """One lock per satellite, held from waiting until the speech is done (no talking over)."""
    return hass.data.setdefault(LOCKS, {}).setdefault(satellite, asyncio.Lock())


def someone_home(hass: HomeAssistant, presence: str) -> bool:
    """The presence entity is "home"; without one, at least one person is in the home zone. A
    count of 0 blocks only while someone is tracked: untracked persons stay unknown, and a home
    zone that is missing or has no count blocks nothing."""
    if presence:
        return hass.states.is_state(presence, "home")
    zone = hass.states.get("zone.home")
    if zone is None or not zone.state.isdigit() or int(zone.state) > 0:
        return True
    return not any(
        s.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE) for s in hass.states.async_all("person")
    )


def may_speak(hass: HomeAssistant, device_entry: ConfigEntry) -> bool:
    """Someone is home and the device is not quiet."""
    presence = FeatureOptions.from_entry(device_entry).presence_entity
    return someone_home(hass, presence) and not quiet.reasons(hass, device_entry)


def can_ask(hass: HomeAssistant, satellite: str) -> bool:
    """The satellite can start a conversation (ask a question)."""
    state = hass.states.get(satellite)
    return bool(state and state.attributes.get("supported_features", 0) & START_CONVERSATION)


def can_announce(hass: HomeAssistant, satellite: str) -> bool:
    """The satellite can play announcements."""
    state = hass.states.get(satellite)
    return bool(state and state.attributes.get("supported_features", 0) & ANNOUNCE)


async def wait_idle(hass: HomeAssistant, satellite: str, settle: float, timeout: float) -> bool:
    """True once the satellite stayed idle for `settle` seconds, False after `timeout` seconds."""
    changed = asyncio.Event()

    @callback
    def on_change(event: Event[EventStateChangedData]) -> None:
        changed.set()

    unsub = async_track_state_change_event(hass, satellite, on_change)
    try:
        async with asyncio.timeout(timeout):
            while True:
                changed.clear()
                idle = hass.states.is_state(satellite, "idle")
                try:
                    async with asyncio.timeout(settle if idle else None):
                        await changed.wait()
                except TimeoutError:
                    return True
    except TimeoutError:
        return False
    finally:
        unsub()


async def async_setup(hass: HomeAssistant, entry: ConfigEntry) -> Callable[[], None] | None:
    device_id = entry.runtime_data.device_id

    @callback
    def changed(event: Event[EventStateChangedData]) -> None:
        new, old = event.data["new_state"], event.data["old_state"]
        if new is None or old is None or new.state == old.state:
            return
        if new.state == "listening":
            hass.data[LAST_DEVICE_KEY] = device_id
            kind = "listening"
        elif new.state in WORKING:
            kind = new.state
        elif new.state == "idle" and old.state in WORKING:
            kind = "finished"
        elif new.state == "idle" and old.state == "listening":
            kind = "dropped"  # wake word without a command
        elif new.state == "unavailable" and old.state in (*WORKING, "listening"):
            kind = "unavailable"  # dropped out mid-turn
        else:
            return
        hass.bus.async_fire(EVENT_SATELLITE, {"device_id": device_id, "kind": kind})

    return async_track_state_change_event(hass, entry.runtime_data.links.satellite, changed)
