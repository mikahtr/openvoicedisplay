"""Memory module: remember without duplicates, never sensitive,
forget for real (also from the backups), consolidation with loss protection, prompt state,
triggers, tool."""

import datetime as dt
import json
from unittest.mock import patch

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events

from custom_components.openvoicedisplay.assistant.memory.embeddings import OPENAI_SOURCE, Embedder
from custom_components.openvoicedisplay.assistant.memory.logic import Memory
from custom_components.openvoicedisplay.assistant.memory.prompts import prompts
from custom_components.openvoicedisplay.assistant.memory.sensor import MemorySensor
from custom_components.openvoicedisplay.assistant.util import is_trivial
from custom_components.openvoicedisplay.const import SIGNAL_ANSWER
from custom_components.openvoicedisplay.texts import text
from tests.rows import tool_rows

from .fake_ai_task import add_fake_task

TODAY = "2026-10-12"
NOW = dt.datetime(2026, 10, 12, 18, 0, tzinfo=dt.timezone(dt.timedelta(hours=2)))


@pytest.fixture(autouse=True)
def frozen_clock(freezer) -> None:
    """The clock stands at NOW: the nightly run is due 3:30 the next morning, whenever tests run."""
    freezer.move_to(NOW)


class Client:
    def __init__(self, extracted=(), consolidated=None, sensitive=False):
        self.vectors, self.extracted, self.consolidated, self.calls, self.sensitive = (
            {},
            list(extracted),
            consolidated,
            [],
            sensitive,
        )

    @property
    def embedder(self):
        """OpenAI's source and thresholds, vectors from embed() (the stores keep OpenAI's)."""
        return Embedder(OPENAI_SOURCE, 0.95, 0.50, 0.25, self.embed)

    async def embed(self, texts):
        self.calls.append(("embed", list(texts)))
        out = []
        for t in texts:
            key = t.split(":")[0]
            i = self.vectors.setdefault(key, len(self.vectors))
            out.append([1.0 if j == i else 0.0 for j in range(32)])
        return out

    async def extract(self, question, answer, today):
        self.calls.append(("extract", question))
        return {"facts": self.extracted, "sensitive": self.sensitive}

    async def consolidate(self, facts, today):
        self.calls.append(("consolidate", len(facts)))
        return self.consolidated


@pytest.fixture
async def memory(hass: HomeAssistant):
    m = Memory(hass, "test", now=lambda: NOW)
    await m.async_load()
    return m


async def test_remember_without_duplicates(memory) -> None:
    c = Client(["Kaffee: Alex trinkt Kaffee schwarz", "Uni: Alex studiert in Springfield"])
    assert await memory.remember(c, "f", "a", TODAY) == 2
    c.extracted = ["Kaffee: Alex trinkt Kaffee schwarz"]
    assert await memory.remember(c, "f", "a", TODAY) == 0
    assert [f["text"] for f in memory.facts] == [
        "Kaffee: Alex trinkt Kaffee schwarz",
        "Uni: Alex studiert in Springfield",
    ]


async def test_forget_deletes_for_real(memory) -> None:
    c = Client(["Kaffee: Alex trinkt Kaffee schwarz", "Uni: Alex studiert in Springfield"])
    await memory.remember(c, "f", "a", TODAY)
    assert (
        await memory.forget(c, "Kaffee", TODAY, "de")
        == "Gelöscht: Kaffee: Alex trinkt Kaffee schwarz"  # german-ok
    )
    assert [f["text"] for f in memory.facts] == ["Uni: Alex studiert in Springfield"]
    assert memory.history == []
    assert "Kaffee" not in json.dumps(memory._data())
    assert await memory.forget(c, "Zahnarzt-Nichts", TODAY, "de") in (  # german-ok
        "Nichts Passendes gefunden.",  # german-ok
        "Gelöscht: Uni: Alex studiert in Springfield",  # german-ok
    )


async def create_facts(memory, n):
    c = Client([f"F{i}: Alex Fakt {i}" for i in range(n)])
    await memory.remember(c, "f", "a", "2026-10-01")
    return c


async def test_consolidation_rejects_heavy_loss(memory) -> None:
    c = await create_facts(memory, 12)
    before = json.dumps(memory.facts)
    c.consolidated = {"facts": [{"text": "F0: Alex Fakt 0", "date": "2026-10-01"}]}
    with pytest.raises(RuntimeError, match="rejected"):
        await memory.consolidate(c, TODAY)
    assert json.dumps(memory.facts) == before
    assert await memory.consolidate(c, TODAY, cleanup=True) == 1


async def test_consolidation_keeps_ids_and_embeds_only_new(memory) -> None:
    c = await create_facts(memory, 3)
    ids = {f["text"]: f["id"] for f in memory.facts}
    c.consolidated = {
        "facts": [
            {"text": "F0: Alex Fakt 0", "date": "2026-10-01"},
            {"text": "F1: Alex Fakt 1", "date": "kaputt"},  # german-ok
            {"text": "Neu: Alex fährt Rad", "date": "2026-10-12"},  # german-ok
        ]
    }
    c.calls.clear()
    assert await memory.consolidate(c, TODAY) == 3
    new_facts = {f["text"]: f for f in memory.facts}
    assert not any(f.get("new") for f in new_facts.values())
    assert new_facts["F0: Alex Fakt 0"]["id"] == ids["F0: Alex Fakt 0"]
    assert new_facts["F1: Alex Fakt 1"]["date"] == "2026-10-01"
    assert ("embed", ["Neu: Alex fährt Rad"]) in c.calls  # german-ok
    assert len(memory.backups) == 1
    c.calls.clear()
    await memory.consolidate(c, TODAY)
    assert c.calls == []


async def test_sensitive_is_not_remembered(memory) -> None:
    c = Client(["Gesundheit: Alex nimmt Tabletten"], sensitive=True)
    assert await memory.remember(c, "f", "a", TODAY) == 0
    assert memory.facts == [] and memory.history == []


async def test_state_facts_new_history(memory) -> None:
    c = await create_facts(memory, 2)
    c.consolidated = {
        "facts": [
            {"text": "F0: Alex Fakt 0", "date": "2026-10-01"},
            {"text": "F1: Alex Fakt 1", "date": "2026-10-01"},
        ]
    }
    await memory.consolidate(c, TODAY)
    c.extracted = ["Rad: Alex fährt Rad"]  # german-ok
    await memory.remember(
        c,
        "Wie weit ist es nach Berlin? Ich fahr mit dem Rad",  # german-ok
        "Etwa 25 km. " + "x " * 200,
        TODAY,  # german-ok
    )
    memory.history.insert(0, {"time": "2026-10-10T08:00+02:00", "question": "uralt", "answer": "a"})
    st = memory.state("de")
    assert st["facts"] == "- F0: Alex Fakt 0\n- F1: Alex Fakt 1"
    assert st["new"] == "- Rad: Alex fährt Rad"  # german-ok
    last = st["history"].splitlines()[-1]
    assert last.startswith(
        "- Mo 18:00: Wie weit ist es nach Berlin? Ich fahr mit dem Rad → Etwa 25 km."  # german-ok
    )
    assert last.endswith(" …")
    assert "uralt" not in st["history"]
    assert memory.state("de", max_chars=20)["facts"].count("- ") == 1


async def test_persists(hass, memory) -> None:
    await memory.remember(Client(["Kaffee: Alex"]), "f", "a", TODAY)
    await memory.async_save_now()
    again = Memory(hass, "test", now=lambda: NOW)
    await again.async_load()
    assert [f["text"] for f in again.facts] == ["Kaffee: Alex"]


def test_prompts_use_the_name() -> None:
    p = prompts("Alex", "de")
    assert "{name}" not in p.extract and "{name}" not in p.consolidate
    assert "über Alex, die Person" in p.extract  # german-ok
    assert "Alex ist gerade im Bett" in p.not_remember  # german-ok
    assert "Alex is in bed right now" in prompts("Alex", "en").not_remember


@pytest.mark.parametrize(
    ("answer", "tools", "trivial"),
    [
        ("Ok.", [], True),
        ("Das Licht ist jetzt aus, gute Nacht.", ["execute_services"], True),  # german-ok
        ("Das Licht ist jetzt aus, gute Nacht.", ["get_data"], False),  # german-ok
        ("Morgen wird es sonnig und warm in Musterstadt.", [], False),  # german-ok
        (
            "Eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn",  # german-ok
            ["music"],
            False,
        ),
    ],
)
def test_is_trivial(answer, tools, trivial) -> None:
    calls = [{"name": t, "args": {}} for t in tools]
    assert (
        is_trivial(calls, answer, ["execute_services", "manage_timer", "system_control", "music"])
        is trivial
    )


# ---------- integration in the assistant entry ----------

AGENT = "conversation.openai_conversation"
TOOL = {
    "name": "memory",
    "description": "forget",
    "parameters": {
        "type": "object",
        "properties": {"action": {"type": "string"}, "topic": {"type": "string"}},
    },
    "builtin": "memory",
}


@pytest.fixture
async def assistant(hass: HomeAssistant, monkeypatch):
    client = Client(["Spiel: Alex spielt Fortnite"])

    async def make_client(*_args):
        return client

    monkeypatch.setattr(
        "custom_components.openvoicedisplay.assistant.memory.setup.make_client", make_client
    )
    hass.states.async_set("binary_sensor.ki_pause", "off")
    entry = MockConfigEntry(
        domain="openvoicedisplay",
        unique_id="assistant",
        options={
            "debug": True,
            "main_agent": AGENT,
            "memory": True,
            "user_name": "Alex",
            "pause_entity": "binary_sensor.ki_pause",
            "assistant_tools": tool_rows([TOOL]),
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry, client
    await hass.config_entries.async_unload(entry.entry_id)


def answer(
    hass,
    question="Ich spiele gern Fortnite, was kostet das?",
    text="Fortnite ist kostenlos spielbar, es gibt aber Käufe.",  # german-ok
    tools=(),
):
    async_dispatcher_send(
        hass,
        SIGNAL_ANSWER,
        {
            "agent_id": AGENT,
            "question": question,
            "answer": text,
            "tool_calls": list(tools),
            "conversation_id": "c",
            "device_id": None,
        },
    )


async def test_answer_is_remembered_and_sensor_updates(hass, assistant) -> None:
    usage = async_capture_events(hass, "openvoicedisplay_usage")
    answer(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    state = hass.states.get("sensor.openvoicedisplay_memory")
    assert state.attributes["new_facts"] == "- Spiel: Alex spielt Fortnite"
    assert "Ich spiele gern Fortnite" in state.attributes["history"]
    assert usage == []  # the fake client books nothing


async def test_not_remembered_when_trivial_paused_or_forgetting(hass, assistant) -> None:
    _entry, client = assistant
    answer(hass, text="Ok.")
    answer(
        hass,
        text="Ich habe es vergessen, alles klar.",  # german-ok
        tools=[{"name": "memory", "args": {"action": "forget"}, "result": {}}],
    )
    hass.states.async_set("binary_sensor.ki_pause", "on")
    answer(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not any(a[0] == "extract" for a in client.calls)


async def test_builtin_forget_tool(hass, assistant) -> None:
    from homeassistant.helpers import llm

    answer(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    ctx = llm.LLMContext(
        platform="t", context=None, language="de", assistant="conversation", device_id=None
    )
    api = await llm.async_get_api(hass, "openvoicedisplay", ctx)
    result = await api.async_call_tool(
        llm.ToolInput(tool_name="memory", tool_args={"action": "forget", "topic": "Spiel"})
    )
    assert result.data == {"r": "Gelöscht: Spiel: Alex spielt Fortnite"}  # german-ok
    assert hass.states.get("sensor.openvoicedisplay_memory").attributes["new_facts"] == ""
    bad = await api.async_call_tool(
        llm.ToolInput(tool_name="memory", tool_args={"action": "remember"})
    )
    assert bad.data == {"r": "Ungültige Anfrage an das Gedächtnis."}  # german-ok


async def test_nightly_consolidation(hass, assistant) -> None:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    _entry, client = assistant
    answer(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    client.consolidated = {"facts": [{"text": "Spiel: Alex spielt Fortnite", "date": TODAY}]}
    night = dt_util.now().replace(hour=3, minute=30, second=0) + dt.timedelta(days=1)
    async_fire_time_changed(hass, night)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert ("consolidate", 1) in client.calls
    attrs = hass.states.get("sensor.openvoicedisplay_memory").attributes
    assert attrs["facts"] == "- Spiel: Alex spielt Fortnite" and attrs["new_facts"] == ""


async def test_nightly_consolidation_is_skipped_while_paused(hass, assistant) -> None:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    _entry, client = assistant
    answer(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set("binary_sensor.ki_pause", "on")
    night = dt_util.now().replace(hour=3, minute=30, second=0) + dt.timedelta(days=1)
    async_fire_time_changed(hass, night)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not [c for c in client.calls if c[0] == "consolidate"]


async def test_memory_off_skips_builtin_tool(hass: HomeAssistant) -> None:
    from homeassistant.helpers import llm

    entry = MockConfigEntry(
        domain="openvoicedisplay",
        unique_id="assistant",
        options={"main_agent": AGENT, "assistant_tools": tool_rows([TOOL])},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    ctx = llm.LLMContext(
        platform="t", context=None, language="de", assistant="conversation", device_id=None
    )
    api = await llm.async_get_api(hass, "openvoicedisplay", ctx)
    assert [t for t in api.tools if t.name not in ("alarm", "reminder")] == [] and hass.states.get(
        "sensor.openvoicedisplay_memory"
    ) is None


# ---------- OpenAI client (fake SDK, no network) ----------


WIRE_ANSWER = '{"facts": ["Alex mag Tee"], "sensitive": false}'  # german-ok


class _NS:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeOpenAI:
    def __init__(self, rate_limited=False):
        self.calls = []
        self.rate_limited = rate_limited
        self.embeddings = _NS(create=self._embed)
        self.chat = _NS(completions=_NS(create=self._chat))

    async def _embed(self, **kw):
        self.calls.append(("embed", kw))
        return _NS(
            data=[_NS(embedding=[0.123456789, 1.0]) for _ in kw["input"]],
            usage=_NS(prompt_tokens=5, completion_tokens=None, prompt_tokens_details=None),
        )

    async def _chat(self, **kw):
        import httpx
        import openai

        self.calls.append(("chat", kw))
        if self.rate_limited and kw.get("service_tier") == "flex":
            req = httpx.Request("POST", "https://x")
            raise openai.RateLimitError("busy", response=httpx.Response(429, request=req), body={})
        return _NS(
            choices=[_NS(message=_NS(content=WIRE_ANSWER))],
            usage=_NS(
                prompt_tokens=100,
                completion_tokens=10,
                prompt_tokens_details=_NS(cached_tokens=64),
            ),
            service_tier=kw.get("service_tier", "default"),
        )


async def test_client_books_usage(hass: HomeAssistant) -> None:
    import json

    from custom_components.openvoicedisplay.assistant.memory.client import MemoryClient
    from custom_components.openvoicedisplay.assistant.memory.embeddings import openai_embedder

    fake = FakeOpenAI()
    task = await add_fake_task(
        hass, json.loads(WIRE_ANSWER), [{"input_tokens": 100, "output_tokens": 10}]
    )
    usage = async_capture_events(hass, "openvoicedisplay_usage")
    fake.with_options = lambda **kw: fake
    client = MemoryClient(
        hass, openai_embedder(hass, fake, 20), prompts("Alex"), 20, task.entity_id
    )
    out = await client.extract("Ich trinke gern Tee", "Schön.", TODAY)  # german-ok
    assert out == {"facts": ["Alex mag Tee"], "sensitive": False}
    assert await client.embedder.embed(["x"]) == [[0.12346, 1.0]]
    await hass.async_block_till_done()
    assert TODAY in task.tasks[0].instructions
    assert [(e.data["model"], e.data["input_tokens"]) for e in usage] == [
        (task.entity_id, 100),  # a fake provider without a model in a config entry
        ("text-embedding-3-small", 5),
    ]


# ---------- review fixes ----------


async def test_saved_immediately_and_backups_apart(hass, memory, hass_storage) -> None:
    c = Client([f"F{i}: Alex Fakt {i}" for i in range(3)])
    await memory.remember(c, "f", "a", TODAY)
    main = hass_storage["openvoicedisplay.memory.test"]["data"]  # written at once, no delay
    assert len(main["facts"]) == 3 and "backups" not in main
    assert main["changed"].endswith("+00:00")  # UTC: no DST/offset ordering issue
    c.consolidated = {"facts": [{"text": "F0: Alex Fakt 0", "date": TODAY}]}
    await memory.consolidate(c, TODAY)
    backups = hass_storage["openvoicedisplay.memory.test.backups"]["data"]
    assert len(backups["backups"][0]) == 3
    again = Memory(hass, "test", now=lambda: NOW)
    await again.async_load()
    assert len(again.backups) == 1


async def test_forget_removes_the_fact_from_the_backups(memory, hass_storage) -> None:
    c = await create_facts(memory, 3)
    c.consolidated = {"facts": [{"text": f"F{i}: Alex Fakt {i}", "date": TODAY} for i in range(3)]}
    c.consolidated["facts"].append({"text": "Neu: Alex fährt Rad", "date": TODAY})  # german-ok
    await memory.consolidate(c, TODAY)
    assert "F1: Alex Fakt 1" in json.dumps(memory.backups)
    await memory.forget(c, "F1", TODAY, "en")
    stored = json.dumps(hass_storage["openvoicedisplay.memory.test.backups"]["data"])
    assert "F1: Alex" not in stored and "F0: Alex Fakt 0" in stored


async def test_old_recycle_bin_is_dropped_on_load(hass, hass_storage) -> None:
    hass_storage["openvoicedisplay.memory.test"] = {
        "version": 2,
        "key": "openvoicedisplay.memory.test",
        "data": {"facts": [], "deleted": [{"text": "Kaffee: Alex trinkt Kaffee"}]},
    }
    m = Memory(hass, "test", now=lambda: NOW)
    await m.async_load()
    assert "deleted" not in hass_storage["openvoicedisplay.memory.test"]["data"]


async def test_clear_service_forgets_everything(hass, assistant, hass_storage) -> None:
    _entry, client = assistant
    client.extracted = ["F0: Alex Fakt 0"]
    answer(hass, question="Frage mit genug Worten bitte")  # german-ok
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (
        hass.states.get("sensor.openvoicedisplay_memory").attributes["facts"]
        or hass.states.get("sensor.openvoicedisplay_memory").attributes["new_facts"]
    )
    await hass.services.async_call("openvoicedisplay", "memory_clear", {}, blocking=True)
    attrs = hass.states.get("sensor.openvoicedisplay_memory").attributes
    assert attrs["facts"] == attrs["new_facts"] == attrs["history"] == ""
    assert "Alex" not in json.dumps(hass_storage)


async def test_consolidate_service_with_cleanup(hass, assistant) -> None:
    _entry, client = assistant
    for i in range(12):
        client.extracted = [f"F{i}: Alex Fakt {i}"]
        answer(hass, question=f"Frage {i} mit genug Worten bitte")  # german-ok
        await hass.async_block_till_done(wait_background_tasks=True)
    client.consolidated = {"facts": [{"text": "F0: Alex Fakt 0", "date": TODAY}]}
    with pytest.raises(Exception, match="rejected"):
        await hass.services.async_call("openvoicedisplay", "memory_consolidate", {}, blocking=True)
    await hass.services.async_call(
        "openvoicedisplay", "memory_consolidate", {"cleanup": True}, blocking=True
    )
    assert (
        hass.states.get("sensor.openvoicedisplay_memory").attributes["facts"] == "- F0: Alex Fakt 0"
    )


async def test_english_public_names(hass, assistant) -> None:
    """Sensor attributes facts/new_facts/history, memory_consolidate.cleanup only."""
    attrs = hass.states.get("sensor.openvoicedisplay_memory").attributes
    assert {"facts", "new_facts", "history"} <= set(attrs)
    assert not {"liste", "new", "verlauf"} & set(attrs)  # german-ok
    assert MemorySensor._unrecorded_attributes == frozenset({"facts", "new_facts", "history"})
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            "openvoicedisplay", "memory_consolidate", {"aufraeumen": True}, blocking=True
        )


async def test_custom_tool_name_forget_turn_not_remembered(hass: HomeAssistant, monkeypatch):
    client = Client(["Spiel: Alex spielt Fortnite"])

    async def make_client(*_args):
        return client

    monkeypatch.setattr(
        "custom_components.openvoicedisplay.assistant.memory.setup.make_client", make_client
    )
    entry = MockConfigEntry(
        domain="openvoicedisplay",
        unique_id="assistant",
        options={
            "main_agent": AGENT,
            "memory": True,
            "assistant_tools": tool_rows([{**TOOL, "name": "my_forget"}]),
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    answer(
        hass,
        text="Ich habe es vergessen, alles klar so.",  # german-ok
        tools=[{"name": "my_forget", "args": {"action": "forget"}, "result": {}}],
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not any(a[0] == "extract" for a in client.calls)
    await hass.config_entries.async_unload(entry.entry_id)


class VecClient(Client):
    """Embeddings given per text (to model 'related but below the threshold')."""

    def __init__(self, vecs, **kw):
        super().__init__(**kw)
        self.vecs = vecs

    async def embed(self, texts):
        self.calls.append(("embed", list(texts)))
        return [self.vecs[t] for t in texts]


async def test_forget_miss_offers_closest_facts(memory) -> None:
    """The model often searches with an umbrella term ('Lieblingstee') that scores below 0.50;
    instead of a dead end it gets the closest facts and can repeat with the exact text."""
    tee = "Alex trinkt am liebsten grünen Sencha-Tee."  # german-ok
    uni = "Alex studiert in Springfield."
    c = VecClient(
        {tee: [1.0, 0.0, 0.0], uni: [0.0, 1.0, 0.0], "Lieblingstee": [0.4, 0.0, 0.92]},
        extracted=[tee, uni],
    )
    await memory.remember(c, "f", "a", TODAY)
    reply = await memory.forget(c, "Lieblingstee", TODAY, "de")
    assert reply.startswith("Nichts eindeutig Passendes gefunden.")  # german-ok
    assert tee in reply and uni not in reply  # unrelated facts (cos < 0.25) not offered
    assert len(memory.facts) == 2 and memory.history  # nothing deleted yet
    assert await memory.forget(c, tee, TODAY, "de") == "Gelöscht: " + tee  # german-ok
    assert (
        await memory.forget(c, "Lieblingstee", TODAY, "de")
        == "Nichts Passendes gefunden."  # german-ok
    )  # german-ok


async def test_configured_task_is_used(hass: HomeAssistant, monkeypatch) -> None:
    """Option memory_task: extraction and tidy-up through that AI task entity."""

    from custom_components.openvoicedisplay.assistant.memory import setup as mem_setup

    task = await add_fake_task(hass, {"facts": [], "sensitive": False})
    entry = MockConfigEntry(domain="openvoicedisplay", options={"memory_task": task.entity_id})
    client = await mem_setup.make_client(hass, entry, 20)
    await client.extract("Ich trinke gern Tee", "Schön.", TODAY)  # german-ok
    task.answer = {"check": [], "facts": []}
    await client.consolidate([{"date": TODAY, "text": "x"}], TODAY)
    assert len(task.tasks) == 2


# ---------- model-facing text and wire names ----------


@pytest.mark.parametrize("language", ["de", "en"])
def test_prompts_are_filled_and_use_english_wire_names(language) -> None:
    from custom_components.openvoicedisplay.assistant.memory.client import (
        consolidate_schema,
        extract_schema,
    )
    from custom_components.openvoicedisplay.prompts import keys

    p = prompts("Alex", language)
    for rendered in (p.extract.format(today=TODAY), p.consolidate.format(today=TODAY)):
        assert "{" not in rendered and "Alex" in rendered
    assert "sensitive = true" in p.extract and "facts" in p.consolidate
    assert keys(language, "memory") == {}  # one schema in every language
    schema = extract_schema(lambda n: n)
    assert list(schema["properties"]) == ["facts", "sensitive"]
    assert set(consolidate_schema(lambda n: n)["properties"]) == {"check", "facts"}


def test_user_turn_of_the_extraction() -> None:
    from custom_components.openvoicedisplay.prompts import prompt

    assert prompt("de", "memory_extract_user").format(question="q", answer="a") == (
        "Frage: q\nAntwort: a"  # german-ok
    )
    assert prompt("en", "memory_extract_user").format(question="q", answer="a") == (
        "Question: q\nAnswer: a"
    )


# ---------- D1: tool names and arguments ----------


async def test_english_answers_of_the_forget_tool(hass, assistant) -> None:
    from homeassistant.helpers import llm

    ctx = llm.LLMContext(
        platform="t", context=None, language="en", assistant="conversation", device_id=None
    )
    api = await llm.async_get_api(hass, "openvoicedisplay", ctx)
    bad = await api.async_call_tool(
        llm.ToolInput(tool_name="memory", tool_args={"action": "remember"})
    )
    assert bad.data == {"r": "Invalid request to the memory."}


# ---------- a provider that is down: nothing breaks ----------


@pytest.fixture
def provider_down(monkeypatch):
    async def down(*_args):
        raise RuntimeError("provider down")

    monkeypatch.setattr(
        "custom_components.openvoicedisplay.assistant.memory.setup.make_client", down
    )


async def test_remembering_with_the_provider_down_keeps_the_memory(
    hass, assistant, provider_down, caplog
) -> None:
    answer(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "Remembering failed" in caplog.text
    assert hass.states.get("sensor.openvoicedisplay_memory").attributes["new_facts"] == ""


async def test_nightly_consolidation_with_the_provider_down_keeps_the_facts(
    hass, assistant, caplog
) -> None:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    answer(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    async def down(*_args):
        raise RuntimeError("provider down")

    with patch("custom_components.openvoicedisplay.assistant.memory.setup.make_client", down):
        night = dt_util.now().replace(hour=3, minute=30, second=0) + dt.timedelta(days=1)
        async_fire_time_changed(hass, night)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert "Consolidating failed" in caplog.text
    assert (
        hass.states.get("sensor.openvoicedisplay_memory").attributes["new_facts"]
        == "- Spiel: Alex spielt Fortnite"
    )


async def test_forgetting_with_the_provider_down_says_so(hass, assistant) -> None:
    from homeassistant.helpers import llm

    answer(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    async def down(*_args):
        raise RuntimeError("provider down")

    ctx = llm.LLMContext(
        platform="t", context=None, language="en", assistant="conversation", device_id=None
    )
    api = await llm.async_get_api(hass, "openvoicedisplay", ctx)
    with patch("custom_components.openvoicedisplay.assistant.memory.setup.make_client", down):
        result = await api.async_call_tool(
            llm.ToolInput(tool_name="memory", tool_args={"action": "forget", "topic": "Spiel"})
        )
    assert result.data == {"r": text("en", "memory.unavailable")}
    assert hass.states.get("sensor.openvoicedisplay_memory").attributes["new_facts"] != ""
