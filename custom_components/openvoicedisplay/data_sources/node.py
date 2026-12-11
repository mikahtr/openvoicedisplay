"""Shared scheduling for the data nodes: refresh after HA has started (sources loaded) and on
the clock (every N minutes from :00), one refresh at a time,
never losing the entity on unexpected errors."""

import asyncio
import logging
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.start import async_at_start

from ..entity import MAIN_DEVICE

_LOGGER = logging.getLogger(__name__)


class DataNode(RestoreEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_device_info = MAIN_DEVICE
    _attr_has_entity_name = True
    _attr_entity_registry_visible_default = False  # data for cards and templates
    # several KB every few minutes: keep them out of the recorder (restore state is separate)
    _unrecorded_attributes = frozenset({MATCH_ALL})
    every_minutes = 5

    def __init__(self) -> None:
        self._lock = asyncio.Lock()

    async def async_restore(self, last: Any) -> None:
        """Take over attributes from the last state (subclasses)."""

    async def async_update_data(self) -> None:
        """Fetch and build the attributes (subclasses); keep old values on failure."""

    async def async_added_to_hass(self) -> None:
        if (last := await self.async_get_last_state()) is not None:
            await self.async_restore(last)
        self.async_on_remove(
            async_track_time_change(
                self.hass, self._scheduled, minute=list(range(0, 60, self.every_minutes)), second=0
            )
        )
        self.async_on_remove(async_at_start(self.hass, self._started))

    @callback
    def _started(self, _hass: HomeAssistant) -> None:
        self.hass.async_create_task(self.async_refresh())

    @callback
    def _scheduled(self, _now: Any) -> None:
        self.hass.async_create_task(self.async_refresh())

    async def async_refresh(self) -> None:
        async with self._lock:
            try:
                await self.async_update_data()
            except Exception:
                _LOGGER.exception("%s: refresh failed, keeping the last values", self.entity_id)
