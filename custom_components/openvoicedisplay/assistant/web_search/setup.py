"""Builtin tool web search: the search agent (any conversation entity that searches, e.g. Gemini
with Google search; second try on overload), otherwise Tavily, otherwise the
fallback search agent (e.g. an OpenAI conversation entity with web search) with a daily limit.
Usage of both agents is booked from their traces. Every search
leaves a logbook entry naming the source."""

import asyncio
import logging
import re
from asyncio import sleep
from typing import Any

import probatio as vol
from homeassistant.components import conversation
from homeassistant.components.logbook import async_log_entry
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import intent, llm
from homeassistant.util import dt as dt_util

from ... import resources, settings
from ...ai.provider import book_trace, find_trace
from ...const import (
    CONF_PRICE_WEB_SEARCH,
    CONF_PROMPTS,
    CONF_SEARCH_AGENT,
    CONF_SEARCH_CITY,
    CONF_TAVILY_KEY,
    DOMAIN,
)
from ...external.tavily import tavily_search
from ...prompts import prompt, with_notes
from ...store import VersionedStore
from ...texts import text
from ..builtin_tools import TEXT, object_schema
from ..llm_api import RawJsonSchema
from ..modules import BuiltinTool
from ..tools import ToolConfig
from ..util import paused
from .const import CONF_SEARCH_FALLBACK_AGENT, CONF_SEARCH_LIMIT, CONF_SEARCH_NOTES
from .logic import TAVILY_RESULTS, clean_openai, tavily_text

_LOGGER = logging.getLogger(__name__)
RETRY_DELAY = 2
FALLBACK_TIMEOUT = 60  # seconds the fallback search may run
OVERLOADED = re.compile(r"UNAVAILABLE|503|overloaded", re.I)


def current_date(language: str | None) -> str:
    return prompt(language, "web_search_date").format(date=f"{dt_util.now():%Y-%m-%d}")


TOOL = BuiltinTool("web_search", object_schema({"query": TEXT}, ["query"]))


class WebSearch:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store = VersionedStore(hass, 1, f"{DOMAIN}.web_search")
        self._counts: dict[str, int] = {}  # local day → fallback searches

    async def async_setup(self) -> None:
        self._counts = await self._store.async_load() or {}

    async def search(
        self, query: str, context: Context | None = None, language: str | None = None
    ) -> str:
        """Blank query → error text (an empty string is not searched)."""
        language = language or self.hass.config.language
        query = query.strip()
        if not query:
            return text(language, "web_search.error_unavailable")
        agent = settings.get(self.hass, self.entry.options, CONF_SEARCH_AGENT)
        question = prompt(language, "web_search_query").format(
            date=current_date(language), query=query
        )
        if agent and (answer := await self._ask(agent, question, context)):
            state = self.hass.states.get(agent)
            self._log(state.name if state else agent, context, language)
            return answer
        try:
            async with asyncio.timeout(FALLBACK_TIMEOUT):
                result, from_tavily = await self._fallback(query, language)
        except Exception as err:
            _LOGGER.warning("Web search failed: %s", err)
            result, from_tavily = text(language, "web_search.error_unavailable"), False
        source = "Tavily" if from_tavily else text(language, "web_search.source_openai_error")
        self._log(source, context, language)
        return result

    def _log(self, message: str, context: Context | None, language: str | None) -> None:
        name = text(language, "web_search.logbook_name")
        async_log_entry(self.hass, name, message, context=context)

    async def _ask(
        self,
        agent: str,
        question: str,
        context: Context | None,
        extra_prompt: str | None = None,
        **usage: Any,
    ) -> str | None:
        """Speech of the agent, None on error/empty. Second try only on overload."""
        for attempt in range(2):
            try:
                result = await conversation.async_converse(
                    self.hass,
                    question,
                    None,
                    context or Context(),
                    self.hass.config.language,
                    agent,
                    extra_system_prompt=extra_prompt,
                )
                if trace := find_trace(question, agent):
                    book_trace(self.hass, "web_search", agent, trace, **usage)
                response = result.response
                speech = str(response.speech.get("plain", {}).get("speech") or "")
                error = response.response_type == intent.IntentResponseType.ERROR
            except Exception:  # continue_on_error in the script: never retried
                _LOGGER.warning("Web search agent failed", exc_info=True)
                speech, error = "exception", True
            if not error and speech.strip():
                return speech
            if attempt or not error or not OVERLOADED.search(speech):
                break
            await sleep(RETRY_DELAY)
        _LOGGER.debug("Search agent gave no answer: %s", speech)
        return None

    async def _fallback(self, query: str, language: str | None) -> tuple[str, bool]:
        """(result, True if it came from Tavily)."""
        if key := settings.get(self.hass, self.entry.options, CONF_TAVILY_KEY):
            try:
                return await self._tavily(key, query, language), True
            except Exception as err:  # quota, network, key → OpenAI
                _LOGGER.debug("Tavily: %s", err)
        agent = settings.get(self.hass, self.entry.options, CONF_SEARCH_FALLBACK_AGENT)
        if not agent:
            return text(language, "web_search.error_unavailable"), False
        if paused(self.hass, self.entry) or not await self._count():
            return text(language, "web_search.limit"), False
        answer = await self._ask(
            agent,
            query,
            None,
            self._instruction(language),
            extra_usd=settings.get(self.hass, self.entry.options, CONF_PRICE_WEB_SEARCH),
        )
        if answer is None:
            return text(language, "web_search.error_unavailable"), False
        return clean_openai(answer, language), False

    async def _tavily(self, key: str, query: str, language: str | None) -> str:
        body: dict[str, Any] = {
            "query": query,
            "search_depth": "basic",
            "include_answer": "basic",
            "max_results": TAVILY_RESULTS,
        }
        r: dict[str, Any] = {}
        for _ in range(2):
            r = await tavily_search(self.hass, key, body, 15)
            if r.get("answer") or r.get("results"):
                break
        return tavily_text(r, language)

    async def _count(self) -> bool:
        """Count one OpenAI search for today; False when the daily limit is reached."""
        today = dt_util.now().date().isoformat()
        count = self._counts.get(today, 0)
        if count >= settings.get(self.hass, self.entry.options, CONF_SEARCH_LIMIT):
            return False
        self._counts = {today: count + 1}
        await self._store.async_save(self._counts)
        return True

    def _instruction(self, language: str | None) -> str:
        """Extra system prompt of the fallback agent: date, place, region, instruction (filled with
        the language, currency and units of Home Assistant), own notes."""
        config = self.hass.config
        city = settings.get(self.hass, self.entry.options, CONF_SEARCH_CITY)
        instruction = prompt(
            language, "web_search_instruction", self.entry.options.get(CONF_PROMPTS)
        )
        fill = {
            "language": resources.normalize(language) or config.language,
            "currency": config.currency,
            "units": ", ".join(
                (config.units.length_unit, config.units.mass_unit, config.units.temperature_unit)
            ),
        }
        for key, value in fill.items():  # replace, not format: an own text may hold braces
            instruction = instruction.replace("{" + key + "}", value)
        return with_notes(
            " ".join(
                part
                for part in (
                    current_date(language),
                    text(language, "web_search.place", city=city) if city else "",
                    prompt(language, "web_search_region").format(country=config.country)
                    if config.country
                    else "",
                    instruction,
                )
                if part
            ),
            self.entry.options.get(CONF_SEARCH_NOTES),
        )


class WebSearchTool(llm.Tool):
    integration = DOMAIN
    annotations = llm.ToolAnnotations(read_only=True, destructive=False, idempotent=True)

    def __init__(self, module: WebSearch, config: ToolConfig) -> None:
        self.name = config.name
        self.description = config.description
        self.parameters = vol.Schema(RawJsonSchema(config.parameters))
        self._module = module

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        query = str(tool_input.tool_args.get("query") or "")
        answer = await self._module.search(query, llm_context.context, llm_context.language)
        return llm.ToolResult({"result": answer})
