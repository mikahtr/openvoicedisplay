"""Night mode dims the screen and restores the previous brightness afterwards."""

import logging
from collections.abc import Callable

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from ..const import DOMAIN
from ..data import DeviceSettings
from ..device_links import DeviceLinks
from ..listeners import Listeners
from ..store import VersionedStore

_LOGGER = logging.getLogger(__name__)


class NightBrightness:
    """Brightness before night is persisted, so a restart in night mode can restore it."""

    def __init__(
        self, hass: HomeAssistant, entry_id: str, links: DeviceLinks, settings: DeviceSettings
    ) -> None:
        self.hass = hass
        self._entity = links.brightness
        self._settings = settings
        self._store = VersionedStore(hass, 1, f"{DOMAIN}.night.{entry_id}")
        self._before: float | None = None
        self._left_listeners: Listeners[[]] = Listeners()

    def add_left_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Called after leaving night, once the brightness is restored (auto brightness)."""
        return self._left_listeners.add(listener)

    async def async_load(self) -> None:
        self._before = (await self._store.async_load() or {}).get("before")

    async def entered(self) -> None:
        current = self._current()
        if current is None:
            return
        if self._before is None:
            self._before = current
            await self._store.async_save({"before": current})
        await self._set(self._settings.night_brightness)

    async def left(self) -> None:
        await self._restore()
        self._left_listeners.notify()

    async def _restore(self) -> None:
        if self._before is None or self._current() is None:
            return
        value, self._before = self._before, None
        await self._store.async_save({"before": None})
        await self._set(value)

    def _current(self) -> float | None:
        state = self.hass.states.get(self._entity) if self._entity else None
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        try:
            return float(state.state)
        except ValueError:
            return None

    async def _set(self, value: float) -> None:
        try:
            await self.hass.services.async_call(
                "number", "set_value", {"entity_id": self._entity, "value": value}, blocking=True
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Setting %s failed: %s", self._entity, err)
