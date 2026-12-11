"""One structured model call with a time limit (former shared helper), through the provider layer:
the AI task entity's provider, model and tier; usage reported by ai.generate."""

import asyncio
from typing import Any

from homeassistant.core import HomeAssistant

from .provider import generate


async def json_request(
    hass: HomeAssistant,
    source: str,
    entity_id: str | None,
    system: str,
    user: str,
    schema: dict[str, Any],
    timeout: float = 15,
) -> dict[str, Any]:
    """entity_id: the AI task entity, None = HA's preferred one."""
    async with asyncio.timeout(timeout):
        result: dict[str, Any] = await generate(
            hass, source, entity_id, f"{system}\n\n{user}", schema
        )
    return result
