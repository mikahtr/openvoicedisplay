"""Embeddings of the memory (HA has no building block for them), through small adapters on the
clients of the AI integrations: OpenAI, Google Gemini or Ollama (automatic: the provider of the
memory's AI task), else local character trigrams (no
provider, no cost, no semantics: "music" does not find "rock", "tea" finds "green tea").

Similarities differ per source, so each source brings its thresholds. The memory stores the source
of its vectors and embeds every fact again when the source changes.

The thresholds of Gemini and Ollama are estimates (not measured like OpenAI's and the trigrams'):
their unrelated texts are closer to each other, so the bars for forgetting and offering are
higher."""

import asyncio
import logging
import math
import re
import zlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.core import HomeAssistant

from ...const import EVENT_USAGE

_LOGGER = logging.getLogger(__name__)

OPENAI_MODEL = "text-embedding-3-small"
OPENAI_DIM = 256
OPENAI_SOURCE = f"openai:{OPENAI_MODEL}:{OPENAI_DIM}"  # also: stores without a source
GEMINI_MODEL = "gemini-embedding-001"
GEMINI_DIM = 768
GEMINI_SOURCE = f"gemini:{GEMINI_MODEL}:{GEMINI_DIM}"
DEFAULT_OLLAMA_MODEL = "nomic-embed-text"
OLLAMA_EMBEDDING_MODELS = (  # known by name when the server reports no capabilities
    "nomic-embed-text",
    "mxbai-embed-large",
    "bge-m3",
    "embeddinggemma",
    "all-minilm",
)
TRIGRAM_DIM = 512
TRIGRAM_SOURCE = f"trigram:{TRIGRAM_DIM}"
AUTO_CHOICE = {  # integration of the memory's AI task -> embeddings of the same provider
    "openai_conversation": "openai",
    "google_generative_ai_conversation": "gemini",
    "ollama": "ollama",
}
EMBEDDING_CHOICES = ("auto", "openai", "gemini", "ollama", "words")


@dataclass(frozen=True)
class Embedder:
    source: str
    duplicate: float  # a new fact this close to a stored one is not stored again
    forget_min: float  # facts at least this close to the topic are forgotten
    suggest_min: float  # below forget_min: the closest facts at least this close are offered
    embed: Callable[[list[str]], Awaitable[list[list[float]]]]


def trigram_vector(text: str) -> list[float]:
    """Hashed counts of the character trigrams of every word (with its edges), unit length."""
    vector = [0.0] * TRIGRAM_DIM
    for word in re.sub(r"\W+", " ", text.lower()).split():
        word = f" {word} "
        for i in range(len(word) - 2):
            vector[zlib.crc32(word[i : i + 3].encode()) % TRIGRAM_DIM] += 1
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [round(x / norm, 5) for x in vector]


async def _trigrams(texts: list[str]) -> list[list[float]]:
    return [trigram_vector(t) for t in texts]


# measured on German sample facts: right fact 0.35-0.73, next best <= 0.17,
# paraphrases 0.77-0.94, unrelated facts of one person up to 0.52
TRIGRAMS = Embedder(TRIGRAM_SOURCE, 0.85, 0.30, 0.15, _trigrams)


def openai_embedder(hass: HomeAssistant, client: Any, timeout: float) -> Embedder:
    """client: the OpenAI integration's client (its key and HA's HTTP client)."""

    async def embed(texts: list[str]) -> list[list[float]]:
        r = await client.with_options(timeout=timeout, max_retries=1).embeddings.create(
            model=OPENAI_MODEL, input=texts, dimensions=OPENAI_DIM
        )
        hass.bus.async_fire(
            EVENT_USAGE,
            {
                "source": "memory",
                "model": OPENAI_MODEL,
                "input_tokens": getattr(r.usage, "prompt_tokens", 0) or 0,
                "output_tokens": 0,
                "cached_tokens": 0,
                "flex": False,
            },
        )
        return [[round(x, 5) for x in d.embedding] for d in r.data]

    return Embedder(OPENAI_SOURCE, 0.95, 0.50, 0.25, embed)


def _unit(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [round(x / norm, 5) for x in vector]


def gemini_embedder(client: Any, timeout: float) -> Embedder:
    """client: the Google Generative AI integration's `google.genai.Client`."""

    async def embed(texts: list[str]) -> list[list[float]]:
        r = await asyncio.wait_for(
            client.aio.models.embed_content(
                model=GEMINI_MODEL, contents=texts, config={"output_dimensionality": GEMINI_DIM}
            ),
            timeout,
        )
        return [_unit(list(e.values)) for e in r.embeddings]  # shortened vectors need unit length

    return Embedder(GEMINI_SOURCE, 0.96, 0.70, 0.55, embed)


def ollama_embedder(client: Any, model: str, timeout: float) -> Embedder:
    """client: the Ollama integration's `ollama.AsyncClient`."""

    async def embed(texts: list[str]) -> list[list[float]]:
        r = await asyncio.wait_for(client.embed(model=model, input=texts), timeout)
        return [_unit(list(v)) for v in r.embeddings]

    return Embedder(f"ollama:{model}", 0.95, 0.70, 0.55, embed)


def _base_name(model: str) -> str:
    return model.split(":")[0]


async def installed_ollama_model(client: Any, preferred: str, timeout: float) -> str | None:
    """An embedding model installed on the Ollama server (the preferred one first), None if there
    is none or the server does not answer. The server's capabilities say which models embed; known
    names count when it reports none."""

    async def embeds(model: str) -> bool:
        try:
            shown = await client.show(model)
        except Exception:
            _LOGGER.debug("Ollama show %s failed", model, exc_info=True)
            shown = None
        capabilities = getattr(shown, "capabilities", None)
        if capabilities:
            return "embedding" in capabilities
        return _base_name(model) in OLLAMA_EMBEDDING_MODELS

    try:
        listed = await asyncio.wait_for(client.list(), timeout)
        names = [m.model for m in listed.models]
        names.sort(key=lambda m: _base_name(m) != _base_name(preferred))  # stable: preferred first
        for name in names:
            if await asyncio.wait_for(embeds(name), timeout):
                return name
    except Exception:
        _LOGGER.debug("Ollama embedding model lookup failed", exc_info=True)
        return None
    return None


async def embedder(
    hass: HomeAssistant,
    timeout: float,
    choice: str = "auto",
    ollama_model: str = DEFAULT_OLLAMA_MODEL,
    task_domain: str | None = None,
) -> Embedder:
    """The adapter of the option "related memories"; a chosen one whose integration is not set up
    gives the trigram fallback. Automatic follows the integration of the memory's AI task
    (`task_domain`, see AUTO_CHOICE): the memory's text goes to no provider the user did not already
    choose for it. Automatic Ollama needs an embedding model installed on its server; Ollama chosen
    by hand uses the configured model as it is."""
    automatic = choice == "auto"
    if automatic:
        choice = AUTO_CHOICE.get(task_domain or "", "words")

    def client(domain: str) -> Any:
        return next(
            (e.runtime_data for e in hass.config_entries.async_loaded_entries(domain)), None
        )

    if choice == "openai" and (openai := client("openai_conversation")) is not None:
        return openai_embedder(hass, openai, timeout)
    if choice == "gemini" and (gemini := client("google_generative_ai_conversation")):
        return gemini_embedder(gemini, timeout)
    if choice == "ollama" and (ollama := client("ollama")) is not None:
        if not automatic:
            return ollama_embedder(ollama, ollama_model, timeout)
        if model := await installed_ollama_model(ollama, ollama_model, timeout):
            return ollama_embedder(ollama, model, timeout)
    return TRIGRAMS
