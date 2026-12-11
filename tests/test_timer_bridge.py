"""OpenVoiceDisplay next to HA's own timers (intent component): handler for devices without one,
display
by polling, ringing from exact events only, stop and snooze, and no Hass* intent of ours."""

import asyncio
import re
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.components import conversation
from homeassistant.components.intent import timers as ha
from homeassistant.components.intent.const import TIMER_DATA
from homeassistant.core import Context
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import intent
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.openvoicedisplay import texts
from custom_components.openvoicedisplay.const import CONF_SATELLITE, DOMAIN, EVENT_TIMER_WARNING
from custom_components.openvoicedisplay.data import household
from custom_components.openvoicedisplay.timers import ha_handler
from custom_components.openvoicedisplay.timers.engine import ENGINE
from custom_components.openvoicedisplay.timers.ha_timers import HA_TIMERS
from custom_components.openvoicedisplay.timers.models import Kind, Status

PKG = Path(__file__).parents[1] / "custom_components" / "openvoicedisplay"


async def start_timer(hass, device_id, seconds=1, name=None, minutes=None) -> None:
    slots: dict = {}
    if seconds:
        slots["seconds"] = {"value": seconds}
    if minutes:
        slots["minutes"] = {"value": minutes}
    if name:
        slots["name"] = {"value": name}
    await intent.async_handle(hass, "test", intent.INTENT_START_TIMER, slots, device_id=device_id)


async def add_entry(hass, satellite) -> MockConfigEntry:
    await async_setup_component(hass, "homeassistant", {})
    await async_setup_component(hass, "conversation", {})
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    household(hass).warning_seconds = 0
    return entry


@contextmanager
def instant_clock():
    """HA's timers wait with `asyncio.sleep`: it returns at once for timers started inside."""
    real = asyncio.sleep

    async def fast(_seconds, *args, **kwargs):
        await real(0)

    with patch("homeassistant.components.intent.timers.asyncio.sleep", fast):
        yield


def manager(hass) -> ha.TimerManager:
    return hass.data[TIMER_DATA]


async def cancel_all(hass) -> None:
    await intent.async_handle(hass, "test", intent.INTENT_CANCEL_ALL_TIMERS, {})


def info(device_id: str, name: str = "", seconds: int = 60) -> ha.TimerInfo:
    return ha.TimerInfo(
        id="t1",
        name=name,
        seconds=seconds,
        device_id=device_id,
        start_hours=0,
        start_minutes=1,
        start_seconds=0,
        created_at=0,
        updated_at=0,
        language="en",
    )


async def test_device_without_handler_gets_ours_and_rings(hass, satellite) -> None:
    await add_entry(hass, satellite)
    assert ha.async_device_supports_timers(hass, satellite.device_id)
    await start_timer(hass, satellite.device_id, minutes=5, name="Tea")
    sensor = hass.states.get("sensor.vaca_0a1b2c3d4_timers")
    assert sensor.state == "1"
    assert sensor.attributes["timers"][0]["source"] == "ha"
    assert sensor.attributes["timers"][0]["name"] == "Tea"
    assert hass.states.get("sensor.vaca_0a1b2c3d4_timer_status").state == "running"
    await cancel_all(hass)
    with instant_clock():
        await start_timer(hass, satellite.device_id, seconds=1, name="Tea")
        await hass.async_block_till_done(wait_background_tasks=True)
    ringing = hass.data[ENGINE].ringing(satellite.device_id)
    assert [(t.name, t.origin) for t in ringing] == [("Tea", "ha")]
    assert hass.data[HA_TIMERS].timers() == []
    # stop: the ringing entry ends
    await hass.services.async_call(
        DOMAIN, "timer_stop", {"device_id": satellite.device_id}, blocking=True
    )
    assert hass.data[ENGINE].list(satellite.device_id) == []


async def test_device_with_its_own_handler_only_shows(hass, satellite) -> None:
    await async_setup_component(hass, "intent", {})
    seen: list[ha.TimerEventType] = []
    ha.async_register_timer_handler(hass, satellite.device_id, lambda e, i: seen.append(e))
    await add_entry(hass, satellite)
    assert satellite.device_id not in hass.data.get(ha_handler.OWN, {})
    await start_timer(hass, satellite.device_id, minutes=5, name="Egg")
    watcher = hass.data[HA_TIMERS]
    assert watcher.timers() == []  # no events for us: shown after a read
    await watcher.async_refresh()
    assert [t.name for t in watcher.timers(satellite.device_id)] == ["Egg"]
    assert hass.states.get("sensor.vaca_0a1b2c3d4_timers").state == "1"
    await cancel_all(hass)
    seen.clear()
    with instant_clock():
        await start_timer(hass, satellite.device_id, seconds=1, name="Egg")
        await hass.async_block_till_done(wait_background_tasks=True)
    assert seen == [ha.TimerEventType.STARTED, ha.TimerEventType.FINISHED]
    assert hass.data[ENGINE].ringing(satellite.device_id) == []  # the device rings, not we
    await watcher.async_refresh()
    assert watcher.timers() == []


async def test_vaca_signal_rings_and_snooze_starts_a_ha_timer(hass, satellite) -> None:
    await async_setup_component(hass, "intent", {})
    ha.async_register_timer_handler(hass, satellite.device_id, lambda e, i: None)  # VACA's own
    await add_entry(hass, satellite)
    signal = f"vaca_{satellite.device_id}_timer_event"
    timer = info(satellite.device_id, "Pasta")
    async_dispatcher_send(hass, signal, satellite.device_id, ha.TimerEventType.STARTED, timer)
    await hass.async_block_till_done()
    assert [t.id for t in hass.data[HA_TIMERS].timers()] == ["t1"]
    async_dispatcher_send(hass, signal, satellite.device_id, "nonsense", timer)  # ignored
    async_dispatcher_send(hass, signal, satellite.device_id, ha.TimerEventType.FINISHED, timer)
    await hass.async_block_till_done()
    assert hass.data[HA_TIMERS].timers() == []
    (ringing,) = hass.data[ENGINE].ringing(satellite.device_id)
    assert (ringing.name, ringing.origin) == ("Pasta", "ha")
    await hass.services.async_call(
        DOMAIN,
        "timer_stop",
        {"device_id": satellite.device_id, "snooze": True},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.data[ENGINE].list(satellite.device_id) == []
    (running,) = manager(hass).timers.values()
    assert running.name == "Pasta" and running.start_minutes == household(hass).extend_minutes
    await cancel_all(hass)


async def test_stop_sentence_stops_ringing_else_goes_on_to_ha(hass, satellite) -> None:
    await add_entry(hass, satellite)
    hass.data[ENGINE].ring(satellite.device_id, "Tea", 60, "ha")

    async def say(target: str) -> intent.IntentResponse:
        return await intent.async_handle(
            hass,
            "test",
            "OpenVoiceDisplayStop",
            {"target": {"value": target}},
            device_id=satellite.device_id,
            context=Context(),
            language="en",
        )

    response = await say("timer")
    assert response.speech["plain"]["speech"]
    assert hass.data[ENGINE].ringing(satellite.device_id) == []
    # nothing rings: HA gets the sentence, here a running timer is cancelled by HassCancelTimer
    await start_timer(hass, satellite.device_id, minutes=5)
    await say("timer")
    await hass.async_block_till_done()
    assert manager(hass).timers == {}
    # and with no timer at all HA's own error comes back unchanged
    with pytest.raises(ha.TimerNotFoundError):
        await say("timer")
    # an alarm sentence never reaches HA's timers
    await start_timer(hass, satellite.device_id, minutes=5)
    response = await say("alarm")
    assert response.speech["plain"]["speech"] == ""
    assert len(manager(hass).timers) == 1
    await cancel_all(hass)


async def test_unload_takes_the_handler_away_reload_registers_it_again(hass, satellite) -> None:
    entry = await add_entry(hass, satellite)
    device = satellite.device_id
    ours = manager(hass).handlers[device]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not ha.async_device_supports_timers(hass, device)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert ha.async_device_supports_timers(hass, device)
    assert manager(hass).handlers[device] is not ours
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert device not in manager(hass).handlers


async def test_unload_leaves_a_handler_of_another_integration(hass, satellite) -> None:
    entry = await add_entry(hass, satellite)
    device = satellite.device_id
    other = lambda e, i: None  # noqa: E731
    ha.async_register_timer_handler(hass, device, other)  # registers later and wins
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert manager(hass).handlers[device] is other


async def test_removal_leaves_a_handler_of_another_integration(hass, satellite) -> None:
    entry = await add_entry(hass, satellite)
    device = satellite.device_id
    other = lambda e, i: None  # noqa: E731
    ha.async_register_timer_handler(hass, device, other)  # registers later and wins
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert manager(hass).handlers[device] is other


async def test_no_handler_while_the_satellite_is_unavailable(hass, satellite) -> None:
    hass.states.async_set(satellite.satellite, "unavailable")
    await add_entry(hass, satellite)
    assert not ha.async_device_supports_timers(hass, satellite.device_id)
    hass.states.async_set(satellite.satellite, "idle")
    await hass.async_block_till_done()
    assert ha.async_device_supports_timers(hass, satellite.device_id)


async def test_openvoicedisplay_registers_no_hass_intent(hass, satellite) -> None:
    await add_entry(hass, satellite)
    mine = [
        handler.intent_type
        for handler in intent.async_get(hass)
        if type(handler).__module__.startswith("custom_components.openvoicedisplay")
    ]
    assert mine and not [name for name in mine if name.startswith("Hass")]
    # nothing in the code names a Hass intent as the type of a handler it registers
    for path in PKG.rglob("*.py"):
        assert not re.search(r"intent_type\s*=\s*[\"']Hass", path.read_text()), path
        assert "async_register(hass, ha." not in path.read_text(), path


async def test_polling_cadence(hass, satellite) -> None:
    await add_entry(hass, satellite)
    reads = []
    real = intent.async_handle

    async def counting(*args, **kwargs):
        if args[2] == intent.INTENT_TIMER_STATUS:
            reads.append(1)
        return await real(*args, **kwargs)

    now = dt_util.utcnow()
    with patch("custom_components.openvoicedisplay.timers.ha_timers.intent.async_handle", counting):
        async_fire_time_changed(hass, now + timedelta(seconds=31))
        await hass.async_block_till_done()
        assert reads == []  # no HA timer: nothing to keep current
        await start_timer(hass, satellite.device_id, minutes=5)
        async_fire_time_changed(hass, now + timedelta(seconds=10))
        async_fire_time_changed(hass, now + timedelta(seconds=20))
        await hass.async_block_till_done()
        assert reads == []  # no 1 s poll
        async_fire_time_changed(hass, now + timedelta(seconds=62))
        await hass.async_block_till_done()
        assert len(reads) == 1  # the fallback, while a timer runs
        hass.states.async_set(satellite.satellite, "listening")
        hass.states.async_set(satellite.satellite, "idle")
        await hass.async_block_till_done()
        assert len(reads) == 2  # the end of a turn (satellite entities of any integration)
    await cancel_all(hass)


async def test_overridden_status_intent_turns_the_watcher_off(hass, satellite, caplog) -> None:
    await add_entry(hass, satellite)

    class Other(intent.IntentHandler):
        intent_type = intent.INTENT_TIMER_STATUS

        async def async_handle(self, intent_obj):
            return intent_obj.create_response()

    intent.async_register(hass, Other())
    watcher = hass.data[HA_TIMERS]
    await watcher.async_refresh()
    await watcher.async_refresh()
    assert caplog.text.count("HassTimerStatus has an unexpected shape") == 1


async def test_services_cover_both_kinds(hass, satellite) -> None:
    await add_entry(hass, satellite)
    call = hass.services.async_call
    started = await call(
        DOMAIN,
        "timer_start",
        {"device_id": satellite.device_id, "seconds": 90, "name": "Tea"},
        blocking=True,
        return_response=True,
    )
    assert started["remaining"] in (89, 90) and started["id"]
    alarm = await call(
        DOMAIN,
        "timer_start",
        {"device_id": satellite.device_id, "kind": "alarm", "at": "06:45"},
        blocking=True,
        return_response=True,
    )
    listed = await call(DOMAIN, "timer_list", {}, blocking=True, return_response=True)
    by_id = {t["id"]: t for t in listed["timers"]}
    assert by_id[started["id"]]["source"] == "ha"
    assert by_id[alarm["id"]]["kind"] == "alarm" and by_id[alarm["id"]]["source"] == DOMAIN
    for key in ("kind", "name", "expires", "status", "remaining"):
        assert key in by_id[started["id"]]
    result = await call(
        DOMAIN,
        "timer_cancel",
        {"timer_id": [started["id"], alarm["id"]]},
        blocking=True,
        return_response=True,
    )
    assert result == {"cancelled": 2}
    assert manager(hass).timers == {}


async def test_timer_start_without_a_handler_is_an_error(hass, satellite) -> None:
    await async_setup_component(hass, "intent", {})
    hass.states.async_set(satellite.satellite, "unavailable")
    await add_entry(hass, satellite)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "timer_start",
            {"device_id": satellite.device_id, "seconds": 30},
            blocking=True,
            return_response=True,
        )


async def test_legacy_timer_entries_still_run_out(hass, satellite) -> None:
    await add_entry(hass, satellite)
    engine = hass.data[ENGINE]
    timer = engine.start(satellite.device_id, Kind.TIMER, seconds=1)
    assert timer.origin == ""
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    assert engine.ringing(satellite.device_id)[0].status is Status.RINGING


async def say(hass, satellite, sentence: str, language: str = "en") -> str:
    from homeassistant.components import conversation

    result = await conversation.async_converse(
        hass, sentence, None, Context(), language=language, device_id=satellite.device_id
    )
    return result.response.speech["plain"]["speech"]


async def test_stop_sentences_are_triggers_without_any_file(hass, satellite) -> None:
    from homeassistant.components import conversation

    await add_entry(hass, satellite)
    hass.data[ENGINE].ring(satellite.device_id, "Tea", 60, "ha")
    await hass.async_block_till_done()
    known = conversation.default_agent.get_agent_manager(hass).trigger_sentences
    assert "(stop|stop it|silence)" in known and "(stopp|stop)" in known
    assert await say(hass, satellite, "timer off") == "Timer off"
    assert hass.data[ENGINE].ringing(satellite.device_id) == []
    hass.data[ENGINE].start(satellite.device_id, Kind.ALARM, seconds=1)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()  # an alarm rings: the window stays open
    german = await say(hass, satellite, "Wecker aus", "de")  # german-ok
    assert german == texts.text("de", "timers.stop_alarm")
    # nothing rings and no HA timer: Home Assistant's own answer, spoken in the language
    assert await say(hass, satellite, "timer off") == ""
    # nothing rings, an HA timer runs: HassCancelTimer cancels it
    await start_timer(hass, satellite.device_id, minutes=5)
    await say(hass, satellite, "stop the timer")
    assert manager(hass).timers == {}
    # "alarm off" with nothing ringing never touches HA's timers, and is silent
    await start_timer(hass, satellite.device_id, minutes=5)
    assert await say(hass, satellite, "alarm off") == ""
    assert len(manager(hass).timers) == 1
    await cancel_all(hass)


async def test_triggers_come_before_an_llm_agent(hass, satellite) -> None:
    """The pipeline asks `async_handle_sentence_triggers` before any other agent."""
    from homeassistant.components import conversation
    from homeassistant.helpers import chat_session

    await add_entry(hass, satellite)
    hass.data[ENGINE].ring(satellite.device_id, "Tea", 60, "ha")
    await hass.async_block_till_done()
    user_input = conversation.ConversationInput(
        text="stop",
        context=Context(),
        conversation_id=None,
        device_id=satellite.device_id,
        satellite_id=satellite.satellite,
        language="en",
        agent_id="conversation.some_llm",
    )
    with (
        chat_session.async_get_chat_session(hass, None) as session,
        conversation.async_get_chat_log(hass, session, user_input) as chat_log,
    ):
        reply = await conversation.async_handle_sentence_triggers(hass, user_input, chat_log)
    assert reply == "Timer off"
    assert hass.data[ENGINE].ringing(satellite.device_id) == []


def stop_triggers(hass) -> bool:
    from homeassistant.components import conversation

    known = conversation.default_agent.get_agent_manager(hass).trigger_sentences
    return "(stop|stop it|silence)" in known


async def test_triggers_exist_only_while_something_rings(hass, satellite, freezer) -> None:
    await add_entry(hass, satellite)
    assert not stop_triggers(hass)  # idle: HA behaves as without OpenVoiceDisplay
    hass.data[ENGINE].ring(satellite.device_id, "Tea", 60, "ha")
    await hass.async_block_till_done()
    assert stop_triggers(hass)
    await hass.services.async_call(
        DOMAIN, "timer_stop", {"device_id": satellite.device_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert stop_triggers(hass)  # a late "stop" still works for a moment
    # a satellite may end the ringing at its wake word: the "stop" after it arrives once speech
    # recognition is done, which took 8 s on a slow one
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert stop_triggers(hass)
    freezer.tick(timedelta(seconds=10))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert not stop_triggers(hass)
    # and again for the next one
    hass.data[ENGINE].ring(satellite.device_id, "Egg", 60, "ha")
    await hass.async_block_till_done()
    assert stop_triggers(hass)


async def test_an_announced_reminder_opens_the_window(hass, satellite) -> None:
    await add_entry(hass, satellite)
    engine = hass.data[ENGINE]
    reminder = engine.start(satellite.device_id, Kind.REMINDER, seconds=1, name="Milk")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    assert not stop_triggers(hass)  # pending, not announced yet
    engine.mark(reminder.id, announced=True)
    await hass.async_block_till_done()
    assert stop_triggers(hass)


def confirm_triggers(hass) -> bool:
    from homeassistant.components import conversation

    known = conversation.default_agent.get_agent_manager(hass).trigger_sentences
    return "(ok|okay|yes|done|understood|got it|all right)" in known


async def test_ok_confirms_an_announced_reminder_without_any_file(hass, satellite, freezer) -> None:
    await add_entry(hass, satellite)
    engine = hass.data[ENGINE]
    reminder = engine.start(satellite.device_id, Kind.REMINDER, seconds=1, name="Milk")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    assert not confirm_triggers(hass)  # pending, not announced yet
    engine.mark(reminder.id, announced=True)
    await hass.async_block_till_done()
    assert confirm_triggers(hass)
    assert await say(hass, satellite, "okay") == texts.text("en", "reminders.done")
    assert engine.pending(satellite.device_id) == []
    freezer.tick(timedelta(seconds=10))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert not confirm_triggers(hass)  # nothing awaits an "ok" any more


async def test_idle_other_device_reaches_the_agent_path(hass, satellite) -> None:
    from homeassistant.components import conversation

    await add_entry(hass, satellite)
    assert not stop_triggers(hass)
    default = conversation.default_agent.get_agent_manager(hass).default_agent
    user_input = conversation.ConversationInput(
        text="stop",
        context=Context(),
        conversation_id=None,
        device_id="elsewhere",
        satellite_id=None,
        language="en",
        agent_id="conversation.some_llm",
    )
    # what the pipeline asks first: no trigger answers, so the agent is asked
    assert await default.async_recognize_sentence_trigger(user_input) is None


async def test_other_devices_get_home_assistants_own_behaviour(hass, satellite) -> None:
    """The triggers are global: a device OpenVoiceDisplay does not know is answered by HA's
    intents."""
    from homeassistant.components import conversation
    from homeassistant.helpers import device_registry as dr

    await add_entry(hass, satellite)
    other = dr.async_get(hass).async_get_or_create(
        config_entry_id=next(iter(hass.config_entries.async_entries("vaca"))).entry_id,
        identifiers={("vaca", "OTHER")},
    )
    ha.async_register_timer_handler(hass, other.id, lambda e, i: None)
    await start_timer(hass, other.id, minutes=5)
    ours = hass.data[ENGINE]
    ours.ring(satellite.device_id, "Tea", 60, "ha")  # ringing elsewhere: not this device's
    await hass.async_block_till_done()  # the window is open
    result = await conversation.async_converse(
        hass, "stop the timer", None, Context(), language="en", device_id=other.id
    )
    assert manager(hass).timers == {}  # HassCancelTimer ran
    assert ours.ringing(satellite.device_id)  # OpenVoiceDisplay's ringing was not touched
    # "stop" is no sentence of HA's: silent, and nothing of OpenVoiceDisplay's stopped
    assert await say_to(hass, other.id, "stop") == ""
    assert ours.ringing(satellite.device_id)
    assert result.response is not None


async def say_to(hass, device_id: str, sentence: str) -> str:
    from homeassistant.components import conversation

    result = await conversation.async_converse(
        hass, sentence, None, Context(), language="en", device_id=device_id
    )
    return result.response.speech["plain"]["speech"]


class FakeAgent(conversation.AbstractConversationAgent):
    """A conversation agent that is not the built-in one."""

    def __init__(self) -> None:
        self.received: list[conversation.ConversationInput] = []

    @property
    def supported_languages(self):
        return conversation.MATCH_ALL

    async def async_process(self, user_input):
        self.received.append(user_input)
        response = intent.IntentResponse(language="en")
        response.async_set_speech("agent says")
        return conversation.ConversationResult(response=response, conversation_id="agent-own")


async def test_other_device_sentence_reaches_the_turns_agent(hass, satellite) -> None:
    from homeassistant.helpers import chat_session

    await add_entry(hass, satellite)
    agent = FakeAgent()
    source = MockConfigEntry(domain="fake_agent")
    source.add_to_hass(hass)
    conversation.async_set_agent(hass, source, agent)
    hass.data[ENGINE].ring(satellite.device_id, "Tea", 60, "ha")
    await hass.async_block_till_done()
    user_input = conversation.ConversationInput(
        text="stop",
        context=Context(),
        conversation_id=None,
        device_id="elsewhere",
        satellite_id=None,
        language="en",
        agent_id=source.entry_id,
    )
    with (
        chat_session.async_get_chat_session(hass, None) as session,
        conversation.async_get_chat_log(hass, session, user_input) as chat_log,
    ):
        reply = await conversation.async_handle_sentence_triggers(hass, user_input, chat_log)
    assert reply == "agent says"
    assert [i.text for i in agent.received] == ["stop"]
    assert agent.received[0].conversation_id is None  # the turn's chat log stays its own
    assert agent.received[0].device_id == "elsewhere"
    assert hass.data[ENGINE].ringing(satellite.device_id)  # not ours, not stopped


async def test_typed_stop_without_a_device_uses_the_last_device(hass, satellite) -> None:
    from custom_components.openvoicedisplay.satellite import LAST_DEVICE_KEY

    await add_entry(hass, satellite)
    hass.data[LAST_DEVICE_KEY] = satellite.device_id
    hass.data[ENGINE].ring(satellite.device_id, "Tea", 60, "ha")
    await hass.async_block_till_done()
    result = await conversation.async_converse(hass, "stop", None, Context(), language="en")
    assert result.response.speech["plain"]["speech"] == "Timer off"
    assert hass.data[ENGINE].ringing(satellite.device_id) == []


async def test_unloaded_entry_neither_rings_nor_opens_the_window(hass, satellite) -> None:
    entry = await add_entry(hass, satellite)
    assert await hass.config_entries.async_unload(entry.entry_id)
    with instant_clock(), pytest.raises(ha.TimersNotSupportedError):  # our handler is gone
        await start_timer(hass, satellite.device_id, seconds=1)
    assert hass.data[ENGINE].list() == []
    assert not stop_triggers(hass)


async def test_stored_ringing_entry_of_a_device_without_entry(
    hass, hass_storage, satellite, freezer
) -> None:
    from custom_components.openvoicedisplay.timers.models import Timer

    now = dt_util.utcnow()
    stored = Timer(
        "01OLD", "gone-device", Kind.TIMER, "Old", now, now, now, status=Status.RINGING
    ).as_dict()
    hass_storage["openvoicedisplay.timers"] = {
        "version": 1,
        "minor_version": 1,
        "key": "openvoicedisplay.timers",
        "data": {"timers": [stored]},
    }
    await add_entry(hass, satellite)
    assert [t.id for t in hass.data[ENGINE].list()] == ["01OLD"]
    assert not stop_triggers(hass)  # nobody here rings it
    freezer.tick(timedelta(minutes=31))  # the normal ring timeout ends it anyway
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.data[ENGINE].list() == []


async def test_warning_comes_once_per_ha_timer(hass, satellite, freezer) -> None:
    await add_entry(hass, satellite)
    household(hass).warning_seconds = 10
    warnings = async_capture_events(hass, EVENT_TIMER_WARNING)
    await start_timer(hass, satellite.device_id, minutes=2, name="Tea")
    freezer.tick(timedelta(seconds=105))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(warnings) == 0
    freezer.tick(timedelta(seconds=10))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [(w.data["device_id"], w.data["name"]) for w in warnings] == [
        (satellite.device_id, "Tea")
    ]
    await hass.data[HA_TIMERS].async_refresh()  # a read does not warn again
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert len(warnings) == 1
    await cancel_all(hass)


async def test_vaca_without_the_hook_raises_one_repair(hass, satellite, caplog) -> None:
    await async_setup_component(hass, "intent", {})
    ha.async_register_timer_handler(hass, satellite.device_id, lambda e, i: None)  # no signal
    await add_entry(hass, satellite)
    await start_timer(hass, satellite.device_id, minutes=5)
    await hass.data[HA_TIMERS].async_refresh()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
    await hass.async_block_till_done()
    issue_id = f"vaca_hook_{satellite.device_id}"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None
    assert caplog.text.count("VACA sent no timer event") == 1
    await cancel_all(hass)


async def test_hooked_vaca_raises_no_repair_and_keeps_the_ha_id(hass, satellite) -> None:
    await async_setup_component(hass, "intent", {})
    ha.async_register_timer_handler(hass, satellite.device_id, lambda e, i: None)
    await add_entry(hass, satellite)
    signal = f"vaca_{satellite.device_id}_timer_event"
    timer = info(satellite.device_id, "Pasta")
    async_dispatcher_send(hass, signal, satellite.device_id, ha.TimerEventType.STARTED, timer)
    async_dispatcher_send(hass, signal, satellite.device_id, ha.TimerEventType.FINISHED, timer)
    await hass.async_block_till_done()
    assert [t.id for t in hass.data[ENGINE].ringing(satellite.device_id)] == ["t1"]
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
    await hass.async_block_till_done()
    issue_id = f"vaca_hook_{satellite.device_id}"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_handler_comes_back_when_it_vanished(hass, satellite) -> None:
    await add_entry(hass, satellite)
    device = satellite.device_id
    manager(hass).handlers.pop(device)  # something unregistered it
    hass.states.async_set(satellite.satellite, "unavailable")
    hass.states.async_set(satellite.satellite, "idle")
    await hass.async_block_till_done()
    assert ha.async_device_supports_timers(hass, device)


async def test_cancel_only_our_devices_timers_and_known_ids(hass, satellite) -> None:
    from homeassistant.helpers import device_registry as dr

    await add_entry(hass, satellite)
    other = dr.async_get(hass).async_get_or_create(
        config_entry_id=next(iter(hass.config_entries.async_entries("vaca"))).entry_id,
        identifiers={("vaca", "OTHER")},
    )
    ha.async_register_timer_handler(hass, other.id, lambda e, i: None)
    await start_timer(hass, other.id, minutes=5)
    watcher = hass.data[HA_TIMERS]
    await watcher.async_refresh()
    (foreign,) = watcher.timers(other.id)
    call = hass.services.async_call
    for ids in ([foreign.id], ["nope"]):
        result = await call(
            DOMAIN, "timer_cancel", {"timer_id": ids}, blocking=True, return_response=True
        )
        assert result == {"cancelled": 0}
    assert len(manager(hass).timers) == 1
    await cancel_all(hass)


async def test_paused_timer_is_shown_as_paused(hass, satellite) -> None:
    await add_entry(hass, satellite)
    await start_timer(hass, satellite.device_id, minutes=5)
    await intent.async_handle(
        hass, "test", intent.INTENT_PAUSE_TIMER, {}, device_id=satellite.device_id
    )
    await hass.data[HA_TIMERS].async_refresh()
    (entry,) = hass.states.get("sensor.vaca_0a1b2c3d4_timers").attributes["timers"]
    assert entry["status"] == "paused"
    await cancel_all(hass)


async def test_timer_start_returns_the_timer_while_the_watcher_is_off(hass, satellite) -> None:
    await add_entry(hass, satellite)
    hass.data[HA_TIMERS]._off = True  # as after an overridden HassTimerStatus
    started = await hass.services.async_call(
        DOMAIN,
        "timer_start",
        {"device_id": satellite.device_id, "seconds": 90},
        blocking=True,
        return_response=True,
    )
    assert started["id"] and started["remaining"] in (89, 90)  # our handler's event named it
    await cancel_all(hass)
