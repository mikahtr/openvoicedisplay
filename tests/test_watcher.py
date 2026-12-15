"""Answer and usage events, against HA's real chat log and trace machinery."""

import asyncio
import dataclasses
from types import SimpleNamespace

import pytest
from homeassistant.components.conversation import ConversationInput
from homeassistant.components.conversation.chat_log import (
    AssistantContent,
    ToolResultContent,
    UserContent,
    async_get_chat_log,
)
from homeassistant.components.conversation.trace import (
    ConversationTraceEvent,
    ConversationTraceEventType,
    async_conversation_trace,
)
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import chat_session, llm
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events

from custom_components.openvoicedisplay.assistant.watcher import AnswerWatcher
from custom_components.openvoicedisplay.const import SIGNAL_ANSWER

AGENT = "conversation.openai_conversation"


def capture_answers(hass: HomeAssistant) -> list[SimpleNamespace]:
    """The full answers internal listeners get through the signal."""
    found: list[SimpleNamespace] = []
    async_dispatcher_connect(
        hass, SIGNAL_ANSWER, lambda data: found.append(SimpleNamespace(data=data))
    )
    return found


@pytest.fixture
def watcher(hass: HomeAssistant):
    from homeassistant.components.conversation.chat_log import async_subscribe_chat_logs

    w = AnswerWatcher(hass, AGENT, model=lambda: "gpt-4.1-mini", poll=0.01, timeout=2)
    unsub = async_subscribe_chat_logs(hass, w.on_chat_log)
    yield w
    unsub()
    w.async_stop()


async def turn(
    hass, text, items, stats=(), agent=AGENT, device="dev1", conversation_id=None, pipeline=False
):
    """One conversation turn the way HA runs it: trace → chat log → result. A voice pipeline
    opens the chat log (adding the user text) before the agent's trace exists."""
    user_input = ConversationInput(
        text=text,
        context=Context(),
        conversation_id=conversation_id,
        device_id=device,
        satellite_id=None,
        language="de",
        agent_id=agent,
    )

    def traced(chat_log, conversation):
        with async_conversation_trace() as trace:
            trace.add_event(
                ConversationTraceEvent(
                    ConversationTraceEventType.ASYNC_PROCESS, dataclasses.asdict(user_input)
                )
            )
            for item in items:
                chat_log.content.append(item)
            for s in stats:
                chat_log.async_trace({"stats": s})
            trace.set_result(response={"speech": "x"}, conversation_id=conversation)

    with chat_session.async_get_chat_session(hass, conversation_id) as session:
        if pipeline:
            with async_get_chat_log(hass, session, user_input) as chat_log:
                await asyncio.sleep(0.05)  # the pipeline tries local intents first
                traced(chat_log, session.conversation_id)
        else:
            with async_conversation_trace() as outer:
                outer.add_event(
                    ConversationTraceEvent(
                        ConversationTraceEventType.ASYNC_PROCESS, dataclasses.asdict(user_input)
                    )
                )
                with async_get_chat_log(hass, session, user_input) as chat_log:
                    for item in items:
                        chat_log.content.append(item)
                    for s in stats:
                        chat_log.async_trace({"stats": s})
                outer.set_result(response={"speech": "x"}, conversation_id=session.conversation_id)
        conversation = session.conversation_id
    await hass.async_block_till_done(wait_background_tasks=True)
    return conversation


def tool(name, args, call_id):
    return llm.ToolInput(tool_name=name, tool_args=args, id=call_id)


async def test_simple_answer(hass, watcher) -> None:
    events = capture_answers(hass)
    await turn(hass, "What time is it?", [AssistantContent(agent_id=AGENT, content="Twelve.")])
    assert len(events) == 1
    assert events[0].data["answer"] == "Twelve."
    assert events[0].data["question"] == "What time is it?"
    assert events[0].data["device_id"] == "dev1"
    assert events[0].data["tool_calls"] == []


async def test_preamble_and_tool_rounds(hass, watcher) -> None:
    events = capture_answers(hass)
    await turn(
        hass,
        "Weather and search?",
        [
            AssistantContent(agent_id=AGENT, content="One moment, checking."),
            AssistantContent(
                agent_id=AGENT, tool_calls=[tool("get_data", {"type": "forecast"}, "1")]
            ),
            ToolResultContent(
                agent_id=AGENT,
                tool_call_id="1",
                tool_name="get_data",
                result=llm.ToolResult({"t": 12}),
            ),
            AssistantContent(agent_id=AGENT, tool_calls=[tool("search_google", {"q": "x"}, "2")]),
            ToolResultContent(
                agent_id=AGENT,
                tool_call_id="2",
                tool_name="search_google",
                result=llm.ToolResult({"r": "y"}),
            ),
            AssistantContent(agent_id=AGENT, content="Tomorrow 12 degrees."),
        ],
    )
    assert [e.data["answer"] for e in events] == ["Tomorrow 12 degrees."]
    assert events[0].data["tool_calls"] == [
        {"name": "get_data", "args": {"type": "forecast"}, "result": {"t": 12}},
        {"name": "search_google", "args": {"q": "x"}, "result": {"r": "y"}},
    ]


async def test_prefix_of_a_merged_api_is_dropped_from_our_tool_names(hass, watcher) -> None:
    """HA names the tools of a merged API `<api>__<tool>`; the modules match the plain names."""
    events = capture_answers(hass)
    await turn(
        hass,
        "Forget the game",
        [
            AssistantContent(
                agent_id=AGENT,
                tool_calls=[tool("openvoicedisplay__memory", {"action": "forget"}, "1")],
            ),
            ToolResultContent(
                agent_id=AGENT,
                tool_call_id="1",
                tool_name="openvoicedisplay__memory",
                result=llm.ToolResult({"r": "ok"}),
            ),
            AssistantContent(
                agent_id=AGENT, tool_calls=[tool("assist__HassTurnOn", {"name": "lamp"}, "2")]
            ),
            AssistantContent(agent_id=AGENT, content="Done, forgotten and the lamp is on."),
        ],
    )
    names = [c["name"] for c in events[0].data["tool_calls"]]
    assert names == ["memory", "assist__HassTurnOn"]


async def test_other_agent_ignored(hass, watcher) -> None:
    events = capture_answers(hass)
    await turn(
        hass,
        "Search please",
        [AssistantContent(agent_id="conversation.google", content="Result")],
        agent="conversation.google",
    )
    assert events == []


async def test_usage_event(hass, watcher) -> None:
    usage = async_capture_events(hass, "openvoicedisplay_usage")
    await turn(
        hass,
        "With tokens",
        [AssistantContent(agent_id=AGENT, content="Ja.")],
        stats=[
            {"input_tokens": 100, "output_tokens": 5},
            {"input_tokens": 120, "output_tokens": 20},
        ],
    )
    assert usage[0].data == {
        "agent_id": AGENT,
        "conversation_id": usage[0].data["conversation_id"],
        "model": "gpt-4.1-mini",
        "input_tokens": 220,
        "output_tokens": 25,
    }


async def test_no_stats_no_usage(hass, watcher) -> None:
    usage = async_capture_events(hass, "openvoicedisplay_usage")
    await turn(hass, "Without tokens", [AssistantContent(agent_id=AGENT, content="Ja.")])
    assert usage == []


async def test_follow_up_in_same_conversation(hass, watcher) -> None:
    events = capture_answers(hass)
    conv = await turn(
        hass, "Weather tomorrow?", [AssistantContent(agent_id=AGENT, content="Sunny.")]
    )
    await turn(
        hass,
        "And the day after?",
        [AssistantContent(agent_id=AGENT, content="Regen.")],
        conversation_id=conv,
    )
    assert [e.data["answer"] for e in events] == ["Sunny.", "Regen."]
    assert events[1].data["question"] == "And the day after?"


async def test_wired_by_assistant_entry(hass) -> None:
    events = capture_answers(hass)
    entry = MockConfigEntry(
        domain="openvoicedisplay", unique_id="assistant", options={"main_agent": AGENT}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await turn(hass, "Verdrahtet?", [AssistantContent(agent_id=AGENT, content="Ja.")])
    assert [e.data["answer"] for e in events] == ["Ja."]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await turn(hass, "Still there?", [AssistantContent(agent_id=AGENT, content="No.")])
    assert len(events) == 1


async def test_voice_pipeline_turn(hass, watcher) -> None:
    """The pipeline adds the user text before the agent's trace exists; the same question asked
    again in the same conversation must report the new answer, not the old one."""
    events = capture_answers(hass)
    conv = await turn(
        hass,
        "Wer war Newton?",
        [AssistantContent(agent_id=AGENT, content="Ein Physiker.")],
        pipeline=True,
    )
    await turn(
        hass,
        "Wer war Newton?",
        [AssistantContent(agent_id=AGENT, content="Ein Mathematiker.")],
        conversation_id=conv,
        pipeline=True,
    )
    assert [e.data["answer"] for e in events] == ["Ein Physiker.", "Ein Mathematiker."]
    assert events[0].data["device_id"] == "dev1"


async def test_ai_task_chat_log_is_ignored(hass: HomeAssistant, watcher):
    """A chat log written inside a trace without a conversation start (ai.generate) is no turn."""
    with (
        async_conversation_trace(),
        chat_session.async_get_chat_session(hass) as session,
        async_get_chat_log(hass, session) as chat_log,
    ):
        chat_log.async_add_user_content(UserContent("task"))
    assert not watcher._tasks


def test_log_without_the_question_has_no_turn() -> None:
    from custom_components.openvoicedisplay.assistant.watcher import turn_from_log

    log = [UserContent("something else"), AssistantContent(agent_id=AGENT, content="Hi.")]
    assert turn_from_log(log, "What time is it?") == (None, None, [])


async def test_broken_chat_log_event_never_breaks_the_conversation(hass, watcher, caplog) -> None:
    from homeassistant.components.conversation.const import ChatLogEventType

    watcher.on_chat_log("c1", ChatLogEventType.CONTENT_ADDED, {"content": "not a dict"})
    assert "answer watcher failed" in caplog.text
    assert not watcher._tasks


async def test_turn_that_never_gets_a_trace_is_given_up(hass, watcher, caplog) -> None:
    """Pipeline text without any agent trace (e.g. a local intent): no event, no leftover task."""
    watcher._timeout = 0.1
    events = capture_answers(hass)
    with chat_session.async_get_chat_session(hass) as session:
        user_input = ConversationInput(
            "Lights on",
            Context(),
            session.conversation_id,
            None,
            None,
            "en",
            agent_id=AGENT,
        )
        with async_get_chat_log(hass, session, user_input):
            assert watcher._tasks
            await asyncio.sleep(0.3)
            assert not watcher._tasks
    assert events == []


async def test_turn_that_never_finishes_is_given_up(hass, watcher) -> None:
    watcher._timeout = 0.1
    events = capture_answers(hass)
    with async_conversation_trace() as trace, chat_session.async_get_chat_session(hass) as session:
        user_input = ConversationInput(
            "Hang", Context(), session.conversation_id, "dev1", None, "en", agent_id=AGENT
        )
        trace.add_event(
            ConversationTraceEvent(
                ConversationTraceEventType.ASYNC_PROCESS, dataclasses.asdict(user_input)
            )
        )
        with async_get_chat_log(hass, session, user_input) as chat_log:
            chat_log.content.append(AssistantContent(agent_id=AGENT, content="Too late."))
            assert watcher._tasks
            await asyncio.sleep(0.3)
            assert not watcher._tasks
    assert events == []


async def test_stopping_cancels_waiting_turns(hass, watcher) -> None:
    events = capture_answers(hass)
    with async_conversation_trace() as trace, chat_session.async_get_chat_session(hass) as session:
        user_input = ConversationInput(
            "Hang", Context(), session.conversation_id, "dev1", None, "en", agent_id=AGENT
        )
        trace.add_event(
            ConversationTraceEvent(
                ConversationTraceEventType.ASYNC_PROCESS, dataclasses.asdict(user_input)
            )
        )
        with async_get_chat_log(hass, session, user_input) as chat_log:
            chat_log.content.append(AssistantContent(agent_id=AGENT, content="Late."))
            (task,) = watcher._tasks
            watcher.async_stop()
            assert not watcher._tasks
            trace.set_result(response={"speech": "x"}, conversation_id=session.conversation_id)
            await asyncio.sleep(0.1)
    assert task.cancelled()
    assert events == []


async def test_turn_whose_chat_log_is_gone_reports_nothing(hass, watcher) -> None:
    from homeassistant.components.conversation.chat_log import DATA_CHAT_LOGS

    events = capture_answers(hass)
    with async_conversation_trace() as trace, chat_session.async_get_chat_session(hass) as session:
        user_input = ConversationInput(
            "Gone", Context(), session.conversation_id, "dev1", None, "en", agent_id=AGENT
        )
        trace.add_event(
            ConversationTraceEvent(
                ConversationTraceEventType.ASYNC_PROCESS, dataclasses.asdict(user_input)
            )
        )
        with async_get_chat_log(hass, session, user_input) as chat_log:
            chat_log.content.append(AssistantContent(agent_id=AGENT, content="Hi."))
            hass.data[DATA_CHAT_LOGS].clear()
            trace.set_result(response={"speech": "x"}, conversation_id=session.conversation_id)
            await hass.async_block_till_done(wait_background_tasks=True)
    assert events == []


async def test_failing_report_is_logged_not_raised(hass, watcher, caplog, monkeypatch) -> None:
    from custom_components.openvoicedisplay.assistant import watcher as module

    def boom(content, question):
        raise ValueError("bad log")

    monkeypatch.setattr(module, "turn_from_log", boom)
    events = capture_answers(hass)
    await turn(hass, "Hello?", [AssistantContent(agent_id=AGENT, content="Hi.")])
    assert events == []
    assert "answer watcher failed" in caplog.text


async def test_bus_event_carries_no_private_text_but_the_signal_does(hass, watcher) -> None:
    events = async_capture_events(hass, "openvoicedisplay_answer")
    signals = []
    async_dispatcher_connect(hass, SIGNAL_ANSWER, signals.append)
    await turn(
        hass,
        "Secret question?",
        [
            AssistantContent(agent_id=AGENT, tool_calls=[tool("get_data", {"q": "secret"}, "1")]),
            ToolResultContent(
                agent_id=AGENT,
                tool_call_id="1",
                tool_name="get_data",
                result=llm.ToolResult({"r": "secret"}),
            ),
            AssistantContent(agent_id=AGENT, content="Secret answer."),
        ],
    )
    assert signals[0]["question"] == "Secret question?"
    assert signals[0]["answer"] == "Secret answer."
    assert signals[0]["tool_calls"][0]["args"] == {"q": "secret"}
    data = events[0].data
    assert set(data) == {"agent_id", "conversation_id", "device_id", "tools"}
    assert data["tools"] == ["get_data"]
    assert "secret" not in str(data).lower()


async def test_first_question_of_a_new_conversation_inside_the_created_event(hass, watcher) -> None:
    """From HA 2026.12 a new chat log holds the first question when CREATED fires and no
    CONTENT_ADDED follows for it; before, CREATED came empty and CONTENT_ADDED carried it."""
    from homeassistant.components.conversation.const import ChatLogEventType

    watcher.on_chat_log("c1", ChatLogEventType.CREATED, {"chat_log": {"content": []}})
    assert not watcher._tasks
    question = {"role": "user", "content": "How tall is the Eiffel Tower?"}
    watcher.on_chat_log("c1", ChatLogEventType.CREATED, {"chat_log": {"content": [question]}})
    assert len(watcher._tasks) == 1
