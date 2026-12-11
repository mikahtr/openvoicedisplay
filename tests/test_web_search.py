"""Web search: search agent (Gemini with Google search),
fallback Tavily, then the fallback search agent with a daily limit."""

from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from homeassistant.components import conversation
from homeassistant.components.conversation.trace import (
    ConversationTraceEventType,
    async_conversation_trace_append,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import intent
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed_exact,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.openvoicedisplay.assistant.tools import ToolConfig
from custom_components.openvoicedisplay.assistant.web_search import setup as ws
from custom_components.openvoicedisplay.const import (
    CONF_PAUSE_ENTITY,
    CONF_PROMPTS,
    CONF_TAVILY_KEY,
    DOMAIN,
)
from custom_components.openvoicedisplay.external.tavily import tavily_country
from custom_components.openvoicedisplay.texts import text
from tests.rows import tool_rows

TAVILY = "https://api.tavily.com/search"
LIMIT_TEXT = text("de", "web_search.limit")
UNAVAILABLE = text("de", "web_search.error_unavailable")


def text_de(key: str, **kw: Any) -> str:
    return text("de", key, **kw)


DATE_LINE = "Aktuelles Datum: {date} (nur zur Einordnung, wie neu etwas ist)."  # german-ok


class FakeAgent(conversation.AbstractConversationAgent):
    def __init__(self, replies: list[Any]) -> None:
        self.replies = replies  # str = answer, ("error", text) = error response, Exception
        self.texts: list[str] = []

    @property
    def supported_languages(self) -> str:
        return "*"

    async def async_process(self, user_input: conversation.ConversationInput):
        self.texts.append(user_input.text)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        response = intent.IntentResponse(language=user_input.language)
        if isinstance(reply, tuple):
            response.async_set_error(intent.IntentResponseErrorCode.UNKNOWN, reply[1])
        else:
            response.async_set_speech(reply)
        return conversation.ConversationResult(response=response)


class FakeOpenAI(conversation.AbstractConversationAgent):
    """The fallback search agent (e.g. OpenAI with web search); writes token stats into the
    conversation trace as the providers do."""

    def __init__(self, text: str = "Answer", fail: Exception | None = None) -> None:
        self.text, self.fail = text, fail
        self.calls: list[dict[str, Any]] = []
        self.no_usage = False

    @property
    def supported_languages(self) -> str:
        return "*"

    async def async_process(self, user_input: conversation.ConversationInput):
        self.calls.append(
            {"input": user_input.text, "instructions": user_input.extra_system_prompt}
        )
        if self.fail:
            raise self.fail
        if not self.no_usage:
            async_conversation_trace_append(
                ConversationTraceEventType.AGENT_DETAIL,
                {"stats": {"input_tokens": 100, "output_tokens": 20, "cached_input_tokens": 30}},
            )
        response = intent.IntentResponse(language=user_input.language)
        response.async_set_speech(self.text)
        return conversation.ConversationResult(response=response)


@pytest.fixture
async def env(hass: HomeAssistant, monkeypatch):
    """Factory: WebSearch with the given options, fake agent and fake OpenAI."""
    hass.config.country = "DE"
    hass.config.language = "de"
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    monkeypatch.setattr(ws, "sleep", fake_sleep)
    logbook: list[dict[str, Any]] = []
    usage: list[dict[str, Any]] = []
    hass.bus.async_listen("logbook_entry", lambda e: logbook.append(dict(e.data)))
    hass.bus.async_listen(f"{DOMAIN}_usage", lambda e: usage.append(dict(e.data)))

    async def make(replies=None, openai=None, **options: Any):
        options.setdefault(CONF_TAVILY_KEY, "tvly-key")
        agent = None
        if replies is not None:
            agent_entry = MockConfigEntry(domain="google_generative_ai_conversation")
            agent_entry.add_to_hass(hass)
            agent = FakeAgent(replies)
            conversation.async_set_agent(hass, agent_entry, agent)
            options[ws.CONF_SEARCH_AGENT] = agent_entry.entry_id
        fake = openai or FakeOpenAI()
        fallback_entry = MockConfigEntry(domain="openai_conversation")
        fallback_entry.add_to_hass(hass)
        conversation.async_set_agent(hass, fallback_entry, fake)
        options.setdefault(ws.CONF_SEARCH_FALLBACK_AGENT, fallback_entry.entry_id)
        entry = MockConfigEntry(domain=DOMAIN, options=options)
        entry.add_to_hass(hass)
        module = ws.WebSearch(hass, entry)
        await module.async_setup()
        return SimpleNamespace(
            module=module, agent=agent, openai=fake, sleeps=sleeps, logbook=logbook, usage=usage
        )

    return make


def _tavily(aioclient_mock: AiohttpClientMocker, body: dict[str, Any]) -> None:
    aioclient_mock.post(TAVILY, json=body)


# ---------- Gemini agent ----------


async def test_search_agent_answer_and_logbook(hass: HomeAssistant, env, aioclient_mock) -> None:
    e = await env(replies=["Bayern won 2-1."])
    assert await e.module.search("Bayern result") == "Bayern won 2-1."
    today = dt_util.now().strftime("%Y-%m-%d")
    assert e.agent.texts == [f"{DATE_LINE.format(date=today)} Suche: Bayern result"]  # german-ok
    await hass.async_block_till_done()
    assert e.logbook == [
        {
            "name": text("de", "web_search.logbook_name"),
            "message": e.module.entry.options["search_agent"],  # the source only, never the query
        }
    ]
    assert aioclient_mock.call_count == 0


async def test_gemini_503_retried_after_2s(hass: HomeAssistant, env, aioclient_mock) -> None:
    e = await env(replies=[("error", "503 Service UNAVAILABLE"), "Second try."])
    assert await e.module.search("x") == "Second try."
    assert e.sleeps == [2] and len(e.agent.texts) == 2


async def test_gemini_overloaded_agent_error_retried(hass: HomeAssistant, env) -> None:
    """An agent error comes back as an error response (as with conversation.process)."""
    e = await env(replies=[HomeAssistantError("Model is overloaded"), "Ok."])
    assert await e.module.search("x") == "Ok."


async def test_call_exception_is_not_retried(hass: HomeAssistant, env, monkeypatch) -> None:
    """An exception out of the call itself is never retried (as in the script)."""
    from custom_components.openvoicedisplay.assistant.web_search import setup as ws

    e = await env(replies=["never"])

    async def boom(*args, **kwargs):
        raise RuntimeError("503 overloaded")

    monkeypatch.setattr(ws.conversation, "async_converse", boom)
    await e.module.search("x")
    assert e.sleeps == []


async def test_gemini_other_error_goes_to_tavily(hass: HomeAssistant, env, aioclient_mock) -> None:
    _tavily(
        aioclient_mock, {"answer": "It is 12 degrees.", "results": [{"title": "T", "content": "c"}]}
    )
    e = await env(replies=[("error", "Quota exceeded"), "never"])
    assert await e.module.search("weather") == "Kurzantwort: It is 12 degrees.\n- T: c"  # german-ok
    assert e.sleeps == [] and len(e.agent.texts) == 1
    await hass.async_block_till_done()
    assert e.logbook[-1]["message"] == "Tavily"


async def test_gemini_empty_speech_goes_to_fallback(
    hass: HomeAssistant, env, aioclient_mock
) -> None:
    _tavily(aioclient_mock, {"answer": "A.", "results": [{"title": "T", "content": "c"}]})
    e = await env(replies=[""])
    assert await e.module.search("x") == "Kurzantwort: A.\n- T: c"  # german-ok


# ---------- Tavily ----------


async def test_tavily_formatting(hass: HomeAssistant, env, aioclient_mock) -> None:
    long = "word  \n " * 100
    _tavily(
        aioclient_mock,
        {
            "answer": "The price is 3 euros. More details follow.",
            "results": [
                {
                    "title": "Title A",
                    "content": long,
                    "published_date": "Mon, 13 Oct 2026 10:00:00 GMT",
                },
                {"title": "Title B", "content": "short"},
            ],
        },
    )
    e = await env()
    result = await e.module.search("price")
    cut = " ".join(long.split())[:350]
    assert result == (
        "Kurzantwort: The price is 3 euros. More details follow.\n"  # german-ok
        f"- 13 Oct 2026, Title A: {cut}\n"
        "- Title B: short"
    )
    body = aioclient_mock.mock_calls[0][2]
    assert body == {
        "query": "price",
        "search_depth": "basic",
        "include_answer": "basic",
        "max_results": 5,
        "country": "germany",
    }
    assert aioclient_mock.mock_calls[0][3]["Authorization"] == "Bearer tvly-key"
    assert e.openai.calls == []


async def test_tavily_non_answer_dropped(hass: HomeAssistant, env, aioclient_mock) -> None:
    _tavily(
        aioclient_mock,
        {
            "answer": "The sources do not provide the date. It may be soon.",
            "results": [{"title": "T", "content": "c"}],
        },
    )
    e = await env()
    assert await e.module.search("x") == (
        "Fundstellen (ohne Kurzantwort, auf das Datum achten):\n- T: c"  # german-ok
    )


async def test_tavily_answer_without_results_is_no_result(
    hass: HomeAssistant, env, aioclient_mock
) -> None:
    """As websuche.py: a short answer alone (no sources) counts as no result."""
    _tavily(aioclient_mock, {"answer": "A.", "results": []})
    e = await env(openai=FakeOpenAI("New"))
    assert await e.module.search("x") == "New"
    assert aioclient_mock.call_count == 1


async def test_tavily_empty_twice_then_openai(hass: HomeAssistant, env, aioclient_mock) -> None:
    _tavily(aioclient_mock, {"answer": "", "results": []})
    e = await env(openai=FakeOpenAI("New"))
    assert await e.module.search("x") == "New"
    assert aioclient_mock.call_count == 2
    await hass.async_block_till_done()
    assert e.logbook[-1]["message"] == "OpenAI/Fehler"  # german-ok


async def test_tavily_http_error_then_openai(hass: HomeAssistant, env, aioclient_mock) -> None:
    aioclient_mock.post(TAVILY, status=432)
    e = await env(openai=FakeOpenAI("New"))
    assert await e.module.search("x") == "New"


async def test_no_tavily_key_straight_to_openai(hass: HomeAssistant, env, aioclient_mock) -> None:
    e = await env(openai=FakeOpenAI("Direct"), **{CONF_TAVILY_KEY: ""})
    assert await e.module.search("x") == "Direct"
    assert aioclient_mock.call_count == 0


# ---------- OpenAI ----------


async def test_openai_call_cleanup_and_usage(hass: HomeAssistant, env) -> None:
    text = (
        "The **rate** is 5 euros ([exchange.example](https://exchange.example/x)). According to "
        "[Source](https://q.example) it rises.\n\n More."
    )
    e = await env(
        openai=FakeOpenAI(text), **{CONF_TAVILY_KEY: "", ws.CONF_SEARCH_CITY: "Musterstadt"}
    )
    assert (
        await e.module.search("rate") == "The rate is 5 euros. According to Source it rises. More."
    )
    call = e.openai.calls[0]
    today = dt_util.now().strftime("%Y-%m-%d")
    assert call["input"] == "rate"
    start = f"{DATE_LINE.format(date=today)} {text_de('web_search.place', city='Musterstadt')}"
    region = "Bevorzuge Quellen mit Bezug zu DE."  # german-ok
    assert call["instructions"].startswith(f"{start} {region} Suche im Web")  # german-ok
    await hass.async_block_till_done()
    (usage,) = e.usage
    assert usage["source"] == "web_search"
    assert (usage["input_tokens"], usage["output_tokens"], usage["cached_tokens"]) == (100, 20, 30)
    assert usage["extra_usd"] == 0.01


async def test_openai_fee_comes_from_the_price_option(hass: HomeAssistant, env) -> None:
    e = await env(openai=FakeOpenAI("A result."), **{CONF_TAVILY_KEY: "", "price_web_search": 0.02})
    await e.module.search("rate")
    await hass.async_block_till_done()
    assert e.usage[0]["extra_usd"] == 0.02


async def test_openai_without_city_and_empty_text(hass: HomeAssistant, env) -> None:
    hass.config.location_name = "Home"  # HA's default is no city
    e = await env(openai=FakeOpenAI("  "), **{CONF_TAVILY_KEY: ""})
    assert await e.module.search("x") == UNAVAILABLE
    assert "Musterstadt" not in e.openai.calls[0]["instructions"]


async def test_openai_exception(hass: HomeAssistant, env) -> None:
    e = await env(openai=FakeOpenAI(fail=TimeoutError("slow")), **{CONF_TAVILY_KEY: ""})
    assert await e.module.search("x") == UNAVAILABLE


async def test_paused_limit_message(hass: HomeAssistant, env) -> None:
    hass.states.async_set("input_boolean.ki_pause", "on")
    e = await env(**{CONF_TAVILY_KEY: "", CONF_PAUSE_ENTITY: "input_boolean.ki_pause"})
    assert await e.module.search("x") == LIMIT_TEXT
    assert e.openai.calls == []


async def test_daily_limit_and_store(hass: HomeAssistant, env, hass_storage) -> None:
    e = await env(**{CONF_TAVILY_KEY: ""})
    for _ in range(25):
        assert await e.module.search("x") == "Answer"
    assert await e.module.search("x") == LIMIT_TEXT
    assert len(e.openai.calls) == 25
    today = dt_util.now().date().isoformat()
    await hass.async_block_till_done()
    assert hass_storage["openvoicedisplay.web_search"]["data"] == {today: 25}
    # a new module (restart) keeps the count
    again = ws.WebSearch(hass, e.module.entry)
    await again.async_setup()
    assert await again.search("x") == LIMIT_TEXT


async def test_old_days_are_not_counted(hass: HomeAssistant, env, hass_storage) -> None:
    hass_storage["openvoicedisplay.web_search"] = {
        "version": 1,
        "key": "openvoicedisplay.web_search",
        "data": {"2020-01-01": 25},
    }
    e = await env(**{CONF_TAVILY_KEY: ""})
    assert await e.module.search("x") == "Answer"


async def test_fallback_crash(hass: HomeAssistant, env, monkeypatch) -> None:
    e = await env(**{CONF_TAVILY_KEY: ""})

    async def boom(query: str, language: str | None) -> tuple[str, bool]:
        raise RuntimeError("broken")

    monkeypatch.setattr(e.module, "_fallback", boom)
    assert await e.module.search("x") == UNAVAILABLE


# ---------- tool ----------


async def test_tool(hass: HomeAssistant, env) -> None:
    from homeassistant.helpers import llm

    e = await env(replies=["Hit."])
    config = ToolConfig(
        "search_google",
        "Web search",
        {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
        builtin="web_search",
    )
    tool = ws.WebSearchTool(e.module, config)
    assert tool.name == "search_google" and tool.description == "Web search"
    ctx = llm.LLMContext(
        platform="test", context=None, language="de", assistant=None, device_id=None
    )
    result = (await tool.async_call(hass, llm.ToolInput("search_google", {"query": "q"}), ctx)).data
    assert result == {"result": "Hit."}
    blank = (await tool.async_call(hass, llm.ToolInput("search_google", {"query": "  "}), ctx)).data
    assert blank == {"result": UNAVAILABLE}


# ---------- country ----------


async def test_tavily_country(hass: HomeAssistant) -> None:
    for country, name in (("DE", "germany"), ("AT", "austria"), ("CH", "switzerland")):
        hass.config.country = country
        assert tavily_country(hass) == name
    hass.config.country = "FR"
    assert tavily_country(hass) == "france"
    hass.config.country = "ZZ"
    assert tavily_country(hass) is None
    hass.config.country, hass.config.location_name = None, "Home"
    assert tavily_country(hass) is None


async def test_tavily_country_omitted(hass: HomeAssistant, env, aioclient_mock) -> None:
    _tavily(aioclient_mock, {"answer": "A.", "results": []})
    e = await env()
    hass.config.country = "ZZ"
    await e.module.search("x")
    assert "country" not in aioclient_mock.mock_calls[0][2]


async def test_offered_as_builtin_tool(hass: HomeAssistant) -> None:
    from homeassistant.helpers import llm

    tool = {
        "name": "search_google",
        "description": "Web search",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}},
        "builtin": "web_search",
    }
    entry = MockConfigEntry(
        domain="openvoicedisplay",
        unique_id="assistant",
        options={"web_search": True, "assistant_tools": tool_rows([tool])},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    ctx = llm.LLMContext(
        platform="t", context=None, language="de", assistant="conversation", device_id=None
    )
    api = await llm.async_get_api(hass, "openvoicedisplay", ctx)
    assert [t.name for t in api.tools if t.name not in ("alarm", "reminder")] == ["search_google"]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_fallback_limited_to_60_seconds(hass: HomeAssistant, env, freezer) -> None:
    """A fallback search that runs longer than 60 s is killed and gives the error text."""
    import asyncio

    e = await env(replies=[("error", "Quota exceeded")])

    async def slow(query, language):
        await asyncio.Event().wait()
        return "never", False

    e.module._fallback = slow
    search = asyncio.create_task(e.module.search("x"))
    for _ in range(10):
        await asyncio.sleep(0)
    assert not search.done()
    freezer.tick(timedelta(seconds=ws.FALLBACK_TIMEOUT + 1))
    async_fire_time_changed_exact(hass)
    assert await search == UNAVAILABLE


async def test_openai_without_usage(hass: HomeAssistant, env) -> None:
    e = await env(openai=FakeOpenAI("Text."), **{CONF_TAVILY_KEY: ""})
    e.openai.no_usage = True
    assert await e.module.search("x") == "Text."
    await hass.async_block_till_done()
    assert e.usage == []  # a provider without stats books nothing


async def test_without_fallback_agent(hass: HomeAssistant, env) -> None:
    e = await env(**{CONF_TAVILY_KEY: "", ws.CONF_SEARCH_FALLBACK_AGENT: ""})
    assert await e.module.search("x") == UNAVAILABLE
    assert e.openai.calls == []


# ---------- language and prompts ----------


async def test_english_texts(hass: HomeAssistant, env, aioclient_mock) -> None:
    """Results, logbook name and error texts follow the language passed in (tool: LLM context)."""
    _tavily(aioclient_mock, {"answer": "A.", "results": [{"title": "T", "content": "c"}]})
    e = await env()
    assert await e.module.search("x", language="en") == "Short answer: A.\n- T: c"
    assert await e.module.search("  ", language="en") == "Error: search currently unavailable."
    await hass.async_block_till_done()
    assert e.logbook[-1]["name"] == "Web search"
    quiet = await env(**{CONF_TAVILY_KEY: ""})
    quiet.openai.fail = TimeoutError("slow")
    assert await quiet.module.search("x", language="en") == "Error: search currently unavailable."


async def test_tool_passes_language(hass: HomeAssistant, env) -> None:
    from homeassistant.helpers import llm

    e = await env()
    config = ToolConfig("search_google", "d", {"type": "object"}, builtin="web_search")
    tool = ws.WebSearchTool(e.module, config)
    ctx = llm.LLMContext(platform="t", context=None, language="en", assistant=None, device_id=None)
    result = (await tool.async_call(hass, llm.ToolInput("search_google", {"query": " "}), ctx)).data
    assert result == {"result": "Error: search currently unavailable."}


async def test_instruction_takes_language_currency_and_units_from_home_assistant(
    hass: HomeAssistant, env
) -> None:
    hass.config.currency = "CHF"
    hass.config.country = "CH"
    hass.config.units = US_CUSTOMARY_SYSTEM
    e = await env()
    english = e.module._instruction("en")
    assert "in en" in english and "Prices in CHF, units: mi, lb, °F" in english
    assert "Prefer sources relevant to CH." in english
    german = e.module._instruction("de")
    assert "auf de" in german and "Preise in CHF, Einheiten: mi, lb, °F" in german  # german-ok
    assert "{" not in english + german
    hass.config.country = None
    assert "Prefer sources" not in e.module._instruction("en")


async def test_own_instruction_may_hold_braces(hass: HomeAssistant, env) -> None:
    e = await env(**{CONF_PROMPTS: {"web_search_instruction": "Use {json} in {currency}."}})
    assert "Use {json} in " + hass.config.currency + "." in e.module._instruction("en")
