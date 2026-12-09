"""The evaluation services exist always (registered in async_setup) and run only with the debug
option on; with it off they raise a translated error."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import DOMAIN

MODULES = {
    "memory": True,
    "music": True,
    "web_search": True,
    "calendar": True,
    "display_agent": True,
}
DEBUG_SERVICES = {
    "display_eval": {"catalog": "missing.json"},
    "memory_consolidate": {},
}


async def assistant(hass: HomeAssistant, options) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", version=2, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def call(hass: HomeAssistant, name: str) -> None:
    response = hass.services.supports_response(DOMAIN, name).value != "none"
    await hass.services.async_call(
        DOMAIN, name, DEBUG_SERVICES[name], blocking=True, return_response=response
    )


@pytest.mark.parametrize("name", DEBUG_SERVICES)
async def test_refused_with_debug_off(hass: HomeAssistant, name) -> None:
    await assistant(hass, MODULES)
    assert hass.services.has_service(DOMAIN, name)
    with pytest.raises(ServiceValidationError) as err:
        await call(hass, name)
    assert err.value.translation_key == "debug_off"
    assert err.value.translation_placeholders == {"service": name}


@pytest.mark.parametrize("name", DEBUG_SERVICES)
async def test_switching_debug_off_refuses_the_service(hass: HomeAssistant, name) -> None:
    entry = await assistant(hass, {**MODULES, "debug": True})
    try:  # runs (the made-up catalog may fail later, not on the switch)
        await call(hass, name)
    except Exception as err:
        assert getattr(err, "translation_key", None) != "debug_off"
    hass.config_entries.async_update_entry(entry, options=MODULES)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError) as err:
        await call(hass, name)
    assert err.value.translation_key == "debug_off"
