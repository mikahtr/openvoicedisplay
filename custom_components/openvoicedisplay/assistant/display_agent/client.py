"""Model call of the display agent: one structured answer through the provider layer (the AI task
entity's model and settings; for OpenAI best without reasoning). Usage reported by ai.generate
(source "display")."""

from typing import Any

from homeassistant.core import HomeAssistant

from ...ai.json_request import json_request

TIMEOUT = 12  # seconds, no retry (an answer that comes later is no use)


class DisplayClient:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def choose(
        self, system: str, schema: dict[str, Any], user: str, entity_id: str | None
    ) -> dict[str, Any]:
        return await json_request(self.hass, "display", entity_id, system, user, schema, TIMEOUT)
