"""Display agent in the assistant entry: after an answer of the main agent the asking display shows
the fitting view, a pattern with data, or the text answer."""

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from ... import resources, settings
from ...ai.provider import chosen_task
from ...const import (
    CONF_ANSWER_VIEW,
    CONF_DEBUG,
    CONF_DISPLAY_VIEWS,
    CONF_MAIN_AGENT,
    CONF_PROMPTS,
    CONF_SEARCH_TOOL,
    CONF_TAVILY_KEY,
    CONF_USER_NAME,
    DOMAIN,
    SIGNAL_ANSWER,
)
from ...data import entry_for_device
from ...display.controller import DisplayController, Mode
from ...display.text import font_size
from ...services_helpers import not_available, register_service
from ..modules import running_instance
from ..tools import tool_rows, trivial_tools
from ..util import in_config_dir, is_trivial, paused
from .client import DisplayClient
from .const import (
    CONF_DISPLAY_CATALOG,
    CONF_DISPLAY_NOTES,
    CONF_DISPLAY_TASK,
    CONF_TOOL_VIEWS,
    RADAR_COVERAGE,
)
from .logic import Client, decide
from .photos import fresh_photo

_LOGGER = logging.getLogger(__name__)
EVAL_PARALLEL = 6
PROMPTS = Path(__file__).parents[2] / "prompts"
VIEWS = vol.Schema({str: str})  # agent view → openvoicedisplay view
TOOL_VIEWS = vol.Schema(
    [{vol.Required("tool"): str, vol.Required("actions"): [str], vol.Required("view"): str}]
)


def tool_views_from_entry(entry: ConfigEntry) -> list[dict[str, Any]]:
    """Rules {tool, actions, view} of the tool rows that name a view, in row order, then the
    rules for other tools (option tool_views, e.g. Home Assistant's own)."""
    rules = [
        {"tool": row["name"], "actions": row.get("view_actions") or [], "view": view}
        for row in tool_rows(entry)
        if (view := row.get("view"))
    ]
    return [*rules, *(entry.options.get(CONF_TOOL_VIEWS) or [])]


def shipped_catalog(language: str | None) -> Path:
    """prompts/<language>/display_catalog.json, falling back like the prompts do."""
    for candidate in resources.chain(language):
        if (path := PROMPTS / candidate / "display_catalog.json").is_file():
            return path
    raise FileNotFoundError("display_catalog.json")


def make_client(hass: HomeAssistant) -> Client:
    return DisplayClient(hass)


class DisplayAgent:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        o = entry.options
        try:
            self._views: dict[str, str] = VIEWS(settings.get(hass, o, CONF_DISPLAY_VIEWS))
            self._tool_views: list[dict[str, Any]] = TOOL_VIEWS(tool_views_from_entry(entry))
        except vol.Invalid as err:  # stored before validation existed: the rest keeps working
            _LOGGER.error("Display agent: invalid views in the options (%s)", err)
            self._views, self._tool_views = {}, []
        self._answer_view = settings.get(hass, o, CONF_ANSWER_VIEW)
        self._trivial_tools = trivial_tools(entry)
        self._search_tool = o.get(CONF_SEARCH_TOOL) or ""
        self._tavily_key = o.get(CONF_TAVILY_KEY) or ""
        self._task = chosen_task(o, CONF_DISPLAY_TASK)
        self._prompts = o.get(CONF_PROMPTS)
        self._notes = str(o.get(CONF_DISPLAY_NOTES) or "")
        self._name = str(settings.get(hass, o, CONF_USER_NAME)).strip() or None
        self._pending: dict[str, asyncio.Task[None]] = {}

    async def async_setup(self) -> None:
        entry, hass = self.entry, self.hass
        if agent := entry.options.get(CONF_MAIN_AGENT):

            @callback
            def main_agent(data: dict[str, Any]) -> None:
                if data.get("agent_id") == agent:
                    self._on_answer(data)

            entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_ANSWER, main_agent))

    # --- after an answer ------------------------------------------------------------------------

    @callback
    def _on_answer(self, d: dict[str, Any]) -> None:
        device_id = d.get("device_id")
        answer = str(d.get("answer") or "").strip()
        question = str(d.get("question") or "").strip()
        entry = entry_for_device(self.hass, device_id) if device_id else None
        display = entry.runtime_data.display if entry else None
        if display is None or answer in ("", "*"):
            return  # asked without a display (app, PC) or nothing to show
        if old := self._pending.pop(display.device_id, None):
            old.cancel()  # a newer answer for this display wins
        calls = d.get("tool_calls") or []
        # e.g. music: new music → music view, other actions → as is. Before the hold guard on
        # purpose: asked for music, it shows music.
        for rule in self._tool_views:
            args = [c.get("args") or {} for c in calls if c.get("name") == rule["tool"]]
            actions = [a["action"] for a in args if a.get("action")]
            if actions:
                if any(a in rule["actions"] for a in actions):
                    display.navigate(rule["view"])
                return
        if (
            is_trivial(calls, answer, self._trivial_tools)
            or paused(self.hass, self.entry)
            or not self._views  # not set up: no paid call that can only end in text
        ):
            self._text(display, question, answer)
            return
        search = [
            str((c.get("args") or {}).get("query") or "").strip()
            for c in calls
            if self._search_tool and c.get("name") == self._search_tool
        ]
        task = self.entry.async_create_background_task(
            self.hass,
            self._agent(
                display,
                display.questions,
                question,
                answer,
                search[-1] if search else "",
            ),
            f"{DOMAIN} display agent",
        )
        self._pending[display.device_id] = task
        task.add_done_callback(
            lambda t: (
                self._pending.pop(display.device_id, None)
                if self._pending.get(display.device_id) is t
                else None
            )
        )

    async def _agent(
        self, display: DisplayController, count: int, question: str, answer: str, search: str
    ) -> None:
        try:
            a = await decide(
                make_client(self.hass),
                await self._catalog(),
                question,
                answer,
                today(),
                self._task,
                self._name,
                self.hass.config.language,
                self._prompts,
                self._notes,
            )
        except Exception as err:
            _LOGGER.warning("Display agent failed: %s", err)
            a = {"view": "none"}
        photo = None
        if (  # Tavily credit only when needed
            search and self._tavily_key and a.get("view") == "pattern" and a.get("current_photo")
        ):
            try:
                photo = await fresh_photo(self.hass, self._tavily_key, search)
            except Exception as err:
                _LOGGER.debug("Photo not loaded: %s", err)
        entry = entry_for_device(self.hass, display.device_id)  # the display may have reloaded
        current = entry.runtime_data.display if entry else None
        if current is None or current.questions != (count if current is display else 0):
            return  # a new question was asked meanwhile
        display = current
        if photo and entry and (target := entry.runtime_data.photo) and target.entity_id:
            target.set_photo(photo[0], photo[1])
            a["image"], a["image_source"] = target.entity_id, photo[2]  # the card reads its picture
        view = self._views.get(a.get("view") or "none")
        if a.get("view") == "none" or not view:
            self._text(display, question, answer)
        elif display.mode is not Mode.HOLD:
            if view == self._views.get("pattern"):
                display.show(view, a)
            else:
                display.navigate(view)

    def _text(self, display: DisplayController, question: str, answer: str) -> None:
        """The text answer with its question (typed ones don't reach the STT sensor); an open web
        page or a ringing timer (mode hold) stays."""
        if display.mode is not Mode.HOLD:
            display.show(
                self._answer_view,
                {"message": answer, "font_size": font_size(answer), "question": question},
            )

    async def _catalog(self) -> dict[str, Any]:
        """The option display_catalog, empty = the shipped catalog of the display language."""
        option = self.entry.options.get(CONF_DISPLAY_CATALOG)
        path: str | None
        if option:
            path = await self.hass.async_add_executor_job(in_config_dir, self.hass, option)
        else:
            path = str(
                await self.hass.async_add_executor_job(shipped_catalog, self.hass.config.language)
            )
        if path is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="catalog_outside_config"
            )
        catalog: dict[str, Any] = await self.hass.async_add_executor_job(_read_json, path)
        if "patterns" not in catalog:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="catalog_old_format"
            )
        if not self._radar_covers_home():  # the rain radar shows nothing there: do not offer it
            views = {k: v for k, v in catalog["views"].items() if k != "radar"}
            catalog = {**catalog, "views": views}
        return catalog

    def _radar_covers_home(self) -> bool:
        c, config = RADAR_COVERAGE, self.hass.config
        return (
            c["south"] <= config.latitude <= c["north"]
            and c["west"] <= config.longitude <= c["east"]
        )

    # --- test run over a catalog of [question, answer, expected] ------------------------------

    async def async_eval(self, call: ServiceCall) -> ServiceResponse:
        if not settings.get(self.hass, self.entry.options, CONF_DEBUG):  # costs money: by hand only
            raise not_available("debug_off", service="display_eval")
        if paused(self.hass, self.entry):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="eval_paused")
        path = await self.hass.async_add_executor_job(
            in_config_dir, self.hass, call.data["catalog"]
        )
        if path is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="catalog_outside_config"
            )
        cases = await self.hass.async_add_executor_job(_read_json, path)
        catalog, client = await self._catalog(), make_client(self.hass)
        task = call.data.get("task_entity") or self._task
        limit = asyncio.Semaphore(EVAL_PARALLEL)

        async def run(case: list[str]) -> dict[str, Any]:
            async with limit:
                t = time.monotonic()
                a = await decide(
                    client,
                    catalog,
                    case[0],
                    case[1],
                    today(),
                    task,
                    self._name,
                    self.hass.config.language,
                    self._prompts,
                    self._notes,
                )
            actual = (
                a["pattern"]["type"] if a["view"] == "pattern" and a.get("pattern") else a["view"]
            )
            expected = case[2]
            return {
                "question": case[0],
                "expected": expected,
                "actual": actual,
                "ok": actual == expected,
                "seconds": round(time.monotonic() - t, 2),
                "display": a,
            }

        results = await asyncio.gather(*(run(c) for c in cases))
        return {"ok": sum(r["ok"] for r in results), "total": len(results), "results": results}


def today() -> str:
    return dt_util.now().date().isoformat()


def _read_json(path: str) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def async_register_services(hass: HomeAssistant) -> None:
    async def display_eval(call: ServiceCall) -> ServiceResponse:
        agent: DisplayAgent = running_instance(hass, "display_agent")
        return await agent.async_eval(call)

    register_service(
        hass,
        "display_eval",
        display_eval,
        vol.Schema({vol.Required("catalog"): cv.string, vol.Optional("task_entity"): cv.entity_id}),
        SupportsResponse.ONLY,
        admin=True,
    )
