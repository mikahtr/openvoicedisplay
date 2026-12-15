"""Turns the main agent's conversations into openvoicedisplay_answer / openvoicedisplay_usage
events (the answer event carries ids and tool names only; the text goes through SIGNAL_ANSWER).

HA 2026.9 notifies chat-log subscribers about the user text and tool results, but not about
the agent's own messages. So the watcher remembers the conversation trace when the user
text arrives and waits until HA has stored the turn's result in that trace (set right after
the agent returns, before TTS finishes). Then the complete chat log is read: final answer,
every tool call with arguments and result, and token stats. Reading the finished log also
means a preamble before a tool call ("Moment, ich schaue nach") is never taken as the answer.
"""

import asyncio
import logging
from collections import deque
from collections.abc import Callable
from typing import Any

from homeassistant.components.conversation import trace as trace_module
from homeassistant.components.conversation.chat_log import (
    DATA_CHAT_LOGS,
    AssistantContent,
    ToolResultContent,
    UserContent,
)
from homeassistant.components.conversation.const import ChatLogEventType
from homeassistant.components.conversation.trace import (
    ConversationTraceEventType,
    async_get_traces,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send

from ..const import DOMAIN, EVENT_ANSWER, EVENT_USAGE, SIGNAL_ANSWER

_LOGGER = logging.getLogger(__name__)


def plain_tool_name(name: str) -> str:
    """HA prefixes the tools of a merged LLM API with `<api>__`; ours are matched unprefixed."""
    return name.removeprefix(f"{DOMAIN}__")


POLL_SECONDS = 0.05
TIMEOUT_SECONDS = 180


def _events(trace: Any) -> list[Any]:
    """Trace events without copying them (as_dict() deep-copies every message)."""
    return list(getattr(trace, "_events", [])) if trace is not None else []


def _data(event: Any) -> dict[str, Any]:
    return getattr(event, "data", None) or {}


def _start(trace: Any) -> dict[str, Any]:
    for event in _events(trace):
        if getattr(event, "event_type", None) == ConversationTraceEventType.ASYNC_PROCESS:
            return _data(event)
    return {}


def _newest_trace(question: str, used: deque[str]) -> Any:
    traces = async_get_traces()
    if traces and traces[-1].trace_id not in used and _start(traces[-1]).get("text") == question:
        return traces[-1]
    return None


def _finished(trace: Any) -> bool:
    return bool(getattr(trace, "_result", None)) or getattr(trace, "_error", None) is not None


def _stats(trace: Any) -> dict[str, int] | None:
    found = [
        _data(e)["stats"]
        for e in _events(trace)
        if getattr(e, "event_type", None) == ConversationTraceEventType.AGENT_DETAIL
        and _data(e).get("stats")
    ]
    if not found:
        return None
    return {
        "input_tokens": sum(int(s.get("input_tokens", 0)) for s in found),
        "output_tokens": sum(int(s.get("output_tokens", 0)) for s in found),
    }


def turn_from_log(content: list[Any], question: str) -> tuple[str | None, str | None, list[dict]]:
    """(agent_id, final answer, tool calls) of the last turn that started with `question`."""
    start = None
    for index in range(len(content) - 1, -1, -1):
        item = content[index]
        if isinstance(item, UserContent) and item.content == question:
            start = index
            break
    if start is None:
        return None, None, []
    calls: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    agent_id = answer = None
    for item in content[start + 1 :]:
        if isinstance(item, AssistantContent):
            agent_id = item.agent_id
            for tool in item.tool_calls or []:
                call = {
                    "name": plain_tool_name(tool.tool_name),
                    "args": tool.tool_args,
                    "result": None,
                }
                calls.append(call)
                by_id[tool.id] = call
            if item.content:
                answer = item.content
        elif isinstance(item, ToolResultContent) and item.tool_call_id in by_id:
            by_id[item.tool_call_id]["result"] = item.result.data
    return agent_id, answer, calls


class AnswerWatcher:
    def __init__(
        self,
        hass: HomeAssistant,
        agent_id: str,
        model: Callable[[], str | None],
        poll: float = POLL_SECONDS,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self.hass = hass
        self._agent_id = agent_id
        self._model = model
        self._poll = poll
        self._timeout = timeout
        self._tasks: set[asyncio.Task] = set()
        self._used: deque[str] = deque(maxlen=20)  # trace ids already taken by a turn

    @callback
    def async_stop(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        self._tasks.clear()

    @callback
    def on_chat_log(
        self, conversation_id: str, event_type: ChatLogEventType, data: dict[str, Any]
    ) -> None:
        # runs inside the agent's turn: it must never break the user's conversation
        try:
            if event_type == ChatLogEventType.CREATED:  # HA 2026.12+: holds the first question
                items = (data.get("chat_log") or {}).get("content") or [{}]
                content = items[-1]
            elif event_type == ChatLogEventType.CONTENT_ADDED:
                content = data.get("content") or {}
            else:
                return
            if content.get("role") != "user":
                return
            current = trace_module._current_trace.get()
            if current is not None and not _start(current):
                return  # an AI task (e.g. ai.generate), not a conversation turn
            question = content.get("content") or ""
            # a voice pipeline adds the user text before the agent's trace exists: found in _wait
            trace = _newest_trace(question, self._used)
            if trace is not None:
                self._used.append(trace.trace_id)
            task = self.hass.async_create_background_task(
                self._wait(conversation_id, question, trace), f"{DOMAIN} answer watcher"
            )
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        except Exception:
            _LOGGER.exception("%s answer watcher failed", DOMAIN)

    async def _wait(self, conversation_id: str, question: str, trace: Any) -> None:
        waited = 0.0
        while trace is None:
            if waited >= self._timeout:
                return
            await asyncio.sleep(self._poll)
            waited += self._poll
            if (trace := _newest_trace(question, self._used)) is not None:
                self._used.append(trace.trace_id)
        while not _finished(trace):
            if waited >= self._timeout:
                return
            await asyncio.sleep(self._poll)
            waited += self._poll
        try:
            self._report(conversation_id, question, trace)
        except Exception:
            _LOGGER.exception("%s answer watcher failed", DOMAIN)

    def _report(self, conversation_id: str, question: str, trace: Any) -> None:
        chat_log = (self.hass.data.get(DATA_CHAT_LOGS) or {}).get(conversation_id)
        if chat_log is None:
            return
        agent_id, answer, calls = turn_from_log(chat_log.content, question)
        if agent_id != self._agent_id or not answer:
            return
        ids = {
            "agent_id": agent_id,
            "conversation_id": conversation_id,
            "device_id": _start(trace).get("device_id"),
        }
        # the full turn only for our own listeners: bus events end up in the recorder database
        async_dispatcher_send(
            self.hass,
            SIGNAL_ANSWER,
            {**ids, "question": question, "answer": answer, "tool_calls": calls},
        )
        self.hass.bus.async_fire(EVENT_ANSWER, {**ids, "tools": [c["name"] for c in calls]})
        if stats := _stats(trace):
            self.hass.bus.async_fire(
                EVENT_USAGE,
                {
                    "agent_id": agent_id,
                    "conversation_id": conversation_id,
                    "model": self._model(),
                    **stats,
                },
            )
