"""Memory embeddings: trigram fallback without a provider, re-embedding when the source changes."""

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.openvoicedisplay.assistant.memory.embeddings import (
    DEFAULT_OLLAMA_MODEL,
    GEMINI_DIM,
    GEMINI_SOURCE,
    OPENAI_SOURCE,
    TRIGRAM_SOURCE,
    TRIGRAMS,
    embedder,
    trigram_vector,
)
from custom_components.openvoicedisplay.assistant.memory.logic import Memory, cos
from custom_components.openvoicedisplay.const import EVENT_USAGE

TODAY = "2026-11-02"
FACTS = [
    "Alex trinkt gern grünen Tee",  # german-ok
    "Alex hat einen Hund namens Bello",  # german-ok
    "Alex mag keine Pilze",  # german-ok
    "Alex fährt mittwochs zum Training",  # german-ok
]


class Client:
    def __init__(self, facts, embedder=TRIGRAMS):
        self.facts, self.embedder, self.embedded = facts, embedder, []

    async def extract(self, question, answer, today):
        return {"facts": self.facts, "sensitive": False}

    async def consolidate(self, facts, today):
        return {"facts": facts}


async def test_without_openai_the_fallback(hass: HomeAssistant) -> None:
    assert await embedder(hass, 10) is TRIGRAMS


def test_trigram_vectors() -> None:
    tea = trigram_vector("grüner Tee")  # german-ok
    assert round(sum(x * x for x in tea), 3) == 1.0
    assert cos(tea, trigram_vector(FACTS[0])) > TRIGRAMS.forget_min
    assert cos(tea, trigram_vector(FACTS[1])) < TRIGRAMS.suggest_min
    assert trigram_vector("") == [0.0] * len(tea)


async def test_fallback_remembers_and_forgets(hass: HomeAssistant) -> None:
    memory = Memory(hass, "tri")
    await memory.async_load()
    assert await memory.remember(Client(FACTS), "q", "a", TODAY) == 4
    paraphrase = ["Alex trinkt gerne grünen Tee"]  # german-ok
    assert await memory.remember(Client(paraphrase), "q", "a", TODAY) == 0  # duplicate
    assert memory.embeddings == TRIGRAM_SOURCE
    reply = await memory.forget(Client([]), "Pilze", TODAY, "de")  # german-ok
    assert "Pilze" in reply and len(memory.facts) == 3  # german-ok


async def test_source_change_embeds_every_fact_again(hass: HomeAssistant, hass_storage) -> None:
    memory = Memory(hass, "switch")
    await memory.async_load()
    assert memory.embeddings == OPENAI_SOURCE  # stores from before the field: OpenAI's vectors
    calls: list[list[str]] = []

    async def fake_openai(texts):
        calls.append(list(texts))
        return [[1.0, 0.0] for _ in texts]

    openai = replace(TRIGRAMS, source=OPENAI_SOURCE, embed=fake_openai, duplicate=1.1)
    await memory.remember(Client(FACTS[:2], openai), "q", "a", TODAY)
    assert calls == [FACTS[:2]]
    await memory.remember(Client(FACTS[2:3]), "q", "a", TODAY)  # now without OpenAI
    assert memory.embeddings == TRIGRAM_SOURCE
    assert all(len(f["emb"]) == len(trigram_vector("x")) for f in memory.facts)
    assert hass_storage["openvoicedisplay.memory.switch"]["data"]["embeddings"] == TRIGRAM_SOURCE


# ---------- adapters (package 3) ----------


class FakeGemini:
    """The google.genai client: aio.models.embed_content."""

    def __init__(self):
        self.calls = []
        self.aio = self
        self.models = self

    async def embed_content(self, *, model, contents, config):
        self.calls.append((model, list(contents), config))
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[3.0, 4.0]) for _ in contents])


class FakeOllama:
    """models: name -> capabilities (None: the server does not report any)."""

    def __init__(self, models: dict[str, list[str] | None] | None = None, down: bool = False):
        self.calls = []
        self.models = models or {}
        self.down = down

    async def list(self):
        if self.down:
            raise ConnectionError("server is down")
        return SimpleNamespace(models=[SimpleNamespace(model=m) for m in self.models])

    async def show(self, model):
        return SimpleNamespace(capabilities=self.models[model])

    async def embed(self, *, model, input):
        self.calls.append((model, list(input)))
        return SimpleNamespace(embeddings=[[0.0, 2.0] for _ in input])


@pytest.fixture
def load(hass: HomeAssistant, monkeypatch):
    """load(domain, client): the integration counts as set up, `client` is its runtime data."""
    clients: dict[str, Any] = {}

    def loaded(domain: str) -> list[SimpleNamespace]:
        return [SimpleNamespace(runtime_data=clients[domain])] if domain in clients else []

    monkeypatch.setattr(hass.config_entries, "async_loaded_entries", loaded)
    return clients.__setitem__


async def test_gemini_adapter_embeds_with_the_integrations_client(
    hass: HomeAssistant, load
) -> None:
    client = FakeGemini()
    load("google_generative_ai_conversation", client)
    e = await embedder(hass, 10, "gemini")
    assert e.source == GEMINI_SOURCE
    assert await e.embed(["a", "b"]) == [[0.6, 0.8], [0.6, 0.8]]  # unit length
    assert client.calls[0][1] == ["a", "b"]
    assert client.calls[0][2]["output_dimensionality"] == GEMINI_DIM


async def test_ollama_adapter_uses_the_model_name(hass: HomeAssistant, load) -> None:
    client = FakeOllama()
    load("ollama", client)
    e = await embedder(hass, 10, "ollama", "mxbai-embed-large")
    assert e.source == "ollama:mxbai-embed-large"
    assert await e.embed(["a"]) == [[0.0, 1.0]]
    assert client.calls == [("mxbai-embed-large", ["a"])]
    assert (await embedder(hass, 10, "ollama")).source == f"ollama:{DEFAULT_OLLAMA_MODEL}"


async def test_automatic_follows_the_provider_of_the_memory_task(hass: HomeAssistant, load) -> None:
    load("openai_conversation", object())
    load("google_generative_ai_conversation", FakeGemini())
    load("ollama", FakeOllama({"nomic-embed-text": None}))
    for domain, source in (
        ("openai_conversation", OPENAI_SOURCE),
        ("google_generative_ai_conversation", GEMINI_SOURCE),
        ("ollama", f"ollama:{DEFAULT_OLLAMA_MODEL}"),
    ):
        assert (await embedder(hass, 10, "auto", task_domain=domain)).source == source
    for other in ("anthropic", None):  # no embeddings of their own: nothing leaves for another one
        assert await embedder(hass, 10, "auto", task_domain=other) is TRIGRAMS


async def test_a_choice_that_is_not_set_up_falls_back_to_words(hass: HomeAssistant, load) -> None:
    load("openai_conversation", object())
    for choice in ("gemini", "ollama"):
        assert await embedder(hass, 10, choice) is TRIGRAMS
    assert await embedder(hass, 10, "words") is TRIGRAMS  # even with OpenAI set up
    assert (await embedder(hass, 10, "openai")).source == OPENAI_SOURCE


async def test_changing_the_adapter_embeds_the_facts_again(hass: HomeAssistant, load) -> None:
    load("ollama", FakeOllama())
    memory = Memory(hass, "adapter")
    await memory.async_load()
    await memory.remember(Client(FACTS[:2], await embedder(hass, 10, "words")), "q", "a", TODAY)
    assert memory.embeddings == TRIGRAM_SOURCE
    await memory.remember(Client(FACTS[2:3], await embedder(hass, 10, "ollama")), "q", "a", TODAY)
    assert memory.embeddings.startswith("ollama:")
    assert all(f["emb"] == [0.0, 1.0] for f in memory.facts)


async def test_the_memory_client_follows_the_options(hass: HomeAssistant, load) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.openvoicedisplay.assistant.memory.setup import make_client

    load("openai_conversation", object())
    load("ollama", FakeOllama())
    entry = MockConfigEntry(domain="openvoicedisplay", options={})
    assert (await make_client(hass, entry, 10)).embedder is TRIGRAMS  # default task: not OpenAI
    entry = MockConfigEntry(domain="openvoicedisplay", options={"memory_embeddings": "openai"})
    assert (await make_client(hass, entry, 10)).embedder.source == OPENAI_SOURCE
    entry = MockConfigEntry(
        domain="openvoicedisplay",
        options={"memory_embeddings": "ollama", "memory_ollama_model": "bge-m3"},
    )
    assert (await make_client(hass, entry, 10)).embedder.source == "ollama:bge-m3"
    entry = MockConfigEntry(domain="openvoicedisplay", options={"memory_embeddings": "words"})
    assert (await make_client(hass, entry, 10)).embedder is TRIGRAMS


async def test_automatic_takes_ollama_with_an_embedding_model(hass: HomeAssistant, load) -> None:
    client = FakeOllama({"llama3:8b": ["completion"], "my-embedder:latest": ["embedding"]})
    load("ollama", client)
    e = await embedder(hass, 10, "auto", task_domain="ollama")
    assert e.source == "ollama:my-embedder:latest"
    assert await e.embed(["a"]) == [[0.0, 1.0]]
    assert client.calls == [("my-embedder:latest", ["a"])]


async def test_automatic_prefers_the_configured_model_when_installed(
    hass: HomeAssistant, load
) -> None:
    load("ollama", FakeOllama({"other:latest": ["embedding"], "mxbai-embed-large:latest": None}))
    assert (await embedder(hass, 10, "auto", "mxbai-embed-large", "ollama")).source == (
        "ollama:mxbai-embed-large:latest"
    )


async def test_automatic_knows_embedding_models_by_name_when_capabilities_are_missing(
    hass: HomeAssistant, load
) -> None:
    load("ollama", FakeOllama({"llama3:8b": None, "bge-m3:latest": None}))
    assert (await embedder(hass, 10, "auto", task_domain="ollama")).source == "ollama:bge-m3:latest"


async def test_automatic_skips_ollama_without_an_embedding_model(hass: HomeAssistant, load) -> None:
    load("ollama", FakeOllama({"llama3:8b": ["completion"], "llava:7b": ["completion", "vision"]}))
    assert await embedder(hass, 10, "auto", task_domain="ollama") is TRIGRAMS


async def test_automatic_skips_an_ollama_server_that_does_not_answer(
    hass: HomeAssistant, load
) -> None:
    load("ollama", FakeOllama({"nomic-embed-text": None}, down=True))
    assert await embedder(hass, 10, "auto", task_domain="ollama") is TRIGRAMS


async def test_gemini_and_ollama_embeddings_are_not_booked_as_costs(
    hass: HomeAssistant, load
) -> None:
    usage = async_capture_events(hass, EVENT_USAGE)
    load("ollama", FakeOllama({"nomic-embed-text": None}))
    await (await embedder(hass, 10, "auto", task_domain="ollama")).embed(["a"])
    load("google_generative_ai_conversation", FakeGemini())
    await (await embedder(hass, 10, "gemini")).embed(["a"])
    await hass.async_block_till_done()
    assert usage == []
