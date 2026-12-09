"""Model calls of the memory: structured answers through the provider layer (ai.generate) (the
embeddings come from embeddings.py). Usage reported as openvoicedisplay_usage (source "memory")."""

from collections.abc import Callable
from typing import Any

from homeassistant.core import HomeAssistant

from ...ai.json_request import json_request
from ...prompts import keys, prompt
from .embeddings import Embedder
from .prompts import Prompts

REASONS = (
    "keep",
    "moment_state",
    "device",
    "appointment",
    "past",
    "no_fixed_date",
    "assumption",
    "sensitive",
    "duplicate",
)


def extract_schema(w: Callable[[str], str]) -> dict[str, Any]:
    """Answer schema of the extraction; ``w`` gives the language's wire name of a key."""
    return {
        "type": "object",
        "properties": {
            w("facts"): {"type": "array", "items": {"type": "string"}},
            w("sensitive"): {"type": "boolean"},
        },
        "required": [w("facts"), w("sensitive")],
        "additionalProperties": False,
    }


def consolidate_schema(w: Callable[[str], str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            w(
                "check"
            ): {  # forces a per-fact check before the list is written (otherwise it varied)
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        w("number"): {"type": "integer"},
                        w("reason"): {"type": "string", "enum": [w(r) for r in REASONS]},
                    },
                    "required": [w("number"), w("reason")],
                    "additionalProperties": False,
                },
            },
            w("facts"): {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}, w("date"): {"type": "string"}},
                    "required": ["text", w("date")],
                    "additionalProperties": False,
                },
            },
        },
        "required": [w("check"), w("facts")],
        "additionalProperties": False,
    }


class MemoryClient:
    def __init__(
        self,
        hass: HomeAssistant,
        embedder: Embedder,
        prompts: Prompts,
        timeout: float,
        entity_id: str | None = None,
        language: str | None = None,
    ) -> None:
        self.hass = hass
        self.embedder = embedder
        self._language = language
        wire = keys(language, "memory")
        self._w: Callable[[str], str] = lambda name: wire.get(name, name)
        self._entity_id = entity_id
        self._timeout = timeout
        self._prompts = prompts

    async def _json(self, system: str, user: str, schema: dict[str, Any]) -> Any:
        return await json_request(
            self.hass, "memory", self._entity_id, system, user, schema, self._timeout
        )

    async def extract(self, question: str, answer: str, today: str) -> dict[str, Any]:
        w = self._w
        raw = await self._json(
            self._prompts.extract.format(today=today),
            prompt(self._language, "memory_extract_user").format(question=question, answer=answer),
            extract_schema(w),
        )
        return {"facts": raw[w("facts")], "sensitive": raw[w("sensitive")]}

    async def consolidate(self, facts: list[dict[str, str]], today: str) -> dict[str, Any]:
        w = self._w
        user = "\n".join(f"{i}. {f['date']}: {f['text']}" for i, f in enumerate(facts, 1))
        raw = await self._json(
            self._prompts.consolidate.format(today=today),
            user,
            consolidate_schema(w),
        )
        return {"facts": [{"text": f["text"], "date": f[w("date")]} for f in raw[w("facts")]]}
