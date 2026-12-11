"""Settings entries websocket API: the household entry and the devices, admin only."""

import pytest
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import ASSISTANT_ID, CONF_SATELLITE, DOMAIN


async def entries(client):
    await client.send_json_auto_id({"type": "openvoicedisplay/settings/entries"})
    return await client.receive_json()


@pytest.fixture
async def setup(hass):
    main = MockConfigEntry(domain=DOMAIN, unique_id="assistant", title="OpenVoiceDisplay")
    device = MockConfigEntry(
        domain=DOMAIN, title="Kitchen", data={CONF_SATELLITE: "assist_satellite.k"}
    )
    for entry in (main, device):
        entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(main.entry_id)
    await hass.async_block_till_done()
    return main, device


async def test_lists_the_household_entry_and_the_devices(hass, hass_ws_client, setup) -> None:
    main, device = setup
    msg = await entries(await hass_ws_client(hass))
    assert msg["success"], msg
    assert msg["result"] == {
        "domain": DOMAIN,
        "main": {"entry_id": main.entry_id, "title": "OpenVoiceDisplay"},
        "devices": [{"entry_id": device.entry_id, "title": "Kitchen"}],
    }


async def test_needs_an_admin(hass, hass_ws_client, hass_admin_user, setup) -> None:
    hass_admin_user.groups = []
    msg = await entries(await hass_ws_client(hass))
    assert msg["error"]["code"] == "unauthorized"


async def test_devices_link_to_their_settings_in_the_panel(hass, satellite, setup) -> None:
    """Every OpenVoiceDisplay device opens its own settings from HA's device page
    (`homeassistant://` is
    opened inside HA's frontend as the path after the scheme)."""
    main, _ = setup
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    devices = dr.async_get(hass)
    household = devices.async_get_device_by_identifier((DOMAIN, ASSISTANT_ID), main.entry_id)
    assert household and household.configuration_url == "homeassistant://openvoicedisplay#settings"
    own = devices.async_get_device_by_identifier((DOMAIN, satellite.device_id), entry.entry_id)
    assert (
        own
        and own.configuration_url == f"homeassistant://openvoicedisplay#settings/{entry.entry_id}"
    )
