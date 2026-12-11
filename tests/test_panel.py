"""Panel and static files are registered."""

import pytest
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import DOMAIN, NAME, PROJECT_URL, source_url


async def load_entry(hass) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", version=2)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_panel_registered(hass, hass_client) -> None:
    await load_entry(hass)
    panel = hass.data[DATA_PANELS][DOMAIN]
    assert panel.sidebar_title == NAME == "OpenVoiceDisplay"
    url = panel.config["_panel_custom"]["module_url"]
    # the panel JS derives the domain from this path and defines this element
    assert panel.config["_panel_custom"]["name"] == f"{DOMAIN}-panel"
    version = hass.data[f"{DOMAIN}_version"]
    assert url == f"/{DOMAIN}_static/{version}/{DOMAIN}-panel.js"
    # the panel's source line (AGPL-3.0 section 13) links to the tag of the running version
    assert panel.config["version"] == version
    assert panel.config["source_url"] == source_url(version) == f"{PROJECT_URL}/tree/v{version}"
    client = await hass_client()
    response = await client.get(url)
    assert response.status == 200
    assert "customElements.define(`${DOMAIN}-panel`" in await response.text()
    lib = await client.get(url.replace(f"{DOMAIN}-panel.js", "lib.js"))
    assert lib.status == 200
    for language in ("de", "en"):
        texts = await client.get(url.replace(f"{DOMAIN}-panel.js", f"texts/{language}.json"))
        assert texts.status == 200
        assert "panel.listening" in await texts.json()


async def test_panel_goes_with_the_last_entry_and_services_refuse(hass) -> None:
    entry = await load_entry(hass)
    assert DOMAIN in hass.data[DATA_PANELS]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert DOMAIN not in hass.data[DATA_PANELS]
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "timer_list", {"device_id": "x"}, blocking=True, return_response=True
        )
    assert err.value.translation_key == "no_entry"
    assert await hass.config_entries.async_setup(entry.entry_id)  # back: the panel returns
    assert DOMAIN in hass.data[DATA_PANELS]
