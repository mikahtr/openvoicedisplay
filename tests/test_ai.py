"""Provider layer: generate() against HA's real ai_task component with a fake provider entity."""

import probatio
import pytest
from homeassistant.components.ai_task.const import DATA_PREFERENCES
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.openvoicedisplay.ai.provider import generate, structure, trace_stats
from custom_components.openvoicedisplay.assistant.display_agent.logic import build
from custom_components.openvoicedisplay.assistant.memory.client import (
    consolidate_schema,
    extract_schema,
)
from custom_components.openvoicedisplay.const import EVENT_USAGE

from .fake_ai_task import FakeTask, add_fake_task


@pytest.fixture
async def fake(hass: HomeAssistant) -> FakeTask:
    return await add_fake_task(hass, {"ok": True}, [{"input_tokens": 100, "output_tokens": 10}])


@pytest.mark.parametrize(
    "schema",
    [
        extract_schema(lambda k: k),
        consolidate_schema(lambda k: k),
        {"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "boolean"}}},
        build(
            {
                "views": {"weather": "the weather"},
                "patterns": {
                    "trend": {
                        "when": "a series",
                        "fields": {"points": ("list:{x:text,y:number}", "the values")},
                    },
                    "figure": {"when": "one number", "fields": {"value": ("text", "the number")}},
                },
                "fields": {"photo": ("text", "a photo title")},
            }
        )[1],
    ],
)
def test_structure_round_trip(schema):
    """What the providers send (probatio → JSON schema) is our schema again."""
    out = probatio.to_openapi(structure(schema), openapi_version="3.1.0")

    def plain(s: dict) -> dict:
        s = {k: v for k, v in s.items() if k != "additionalProperties"}
        if "properties" in s:
            s["properties"] = {k: plain(v) for k, v in s["properties"].items()}
            s["required"] = sorted(s.get("required") or [])
        if "items" in s:
            s["items"] = plain(s["items"])
        if "anyOf" in s:
            s["anyOf"] = [plain(v) for v in s["anyOf"]]
        if "enum" in s:
            s.setdefault("type", "string")
        return s

    assert plain(out) == plain(schema)


async def test_generate_books_usage(hass: HomeAssistant, fake: FakeTask):
    fake.stats.append({"input_tokens": 50, "output_tokens": 5, "cached_input_tokens": 40})
    usage = async_capture_events(hass, EVENT_USAGE)
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}

    data = await generate(hass, "display", fake.entity_id, "Say ok", schema)

    assert data == {"ok": True}
    assert fake.tasks[0].instructions == "Say ok"
    assert fake.tasks[0].structure is not None
    await hass.async_block_till_done()
    (event,) = usage
    assert event.data["source"] == "display"
    assert event.data["input_tokens"] == 150
    assert event.data["output_tokens"] == 15
    assert event.data["cached_tokens"] == 40
    assert event.data["flex"] is False


async def test_generate_without_stats_books_nothing(hass: HomeAssistant, fake: FakeTask):
    fake.stats.clear()
    usage = async_capture_events(hass, EVENT_USAGE)
    await generate(hass, "memory", fake.entity_id, "x", {"type": "object", "properties": {}})
    await hass.async_block_till_done()
    assert usage == []


async def test_generate_uses_preferred_entity(hass: HomeAssistant, fake: FakeTask):
    with pytest.raises(HomeAssistantError):
        await generate(hass, "memory", None, "x", {"type": "object", "properties": {}})
    hass.data[DATA_PREFERENCES].gen_data_entity_id = fake.entity_id
    assert await generate(hass, "memory", None, "x", {"type": "object", "properties": {}}) == {
        "ok": True
    }


def test_trace_stats_none_without_stats():
    assert trace_stats(None) is None


def test_chosen_task_resolution_order(hass: HomeAssistant):
    from custom_components.openvoicedisplay.ai.provider import chosen_task, task_for

    both = {"memory_task": "ai_task.own", "default_task": "ai_task.default"}
    assert chosen_task(both, "memory_task") == "ai_task.own"
    assert chosen_task({"default_task": "ai_task.default"}, "memory_task") == "ai_task.default"
    assert chosen_task({}, "memory_task") is None
    assert task_for(hass, {}, "memory_task") is None
    assert task_for(hass, both, "memory_task") == "ai_task.own"


async def test_task_for_falls_back_to_the_preferred_entity(hass: HomeAssistant, fake: FakeTask):
    from custom_components.openvoicedisplay.ai.provider import task_for

    hass.data[DATA_PREFERENCES].gen_data_entity_id = fake.entity_id
    assert task_for(hass, {}, "memory_task") == fake.entity_id


def _agent(hass: HomeAssistant, data: dict | None, *, options: dict | None = None) -> str:
    """A conversation entity; `data` is the data of its subentry (None: no subentry)."""
    from homeassistant.config_entries import ConfigSubentry
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain="openai_conversation", options=options or {})
    entry.add_to_hass(hass)
    sub_id = None
    if data is not None:
        sub = ConfigSubentry(data=data, subentry_type="conversation", title="a", unique_id="a")
        hass.config_entries.async_add_subentry(entry, sub)
        sub_id = sub.subentry_id
    return (
        er.async_get(hass)
        .async_get_or_create(
            "conversation",
            "openai_conversation",
            f"u{len(hass.config_entries.async_entries())}",
            config_entry=entry,
            config_subentry_id=sub_id,
        )
        .entity_id
    )


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"llm_hass_api": ["assist", "openvoicedisplay"]}, True),
        ({"llm_hass_api": "openvoicedisplay"}, True),
        ({"llm_hass_api": ["assist"]}, False),
        ({}, False),
    ],
)
def test_llm_api_active_in_a_subentry(hass: HomeAssistant, data, expected):
    from custom_components.openvoicedisplay.ai.provider import llm_api_active

    assert llm_api_active(hass, _agent(hass, data)) is expected


def test_llm_api_active_unknown_storage(hass: HomeAssistant):
    from custom_components.openvoicedisplay.ai.provider import llm_api_active

    assert llm_api_active(hass, _agent(hass, None)) is None
    assert (
        llm_api_active(hass, _agent(hass, None, options={"llm_hass_api": ["openvoicedisplay"]}))
        is True
    )
    assert llm_api_active(hass, "conversation.gone") is None
