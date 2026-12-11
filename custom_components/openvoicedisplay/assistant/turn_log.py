"""Turn log: one record per voice turn, to measure speed, follow-up questions and failures.

Built only from what already exists: the satellite events (listening → responding → finished /
dropped / unavailable), HA's pipeline run of the turn (recognised text, answer, error code, local or
agent, follow-up flag, stage times; assist_pipeline keeps the last runs per pipeline for its debug
view), the answer watcher's tool calls and the command history (which entities really changed).
No audio; kept in .storage for KEEP_DAYS, at most KEEP_TURNS turns; administrators read it
through a service.
"""

import logging
import math
import statistics
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    HomeAssistant,
    callback,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from ..const import DOMAIN, EVENT_SATELLITE, SIGNAL_ANSWER
from ..data import assistant_data
from ..store import LockedStore, VersionedStore
from .pipeline_runs import pipeline_runs

_LOGGER = logging.getLogger(__name__)

STORE_KEY = f"{DOMAIN}.turn_log"
KEEP_DAYS = 14
KEEP_TURNS = 2000
RUN_SLACK = timedelta(seconds=2)  # a run starts just before its satellite shows "listening"
RUN_WINDOW = timedelta(seconds=30)  # an older run belongs to an earlier turn


@dataclass
class Opened:
    """A turn from its wake word until the satellite is done."""

    device_id: str
    listening: datetime
    responding: datetime | None = None
    tools: list[dict[str, Any]] = field(default_factory=list)
    speech: dict[str, Any] | None = None  # the STT entity's report (end_of_turn.Endpointer.report)


def tool_failed(result: Any) -> bool:
    """The tool's own result reports a failure."""
    if not isinstance(result, dict):
        return False
    return bool(
        result.get("error")
        or result.get("response_type") == "error"
        or result.get("success") is False
        or (result.get("data") or {}).get("failed")
    )


READ_ONLY = ("HassGet", "HassTimerStatus")  # HA intents that only read


def is_control(tools: list[dict[str, Any]], response: dict[str, Any]) -> bool:
    """The turn tried to change a device (an HA intent tool, or a local intent with targets)."""
    if any(t["name"].startswith("Hass") and not t["name"].startswith(READ_ONLY) for t in tools):
        return True
    return bool((response.get("data") or {}).get("success"))


def _ms(start: datetime | None, end: datetime | None) -> int | None:
    return None if start is None or end is None else round((end - start).total_seconds() * 1000)


def _events(run: list[Any] | None) -> dict[str, Any]:
    """The run's events by type (the first of each); event types are strings."""
    found: dict[str, Any] = {}
    for event in run or []:
        found.setdefault(str(event.type), event)
    return found


def _at(event: Any) -> datetime | None:
    return dt_util.parse_datetime(event.timestamp) if event is not None else None


def build_turn(
    opened: Opened,
    closed_at: datetime,
    run: list[Any] | None,
    tools: list[dict[str, Any]],
    changed: list[str],
    dropped: bool,
) -> dict[str, Any]:
    """The stored record of one turn; `run` is the pipeline run's event list (None: not found)."""
    events = _events(run)
    data = {kind: event.data or {} for kind, event in events.items()}
    intent = data.get("intent-end", {})
    result = intent.get("intent_output") or {}
    response = result.get("response") or {}
    error_code = data.get("error", {}).get("code")
    if response.get("response_type") == "error":
        error_code = (response.get("data") or {}).get("code")
    if run is None:
        outcome = "dropped" if dropped else "unknown"
    elif "stt-end" not in events:
        outcome = "no_text"
    elif error_code:
        outcome = "error"
    else:
        outcome = "ok"
    return {
        "time": opened.listening.isoformat(),
        "device_id": opened.device_id,
        "text": (data.get("stt-end", {}).get("stt_output") or {}).get("text"),
        "answer": ((response.get("speech") or {}).get("plain") or {}).get("speech"),
        "agent": "local"
        if intent.get("processed_locally")
        else data.get("intent-start", {}).get("engine"),
        "response_type": response.get("response_type"),
        "error_code": error_code,
        "follow_up": bool(result.get("continue_conversation")),
        "tools": tools,
        "control": bool(changed) or is_control(tools, response),  # own script tools change too
        "changed": changed,
        "ms": {
            "stt": _ms(_at(events.get("stt-start")), _at(events.get("stt-end"))),
            "think": _ms(_at(events.get("intent-start")), _at(events.get("intent-end"))),
            "to_answer": _ms(opened.listening, opened.responding),
            "speak": _ms(opened.responding, closed_at),
        },
        "outcome": outcome,
        "speech": opened.speech,
    }


def summarize(turns: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts and answer times over the turns (the baseline for the reliability targets)."""

    def count(test) -> int:
        return sum(1 for t in turns if test(t))

    times = sorted(t["ms"]["to_answer"] for t in turns if t["ms"].get("to_answer") is not None)
    return {
        "turns": len(turns),
        "dropped": count(lambda t: t["outcome"] == "dropped"),
        "no_text": count(lambda t: t["outcome"] == "no_text"),
        "errors": count(lambda t: t["outcome"] == "error"),
        "follow_ups": count(lambda t: t["follow_up"]),
        "tool_failures": count(lambda t: any(tool["failed"] for tool in t["tools"])),
        "no_change_controls": count(lambda t: t["control"] and not t["changed"]),
        "to_answer_ms": {
            "median": round(statistics.median(times)),
            "p90": times[math.ceil(0.9 * len(times)) - 1],  # nearest rank
        }
        if times
        else None,
    }


class TurnLog:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store = LockedStore(hass, 1, STORE_KEY, {"turns": []})
        self._open: dict[str, Opened] = {}
        self._used: deque[str] = deque(maxlen=50)  # pipeline run ids already taken by a turn

    async def async_load(self) -> None:
        await self._store.load()
        await self._append(None)  # prune what grew old while the log was not running

    def start(self) -> CALLBACK_TYPE:
        unsubs = [
            self.hass.bus.async_listen(EVENT_SATELLITE, self._on_satellite),
            async_dispatcher_connect(self.hass, SIGNAL_ANSWER, self._on_answer),
        ]

        @callback
        def stop() -> None:
            for unsub in unsubs:
                unsub()

        return stop

    def turns(self, days: int) -> list[dict[str, Any]]:
        """Turns of the last `days` days, newest first."""
        cutoff = dt_util.utcnow() - timedelta(days=days)
        return [t for t in reversed(self._store.data["turns"]) if _time(t) >= cutoff]

    @callback
    def _on_satellite(self, event: Event) -> None:
        # runs beside the user's conversation: it must never break it
        try:
            device, kind, now = event.data["device_id"], event.data["kind"], event.time_fired
            opened = self._open.get(device)
            if kind == "listening":
                if opened is not None:  # listening again without going idle (a follow-up)
                    self._close(opened, now, dropped=False)
                self._open[device] = Opened(device, now)
            elif opened is None:
                return  # e.g. an announcement
            elif kind == "responding":
                opened.responding = now
            elif kind in ("finished", "dropped", "unavailable"):
                self._close(opened, now, dropped=kind != "finished")
        except Exception:
            _LOGGER.exception("%s turn log failed", DOMAIN)

    @callback
    def _on_answer(self, data: dict[str, Any]) -> None:
        try:
            if (opened := self._open.get(data.get("device_id") or "")) is None:
                return
            opened.tools += [
                {"name": call["name"], "failed": tool_failed(call.get("result"))}
                for call in data.get("tool_calls") or []
            ]
        except Exception:
            _LOGGER.exception("%s turn log failed", DOMAIN)

    @callback
    def speech(self, device_id: str, report: dict[str, Any]) -> None:
        """The STT entity's report of the open turn's command."""
        if (opened := self._open.get(device_id)) is not None:
            opened.speech = report

    def _close(self, opened: Opened, now: datetime, dropped: bool) -> None:
        self._open.pop(opened.device_id, None)
        run = self._run(opened)
        history = data.command_history if (data := assistant_data(self.hass)) else None
        changed = history.changed(opened.device_id, opened.listening) if history else []
        turn = build_turn(opened, now, run, opened.tools, changed, dropped)
        self.hass.async_create_task(self._append(turn), f"{DOMAIN} turn log")

    def _run(self, opened: Opened) -> list[Any] | None:
        """Events of the newest unused pipeline run of the device's satellites that started by
        the wake word (assist_pipeline keeps the last runs per pipeline for its debug view)."""
        registry = er.async_get(self.hass)
        satellites = {
            e.entity_id
            for e in er.async_entries_for_device(registry, opened.device_id)
            if e.domain == "assist_satellite"
        }
        latest = opened.listening + RUN_SLACK
        best: tuple[datetime, str, list[Any]] | None = None
        pipelines = pipeline_runs(self.hass)
        for runs in pipelines.values():
            for run_id, debug in runs.items():
                started = dt_util.parse_datetime(debug.timestamp)
                if run_id in self._used or started is None or not debug.events:
                    continue
                if not opened.listening - RUN_WINDOW <= started <= latest:
                    continue
                if (debug.events[0].data or {}).get("satellite_id") not in satellites:
                    continue
                if best is None or started > best[0]:
                    best = (started, run_id, list(debug.events))
        if best is None:
            return None
        self._used.append(best[1])
        return best[2]

    async def _append(self, turn: dict[str, Any] | None) -> None:
        """Add a turn (None: only prune) and drop turns past KEEP_DAYS or KEEP_TURNS."""
        cutoff = dt_util.utcnow() - timedelta(days=KEEP_DAYS)
        async with self._store.locked() as data:
            kept = [t for t in data["turns"] if _time(t) >= cutoff] + ([turn] if turn else [])
            data["turns"] = kept[-KEEP_TURNS:]


def _time(turn: dict[str, Any]) -> datetime:
    return dt_util.parse_datetime(turn["time"]) or dt_util.utc_from_timestamp(0)


SERVICE = "turn_log"
SCHEMA = vol.Schema(
    {vol.Optional("days", default=7): vol.All(int, vol.Range(min=1, max=KEEP_DAYS))}
)


async def async_setup_turn_log(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Start the log with the assistant entry (the service: services.py)."""
    log = TurnLog(hass)
    await log.async_load()
    entry.runtime_data.turn_log = log
    entry.async_on_unload(log.start())


async def async_remove(hass: HomeAssistant) -> None:
    """The assistant entry is removed: its transcripts go with it."""
    await VersionedStore(hass, 1, STORE_KEY).async_remove()
