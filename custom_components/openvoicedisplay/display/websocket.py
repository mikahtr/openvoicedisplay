"""Websocket API used by the panel."""

import logging
from collections.abc import Callable
from typing import Any

import aiohttp
import probatio as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.util.hass_dict import HassKey

from ..const import CONF_BROWSER_ID, CONF_SATELLITE, DOMAIN, SIGNAL_MAIN_OPTIONS, VERSION
from ..data import OpenVoiceDisplayConfigEntry, device_entries, device_name
from .controller import DisplayController, Mode
from .geocode import GEOCODER, Geocoder
from .in_flight import Busy
from .panel_config import panel_config
from .short_titles import SHORT_TITLES, ShortTitles

_LOGGER = logging.getLogger(__name__)

# panels whose browser id was unknown when they subscribed (e.g. right after an HA restart)
WAITING: HassKey[set[Callable[[], None]]] = HassKey(f"{DOMAIN}_waiting_panels")
SOURCES_CHANGED = f"{DOMAIN}_sources_changed"
BROWSER_ID = vol.All(str, vol.Length(min=1, max=128))  # ovd-… or the VACA UUID


def entry_for_browser(hass: HomeAssistant, browser_id: str) -> OpenVoiceDisplayConfigEntry | None:
    for entry in device_entries(hass, loaded=True):
        data = entry.runtime_data
        if data.display and data.browser_id == browser_id:
            return entry
    return None


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_touch)
    websocket_api.async_register_command(hass, ws_pairable)
    websocket_api.async_register_command(hass, ws_pair)
    websocket_api.async_register_command(hass, ws_geocode)
    websocket_api.async_register_command(hass, ws_short_titles)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/subscribe",
        vol.Required("browser_id"): BROWSER_ID,
        vol.Optional("version", default=""): vol.All(str, vol.Length(max=64)),
    }
)
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    def send(event: dict[str, Any]) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], event))

    entry = entry_for_browser(hass, msg["browser_id"])
    connection.send_result(msg["id"])
    if entry is None:
        waiting = hass.data.setdefault(WAITING, set())

        def resubscribe() -> None:
            send({"type": "resubscribe"})

        waiting.add(resubscribe)
        connection.subscriptions[msg["id"]] = lambda: waiting.discard(resubscribe)
        send({"type": "unregistered", "browser_id": msg["browser_id"]})
        return
    data = entry.runtime_data
    display = data.display
    assert display is not None
    config = panel_config(hass, data, entry.options)
    send(
        {
            "type": "registered",
            "device_id": data.device_id,
            "config": config,
            "state": display.snapshot(),
        }
    )
    unsubs = [display.subscribe(send), *_resubscribe_on_new_config(hass, entry, config, send)]
    if msg["version"] != hass.data[VERSION]:
        unsubs.append(_reload_when_idle(display, send))

    def unsubscribe() -> None:
        for unsub in unsubs:
            unsub()

    connection.subscriptions[msg["id"]] = unsubscribe


@callback
def async_device_ready(hass: HomeAssistant) -> None:
    """A device entry finished loading: waiting panels subscribe again (one may be its display,
    an open setup page lists the new device)."""
    for resubscribe in list(hass.data.get(WAITING, ())):
        resubscribe()


@callback
def async_sources_changed(hass: HomeAssistant) -> None:
    """The data or assistant entry finished loading: its source entities may be live now."""
    async_dispatcher_send(hass, SOURCES_CHANGED)


def _resubscribe_on_new_config(
    hass: HomeAssistant,
    entry: OpenVoiceDisplayConfigEntry,
    config: dict[str, Any],
    send: Callable[[dict[str, Any]], None],
) -> list[Callable[[], None]]:
    """The panel got its config once: when it would be a different one now (a source entity,
    a main setting such as language or time format, HA's own language) it subscribes again."""
    done = False

    @callback
    def check(*_args: Any) -> None:
        nonlocal done
        if not done and panel_config(hass, entry.runtime_data, entry.options) != config:
            done = True
            send({"type": "resubscribe"})

    return [
        hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, check),
        hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, check),
        async_dispatcher_connect(hass, SOURCES_CHANGED, check),
        async_dispatcher_connect(hass, SIGNAL_MAIN_OPTIONS, check),
    ]


def _reload_when_idle(
    display: DisplayController, send: Callable[[dict[str, Any]], None]
) -> Callable[[], None]:
    """Reload an outdated panel only on the home view in mode normal (never mid-answer)."""
    done = False

    def check() -> None:
        nonlocal done
        if not done and display.view == display.home_view and display.mode is Mode.NORMAL:
            done = True
            send({"type": "reload"})

    unsub = display.add_listener(check)
    check()
    return unsub


def _paired(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> OpenVoiceDisplayConfigEntry | None:
    """The device of the browser; the error is sent when it is not paired. The commands that cost
    something (touch is free, geocoding and short titles are not) are for paired browsers only."""
    entry = entry_for_browser(hass, msg["browser_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_browser", "Browser is not assigned to a device")
    return entry


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/touch", vol.Required("browser_id"): BROWSER_ID}
)
@callback
def ws_touch(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (entry := _paired(hass, connection, msg)) is None:
        return
    assert entry.runtime_data.display is not None
    entry.runtime_data.display.touch()
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/pairable"})
@websocket_api.require_admin
@callback
def ws_pairable(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Devices that have no display yet: what the picker of an unpaired browser lists."""
    connection.send_result(
        msg["id"],
        [
            {"entry_id": e.entry_id, "name": device_name(hass, e)}
            for e in device_entries(hass)
            if not e.options.get(CONF_BROWSER_ID)
        ],
    )


def _device_entry(hass: HomeAssistant, wanted: str) -> ConfigEntry | None:
    """A device by entry id, HA device id, satellite entity id or name (case-insensitive)."""
    for entry in device_entries(hass):
        if wanted in (entry.entry_id, entry.unique_id, entry.data[CONF_SATELLITE]):
            return entry
    return next(
        (e for e in device_entries(hass) if device_name(hass, e).casefold() == wanted.casefold()),
        None,
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/pair",
        vol.Required("browser_id"): BROWSER_ID,
        vol.Required("device"): vol.All(str, vol.Length(min=1, max=128)),
        vol.Optional("force", default=False): bool,
    }
)
@websocket_api.require_admin
@callback
def ws_pair(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Store the browser id on a device (the entry reloads and shows its display). A device that
    already has another browser is only taken over with `force` (an explicit choice), so two
    browsers that remember the same device do not keep stealing it from each other."""
    entry = _device_entry(hass, msg["device"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_device", "No such device")
        return
    browser_id = msg["browser_id"]
    if any(
        e.options.get(CONF_BROWSER_ID) == browser_id and e is not entry
        for e in device_entries(hass)
    ):
        connection.send_error(msg["id"], "browser_in_use", "Browser is paired with another device")
        return
    current = entry.options.get(CONF_BROWSER_ID)
    if current and current != browser_id and not msg["force"]:
        connection.send_error(msg["id"], "device_taken", "Device is shown by another browser")
        return
    if current != browser_id:
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_BROWSER_ID: browser_id}
        )
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/geocode",
        vol.Required("browser_id"): BROWSER_ID,
        vol.Required("query"): vol.All(str, vol.Length(min=1, max=200)),
        vol.Optional("language"): vol.All(str, vol.Match(r"^[a-z]{2,3}(-[A-Za-z]{2})?$")),
    }
)
@websocket_api.async_response
async def ws_geocode(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Place of a name for the visual card: {lat, lon, bb} or None (unknown / geocoding off)."""
    if not _paired(hass, connection, msg):
        return
    if (geocoder := hass.data.get(GEOCODER)) is None:
        geocoder = hass.data[GEOCODER] = Geocoder(hass, hass.data[VERSION])
    language = msg.get("language") or hass.config.language
    try:
        place = await geocoder.lookup(msg["query"], language)
    except Busy:
        connection.send_error(msg["id"], "busy", "Too many lookups are waiting")
        return
    except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as err:
        # no error text and no traceback: they carry the request URL, i.e. the place searched for
        _LOGGER.warning(
            "Geocoding failed: %s (HTTP status %s)",
            type(err).__name__,
            getattr(err, "status", None),
        )
        connection.send_error(msg["id"], "geocode_failed", "Geocoding failed")
        return
    connection.send_result(msg["id"], place)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/short_titles",
        vol.Required("browser_id"): BROWSER_ID,
        vol.Required("titles"): vol.All(
            [vol.All(str, vol.Length(min=1, max=200))], vol.Length(min=1, max=8)
        ),
        vol.Optional("language"): vol.All(str, vol.Match(r"^[a-z]{2,3}(-[A-Za-z]{2})?$")),
    }
)
@websocket_api.async_response
async def ws_short_titles(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Short forms of chip titles that do not fit: {title: {title, side}} ({} when the setting is
    not "ai")."""
    if not _paired(hass, connection, msg):
        return
    if (short := hass.data.get(SHORT_TITLES)) is None:
        short = hass.data[SHORT_TITLES] = ShortTitles(hass)
    language = (msg.get("language") or hass.config.language).split("-")[0]
    try:
        result = await short.lookup(msg["titles"], language)
    except (HomeAssistantError, TimeoutError, ValueError, KeyError) as err:
        connection.send_error(msg["id"], "short_titles_failed", str(err) or type(err).__name__)
        return
    connection.send_result(msg["id"], result)
