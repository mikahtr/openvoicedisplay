import pytest
import voluptuous as vol
from homeassistant.core import ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import intent
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import DOMAIN
from custom_components.openvoicedisplay.services_helpers import (
    not_available,
    register_intent,
    register_service,
)


class _Handler(intent.IntentHandler):
    intent_type = "OpenVoiceDisplayTestIntent"

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        return intent_obj.create_response()


async def test_service_is_registered_with_its_schema(hass) -> None:
    calls: list[ServiceCall] = []

    async def handler(call: ServiceCall) -> None:
        calls.append(call)

    register_service(hass, "helper_test", handler, vol.Schema({vol.Required("a"): int}))
    await hass.services.async_call(DOMAIN, "helper_test", {"a": 1}, blocking=True)
    assert calls[0].data == {"a": 1}
    assert hass.services.supports_response(DOMAIN, "helper_test") is SupportsResponse.NONE
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "helper_test", {}, blocking=True)


async def test_response_and_admin_services(hass) -> None:
    async def handler(call: ServiceCall) -> dict[str, int]:
        return {"n": 1}

    register_service(hass, "helper_resp", handler, response=SupportsResponse.ONLY)
    register_service(hass, "helper_admin", handler, response=SupportsResponse.ONLY, admin=True)
    for name in ("helper_resp", "helper_admin"):
        assert hass.services.supports_response(DOMAIN, name) is SupportsResponse.ONLY
    result = await hass.services.async_call(
        DOMAIN, "helper_resp", {}, blocking=True, return_response=True
    )
    assert result == {"n": 1}


async def test_intent_is_registered_and_removed_with_the_entry(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    register_intent(hass, entry, _Handler())
    assert _Handler.intent_type in hass.data[intent.DATA_KEY]
    await entry._async_process_on_unload(hass)
    assert _Handler.intent_type not in hass.data[intent.DATA_KEY]


def test_not_available_is_translated() -> None:
    err = not_available("module_not_running", module="calendar")
    assert isinstance(err, ServiceValidationError)
    assert (err.translation_domain, err.translation_key) == (DOMAIN, "module_not_running")
    assert err.translation_placeholders == {"module": "calendar"}
