"""Assistant brake: point the assist pipeline to a fallback agent (e.g. at cost level stop).

The original agent is stored, so deactivating restores it even after a restart.
"""

import logging
from collections.abc import Callable

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from ..const import DOMAIN
from ..data import assistant_data
from ..listeners import Listeners
from ..pipelines import async_get_pipeline, async_update_pipeline
from ..store import VersionedStore

_LOGGER = logging.getLogger(__name__)


class Brake:
    def __init__(self, hass: HomeAssistant, pipeline_id: str, fallback_agent: str) -> None:
        self.hass = hass
        self._pipeline_id = pipeline_id
        self._fallback = fallback_agent
        self._store = VersionedStore(hass, 1, f"{DOMAIN}.brake")
        # the engine the brake replaced and the pipeline it was taken from (that one gets it back,
        # whatever the options say now)
        self._original: str | None = None
        self._taken_from = ""
        self._listeners: Listeners[[]] = Listeners()
        # set by the costs module: True while optional AI calls pause (assistant/util.paused)
        self.saving: Callable[[], bool] = lambda: False

    @property
    def active(self) -> bool:
        return self._original is not None

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self._original = data.get("original")
        # older files did not name the pipeline: it was the configured one
        self._taken_from = data.get("pipeline_id") or self._pipeline_id

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        return self._listeners.add(listener)

    async def async_set(self, active: bool) -> None:
        if active and self._original is None:
            if not self._pipeline_id:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="no_pipeline"
                )
            pipeline = async_get_pipeline(self.hass, pipeline_id=self._pipeline_id)
            original = pipeline.conversation_engine
            await async_update_pipeline(self.hass, pipeline, conversation_engine=self._fallback)
            self._original = original  # only after the pipeline really changed
            self._taken_from = self._pipeline_id
            await self._store.async_save({"pipeline_id": self._taken_from, "original": original})
            self._listeners.notify()
        elif not active:
            await self.async_release()

    async def async_release(self) -> None:
        """Give the pipeline it was taken from its engine back; a vanished pipeline is skipped."""
        if self._original is None:
            return
        original, self._original = self._original, None
        try:
            pipeline = async_get_pipeline(self.hass, pipeline_id=self._taken_from)
        except Exception:
            _LOGGER.warning("Pipeline %s is gone, nothing to restore", self._taken_from)
        else:
            await async_update_pipeline(self.hass, pipeline, conversation_engine=original)
        await self._store.async_save({"pipeline_id": "", "original": None})
        self._listeners.notify()


async def async_restore(hass: HomeAssistant) -> None:
    """Release a brake that is still on: through the running assistant, else from the store (the
    entry is removed). Call it before the stores are deleted."""
    if data := assistant_data(hass):
        brake = data.brake
    else:
        brake = Brake(hass, "", "")
        await brake.async_load()
    await brake.async_release()
