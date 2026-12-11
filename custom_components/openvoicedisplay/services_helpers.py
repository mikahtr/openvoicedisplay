"""Services of the integration (registered once in async_setup, they stay while entries come and
go) and intents (registered with the entry that serves them)."""

import inspect
from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import intent
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN


def register_service(
    hass: HomeAssistant,
    name: str,
    handler: Callable[[ServiceCall], Any],
    schema: Any = None,
    response: SupportsResponse = SupportsResponse.NONE,
    admin: bool = False,
    needs_entry: bool = False,
) -> None:
    """Register `openvoicedisplay.<name>`; the handler checks that what it needs is running.
    `needs_entry`: for a service that does not check by itself, a call without a loaded entry
    (the services outlive the last one) is refused with a message."""

    async def guarded(call: ServiceCall) -> Any:
        if not hass.config_entries.async_loaded_entries(DOMAIN):
            raise not_available("no_entry")
        result = handler(call)
        return await result if inspect.isawaitable(result) else result

    if not needs_entry:
        guarded = handler  # type: ignore[assignment]

    if not admin:
        hass.services.async_register(DOMAIN, name, guarded, schema, response)
    elif schema is None:
        async_register_admin_service(hass, DOMAIN, name, guarded, supports_response=response)
    else:
        async_register_admin_service(hass, DOMAIN, name, guarded, schema, response)


def not_available(key: str, **placeholders: str) -> ServiceValidationError:
    """The translated error of a service whose entry, module or option is not on."""
    return ServiceValidationError(
        translation_domain=DOMAIN, translation_key=key, translation_placeholders=placeholders
    )


def register_intent(hass: HomeAssistant, entry: ConfigEntry, handler: intent.IntentHandler) -> None:
    """Register an intent handler; it is removed when the entry unloads."""
    intent.async_register(hass, handler)
    entry.async_on_unload(lambda: intent.async_remove(hass, handler.intent_type or ""))
