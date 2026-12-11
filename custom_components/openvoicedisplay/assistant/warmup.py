"""Warm up the main agent's provider when a satellite starts listening.

After a pause the first request meets a cold path at the provider (1.4-2.6 s to the first token
instead of ~0.8 s). One tiny request while the user is still speaking removes that. Only the
OpenAI conversation integration is handled: its config entry holds the client.
"""

import importlib
import logging
import time

from homeassistant.core import Event, HomeAssistant, callback

from ..ai.provider import entity_config, entity_model
from ..const import DOMAIN
from ..data import assistant_data

_LOGGER = logging.getLogger(__name__)

IDLE_SECONDS = 120
TIMEOUT_SECONDS = 10
# the client imports this on first use of `client.responses`; on the event loop that import
# blocked the moment the satellite started listening (seen in the HA log)
LAZY_MODULE = "openai.resources.responses"


async def async_preload(hass: HomeAssistant) -> None:
    """Import what the first warm-up needs, off the event loop."""
    try:
        await hass.async_add_executor_job(importlib.import_module, LAZY_MODULE)
    except ImportError:
        _LOGGER.debug("%s not available, warm-up imports it on first use", LAZY_MODULE)


class Warmup:
    def __init__(self, hass: HomeAssistant, agent_id: str) -> None:
        self.hass = hass
        self._agent_id = agent_id
        self._last = 0.0  # monotonic time of the last request to the agent (or warm-up)

    @callback
    def on_usage(self, event: Event) -> None:
        if event.data.get("agent_id") == self._agent_id:
            self._last = time.monotonic()

    @callback
    def on_satellite(self, event: Event) -> None:
        if event.data["kind"] != "listening" or time.monotonic() - self._last < IDLE_SECONDS:
            return
        if (data := assistant_data(self.hass)) and data.brake.active:
            return
        entry, _ = entity_config(self.hass, self._agent_id)
        model = entity_model(self.hass, self._agent_id)
        if entry is None or entry.domain != "openai_conversation" or not model:
            return
        self._last = time.monotonic()
        self.hass.async_create_background_task(
            self._ping(entry.runtime_data, model), f"{DOMAIN} llm warmup"
        )

    async def _ping(self, client: object, model: str) -> None:
        try:
            await client.responses.create(  # type: ignore[attr-defined]
                model=model, input="Hi", max_output_tokens=16, store=False, timeout=TIMEOUT_SECONDS
            )
        except Exception:
            _LOGGER.debug("%s LLM warm-up failed", DOMAIN, exc_info=True)
