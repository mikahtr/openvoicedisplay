"""Websocket API of the panel's settings: which config entries have settings to show. The settings
themselves are Home Assistant's options flows, which the panel drives through HA's flow API."""

from typing import Any

import probatio as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .. import settings
from ..const import DOMAIN
from ..data import device_entries, device_name


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_settings_entries)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/settings/entries"})
@websocket_api.require_admin
@callback
def ws_settings_entries(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The household entry (None before it is set up) and the device entries, each with the id
    of its options flow."""
    main = settings.main_entry(hass)
    connection.send_result(
        msg["id"],
        {
            "domain": DOMAIN,
            "main": {"entry_id": main.entry_id, "title": main.title} if main else None,
            "devices": [
                {"entry_id": e.entry_id, "title": device_name(hass, e)}
                for e in device_entries(hass)
            ],
        },
    )
