"""Provider layer: structured model calls through HA's `ai_task`, usage from the conversation trace.

Any provider with an AI task entity works (OpenAI, Gemini, Anthropic, Ollama, ...). Model, reasoning
effort and service tier are the provider's subentry options, not ours. Providers write their token
counts into the current conversation trace (`stats`); generate() runs the task inside its own trace,
reads them back and reports them as openvoicedisplay_usage. A provider that writes no stats books
nothing.
"""

from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.components import ai_task
from homeassistant.components.ai_task.const import DATA_PREFERENCES
from homeassistant.components.conversation.trace import (
    ConversationTraceEventType,
    async_conversation_trace,
    async_get_traces,
)
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_LLM_HASS_API
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from ..const import CONF_DEFAULT_TASK, DOMAIN, EVENT_USAGE

_TYPES: dict[str, Any] = {"string": str, "integer": int, "number": float, "boolean": bool}


def structure(schema: dict[str, Any]) -> Any:
    """Our JSON schemas (object, array, anyOf, enum, null, scalars) as the probatio schema
    ai_task expects."""
    if "anyOf" in schema:
        return probatio.Any(*(structure(s) for s in schema["anyOf"]))
    kind = schema.get("type")
    if kind == "null":
        return None
    if "enum" in schema:
        return probatio.In(list(schema["enum"]))
    if kind == "object":
        required = set(schema.get("required") or [])
        return probatio.Schema(
            {
                (probatio.Required if key in required else probatio.Optional)(
                    key, description=sub.get("description")
                ): structure(sub)
                for key, sub in (schema.get("properties") or {}).items()
            }
        )
    if kind == "array":
        return [structure(schema.get("items") or {"type": "string"})]
    return _TYPES.get(str(kind), str)


def entity_config(
    hass: HomeAssistant, entity_id: str
) -> tuple[ConfigEntry | None, ConfigSubentry | None]:
    """Config entry and subentry behind an LLM entity (conversation or ai_task)."""
    entity = er.async_get(hass).async_get(entity_id)
    if entity is None or entity.config_entry_id is None:
        return None, None
    entry = hass.config_entries.async_get_entry(entity.config_entry_id)
    if entry is None:
        return None, None
    return entry, entry.subentries.get(entity.config_subentry_id or "")


def entity_model(hass: HomeAssistant, entity_id: str) -> str | None:
    """Model of an LLM entity, read when needed (the user may change it any time)."""
    entry, subentry = entity_config(hass, entity_id)
    if entry is None:
        return None
    data = subentry.data if subentry else entry.options
    if model := data.get("chat_model") or data.get("model"):
        return str(model)
    if entry.domain == "openai_conversation":  # "recommended" settings store no model
        from homeassistant.components.openai_conversation.const import (
            RECOMMENDED_CHAT_MODEL,
        )

        return RECOMMENDED_CHAT_MODEL
    return None


def llm_api_active(hass: HomeAssistant, entity_id: str) -> bool | None:
    """Whether OpenVoiceDisplay's LLM API is ticked on a conversation entity; None if unknown.

    HA integrations keep the selected APIs (`llm_hass_api`, a str or a list) in the data of the
    agent's config subentry. A subentry without the key means "no API"; an entry without
    subentries that does not carry the key is of an unknown kind."""
    entry, subentry = entity_config(hass, entity_id)
    if entry is None:
        return None
    data = subentry.data if subentry else entry.options
    if CONF_LLM_HASS_API not in data:
        return False if subentry else None
    apis = data[CONF_LLM_HASS_API]
    return DOMAIN in ([apis] if isinstance(apis, str) else apis)


def trace_stats(trace: Any) -> dict[str, int] | None:
    """Summed token counts of a conversation trace (one entry per model round), None if none."""
    found = [
        e.data["stats"]
        for e in getattr(trace, "_events", [])
        if e.event_type == ConversationTraceEventType.AGENT_DETAIL and (e.data or {}).get("stats")
    ]
    if not found:
        return None
    return {
        key: sum(int(s.get(name) or 0) for s in found)
        for key, name in (
            ("input_tokens", "input_tokens"),
            ("output_tokens", "output_tokens"),
            ("cached_tokens", "cached_input_tokens"),
        )
    }


def find_trace(text: str, agent_id: str) -> Any:
    """The newest conversation trace of `agent_id` that processed `text` (async_converse writes
    one per call), None if there is none."""
    for trace in reversed(async_get_traces()):
        for event in getattr(trace, "_events", []):
            if event.event_type == ConversationTraceEventType.ASYNC_PROCESS:
                if (event.data or {}).get("text") == text and event.data.get(
                    "agent_id"
                ) == agent_id:
                    return trace
                break
    return None


def book_trace(hass: HomeAssistant, source: str, entity_id: str, trace: Any, **extra: Any) -> None:
    """Report the trace's usage as openvoicedisplay_usage (nothing if the provider wrote no
    stats)."""
    if (stats := trace_stats(trace)) is None:
        return
    _, subentry = entity_config(hass, entity_id)
    flex = bool(subentry and subentry.data.get("service_tier") == "flex")
    hass.bus.async_fire(
        EVENT_USAGE,
        {
            "source": source,
            "model": entity_model(hass, entity_id) or entity_id,
            "flex": flex,
            **stats,
            **extra,
        },
    )


def chosen_task(options: Mapping[str, Any], key: str) -> str | None:
    """AI task of a module: its own choice, else the default for extra tasks, else None (then
    generate() takes HA's preferred one)."""
    return options.get(key) or options.get(CONF_DEFAULT_TASK) or None


def task_for(hass: HomeAssistant, options: Mapping[str, Any], key: str) -> str | None:
    """The AI task entity a module will use (module key, default, HA's preferred), None if none."""
    try:
        return task_entity(hass, chosen_task(options, key))
    except HomeAssistantError:
        return None


def task_entity(hass: HomeAssistant, entity_id: str | None) -> str:
    """The chosen AI task entity, else HA's preferred one; error if there is none."""
    if entity_id:
        return entity_id
    prefs = hass.data.get(DATA_PREFERENCES)
    if prefs and (preferred := prefs.gen_data_entity_id):
        return str(preferred)
    raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_ai_task")


async def generate(
    hass: HomeAssistant,
    source: str,
    entity_id: str | None,
    instructions: str,
    schema: dict[str, Any],
) -> Any:
    """One structured answer as a dict (shaped by `schema`, a JSON schema)."""
    entity_id = task_entity(hass, entity_id)
    with async_conversation_trace() as trace:
        try:
            result = await ai_task.async_generate_data(
                hass,
                task_name=f"{DOMAIN} {source}",
                entity_id=entity_id,
                instructions=instructions,
                structure=structure(schema),
            )
        finally:
            book_trace(hass, source, entity_id, trace)
    return result.data
