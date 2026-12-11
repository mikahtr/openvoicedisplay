"""Pending reminders in the assistant: mentioned once in the prompt, confirmed by a tool."""

from datetime import UTC, datetime, timedelta

import pytest
from homeassistant.core import ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from probatio import to_openapi as convert
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.openvoicedisplay.assistant.llm_api import (
    OpenVoiceDisplayAPI,
    raw_schema_serializer,
)
from custom_components.openvoicedisplay.const import CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.texts import text
from custom_components.openvoicedisplay.timers.engine import ENGINE
from custom_components.openvoicedisplay.timers.models import Kind

T0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)  # 22:00 local time (US/Pacific)


@pytest.fixture
async def device(hass, freezer, satellite) -> str:
    freezer.move_to(T0)
    assert await async_setup_component(hass, "homeassistant", {})  # the prompt tail needs it

    async def not_heard(call: ServiceCall) -> None:  # announced reminders are not repeated
        raise HomeAssistantError("busy")

    hass.services.async_register("assist_satellite", "announce", not_heard)
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return satellite.device_id


async def fire(hass, freezer, device: str, name: str) -> None:
    hass.data[ENGINE].start(device, Kind.REMINDER, seconds=60, name=name)
    freezer.tick(timedelta(seconds=60))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def own(tools: list) -> list:
    """Tools without the always-offered alarm and reminder tools."""
    return [t for t in tools if t.name not in ("alarm", "reminder")]


def context(device_id: str | None, language: str = "de") -> llm.LLMContext:
    return llm.LLMContext(
        platform="test",
        context=None,
        language=language,
        assistant="conversation",
        device_id=device_id,
    )


async def instance(hass, device_id: str | None, tail: str = "", language: str = "en"):
    return await OpenVoiceDisplayAPI(hass, [], tail).async_get_api_instance(
        context(device_id, language)
    )


async def test_nothing_pending_or_no_device(hass, freezer, device) -> None:
    plain = await instance(hass, device, "# Tail")
    assert plain.api_prompt == "# Tail" and not own(plain.tools)
    await fire(hass, freezer, device, "Milk")
    other = await instance(hass, None, "# Tail")  # typed, no device: nothing about reminders
    assert other.api_prompt == "# Tail" and not own(other.tools)


async def test_mentioned_once_then_only_known(hass, freezer, device) -> None:
    await fire(hass, freezer, device, "Milk")
    await fire(hass, freezer, device, "")
    first = await instance(hass, device, "# Tail")
    assert first.api_prompt == (
        "# Tail\n"
        "Pending reminders, mention them briefly once in your answer: "
        "Milk (22:01), Reminder without text (22:02). "
        "If the user confirms one as done, call reminder_done."
    )
    assert [t.name for t in own(first.tools)] == ["reminder_done"]
    assert all(t.mentioned for t in hass.data[ENGINE].pending(device))
    second = await instance(hass, device)
    assert second.api_prompt == (
        "Pending reminders, already mentioned, do not repeat: "
        "Milk (22:01), Reminder without text (22:02). "
        "If the user confirms one as done, call reminder_done."
    )
    await fire(hass, freezer, device, "Bread")  # a new one is mentioned, the known ones not again
    third = await instance(hass, device)
    assert third.api_prompt == (
        "Pending reminders, mention them briefly once in your answer: Bread (22:03). "
        "Pending reminders, already mentioned, do not repeat: "
        "Milk (22:01), Reminder without text (22:02). "
        "If the user confirms one as done, call reminder_done."
    )


async def test_prompt_follows_the_conversation_language(hass, freezer, device) -> None:
    await fire(hass, freezer, device, "")
    german = await instance(hass, device, language="de")
    assert german.api_prompt == " ".join(
        [
            text("de", "reminders.prompt_new", items=f"{text('de', 'reminders.unnamed')} (22:01)"),
            text("de", "reminders.prompt_tool", tool="reminder_done"),
        ]
    )


async def test_tool_confirms_by_name_or_all(hass, freezer, device) -> None:
    await fire(hass, freezer, device, "Milk")
    await fire(hass, freezer, device, "Get bread")
    api = await instance(hass, device)
    tool = own(api.tools)[0]
    schema = convert(tool.parameters, custom_serializer=raw_schema_serializer)
    assert schema["properties"] == {"name": {"type": "string"}} and not schema.get("required")

    async def call(**args) -> dict:
        return (
            await tool.async_call(
                hass, llm.ToolInput(tool_name="reminder_done", tool_args=args), context(device)
            )
        ).data

    assert await call(name="BREAD") == {"confirmed": ["Get bread"]}
    assert [t.name for t in hass.data[ENGINE].pending(device)] == ["Milk"]
    assert await call(name="cheese") == {"confirmed": []}
    assert await call() == {"confirmed": ["Milk"]}
    assert hass.data[ENGINE].pending(device) == []


async def test_older_reminders_show_the_date(hass, freezer, device) -> None:
    await fire(hass, freezer, device, "Milk")
    freezer.tick(timedelta(days=1))
    out = await instance(hass, device)
    assert "Milk (2026-10-14 22:01)" in out.api_prompt


async def test_own_timer_tools_can_be_switched_off(hass, device) -> None:
    from types import SimpleNamespace
    from unittest.mock import patch

    assert {"alarm", "reminder"} <= {t.name for t in (await instance(hass, device)).tools}
    off = SimpleNamespace(options={"own_timer_tools": False})
    with patch(
        "custom_components.openvoicedisplay.assistant.llm_api.settings.main_entry", lambda _h: off
    ):
        assert not {"alarm", "reminder"} & {t.name for t in (await instance(hass, device)).tools}
