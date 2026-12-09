"""json_request: one structured call through the provider layer with a time limit; usage event
with the caller's source. Fake AI task entity, no network."""

import asyncio

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.openvoicedisplay.ai.json_request import json_request

from .fake_ai_task import add_fake_task

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text"],
    "properties": {"text": {"type": "string"}},
}


async def test_json_request_answer_and_usage(hass: HomeAssistant) -> None:
    fake = await add_fake_task(hass, {"text": "ok"}, [{"input_tokens": 100, "output_tokens": 10}])
    usage = async_capture_events(hass, "openvoicedisplay_usage")
    out = await json_request(hass, "assistant", fake.entity_id, "SYS", "USER", SCHEMA)
    await hass.async_block_till_done()
    assert out == {"text": "ok"}
    assert fake.tasks[0].instructions == "SYS\n\nUSER"
    (event,) = usage
    assert event.data["source"] == "assistant"
    assert (event.data["input_tokens"], event.data["output_tokens"]) == (100, 10)


async def test_json_request_timeout_and_errors(hass: HomeAssistant) -> None:
    fake = await add_fake_task(hass, {"text": "ok"})
    fake.delay = 1
    with pytest.raises(TimeoutError):
        await json_request(hass, "assistant", fake.entity_id, "s", "u", SCHEMA, timeout=0.05)
    fake.delay, fake.answer = 0, RuntimeError("provider down")
    with pytest.raises(RuntimeError):
        await json_request(hass, "assistant", fake.entity_id, "s", "u", SCHEMA)
    await asyncio.sleep(0)
