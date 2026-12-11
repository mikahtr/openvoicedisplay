"""An assistant module built by hand in a test, served by its services as if it were running."""

from typing import Any

from homeassistant.core import HomeAssistant

from custom_components.openvoicedisplay.assistant.modules import Started, _registry, modules


def run_module(hass: HomeAssistant, name: str, instance: Any) -> None:
    """Register the services of module `name`; they reach `instance` as the running one."""
    module = next(m for m in modules(hass) if m.name == name)
    assert module.services is not None
    module.services(hass)
    _registry(hass).started[name] = Started(instance)
