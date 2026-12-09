"""Turn log: one record per voice turn, built from satellite events, HA's pipeline run, the
answer watcher's tool calls and the command history."""

import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import voluptuous as vol
from homeassistant.components.assist_pipeline.models import PipelineEvent
from homeassistant.components.assist_pipeline.models import PipelineEventType as E
from homeassistant.components.assist_pipeline.pipeline import PipelineRunDebug
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.assistant import turn_log
from custom_components.openvoicedisplay.assistant.turn_log import (
    STORE_KEY,
    Opened,
    TurnLog,
    build_turn,
    is_control,
    summarize,
    tool_failed,
)
from custom_components.openvoicedisplay.const import DOMAIN, EVENT_SATELLITE, SIGNAL_ANSWER
from custom_components.openvoicedisplay.diagnostics import async_get_config_entry_diagnostics

T0 = dt_util.parse_datetime("2026-11-06T08:00:00+00:00")


def response(speech="Done.", response_type="action_done", data=None) -> dict:
    return {
        "speech": {"plain": {"speech": speech, "extra_data": None}},
        "card": {},
        "language": "en",
        "response_type": response_type,
        "data": data if data is not None else {"targets": [], "success": [], "failed": []},
    }


def run_events(
    text="Lights on",
    satellite="assist_satellite.one",
    local=False,
    error=None,
    follow_up=False,
    at: datetime | None = None,
    **kwargs,
) -> list[PipelineEvent]:
    """The events HA's pipeline records for one satellite run (offsets in seconds from `at`)."""
    at = at or dt_util.utcnow()

    def ev(kind, seconds, data=None):
        return PipelineEvent(kind, data, (at + timedelta(seconds=seconds)).isoformat())

    events = [ev(E.RUN_START, 0, {"satellite_id": satellite}), ev(E.STT_START, 0)]
    if error and error.startswith("stt-"):
        return [*events, ev(E.ERROR, 1, {"code": error, "message": "x"}), ev(E.RUN_END, 1)]
    events += [
        ev(E.STT_END, 1.2, {"stt_output": {"text": text}}),
        ev(E.INTENT_START, 1.2, {"engine": "conversation.main", "intent_input": text}),
    ]
    if error:
        return [*events, ev(E.ERROR, 2, {"code": error, "message": "x"}), ev(E.RUN_END, 2)]
    output = {"response": response(**kwargs), "continue_conversation": follow_up}
    return [
        *events,
        ev(E.INTENT_END, 2.0, {"processed_locally": local, "intent_output": output}),
        ev(E.TTS_START, 2.0),
        ev(E.RUN_END, 2.5),
    ]


def add_run(hass: HomeAssistant, events: list[PipelineEvent], pipeline="p1") -> None:
    """Store a run the way assist_pipeline keeps its last runs for debugging."""
    data = hass.data.setdefault("assist_pipeline", SimpleNamespace(pipeline_debug={}))
    run = PipelineRunDebug()
    run.timestamp = events[0].timestamp
    run.events.extend(events)
    data.pipeline_debug.setdefault(pipeline, {})[ulid_now()] = run


@pytest.fixture
def devices(hass: HomeAssistant) -> tuple[str, str]:
    """Two satellite devices: assist_satellite.one and assist_satellite.two."""
    source = MockConfigEntry(domain="test")
    source.add_to_hass(hass)
    ids = []
    for name in ("one", "two"):
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id=source.entry_id, identifiers={("test", name)}
        )
        er.async_get(hass).async_get_or_create(
            "assist_satellite", "test", name, device_id=device.id, suggested_object_id=name
        )
        ids.append(device.id)
    return ids[0], ids[1]


def test_pipeline_data_key_matches_ha() -> None:
    """The debug runs are an assist_pipeline internal: fail loudly if HA moves them."""
    import inspect

    from homeassistant.components.assist_pipeline import runtime

    from custom_components.openvoicedisplay.assistant.pipeline_runs import KEY_ASSIST_PIPELINE

    assert str(runtime.KEY_ASSIST_PIPELINE) == str(KEY_ASSIST_PIPELINE)
    assert "self.pipeline_debug" in inspect.getsource(runtime.PipelineData.__init__)


# pure functions


@pytest.mark.parametrize(
    ("result", "failed"),
    [
        ({"error": "boom"}, True),
        ({"response_type": "error"}, True),
        ({"success": False}, True),
        ({"data": {"failed": [{"id": "light.a"}]}}, True),
        ({"success": True}, False),
        ({"data": {"failed": []}}, False),
        ("text", False),
        (None, False),
    ],
)
def test_tool_failed(result, failed) -> None:
    assert tool_failed(result) is failed


def test_is_control() -> None:
    assert is_control([{"name": "HassTurnOn", "failed": False}], {})
    assert not is_control([{"name": "HassGetState", "failed": False}], {})
    assert not is_control([{"name": "web_search", "failed": False}], {})
    assert is_control([], {"data": {"success": [{"id": "light.a"}]}})
    assert not is_control([], {"data": {"success": []}})


def test_a_turn_that_changed_something_is_a_control() -> None:
    # e.g. a user's own script tool: not an HA intent, but the lights changed
    now = dt_util.utcnow()
    tools = [{"name": "execute_services", "failed": False}]
    turn = build_turn(Opened("dev1", now), now, [], tools, ["light.a"], dropped=False)
    assert turn["control"]


def test_build_turn_ms_and_outcome() -> None:
    opened = Opened("dev1", T0, responding=T0 + timedelta(seconds=2.0))
    events = run_events(follow_up=True, at=T0)
    tools = [{"name": "HassTurnOn", "failed": False}]
    turn = build_turn(opened, T0 + timedelta(seconds=4.5), events, tools, ["light.a"], False)
    assert turn["ms"] == {"stt": 1200, "think": 800, "to_answer": 2000, "speak": 2500}
    assert turn["outcome"] == "ok" and turn["time"] == T0.isoformat()
    assert turn["text"] == "Lights on" and turn["answer"] == "Done."
    assert turn["agent"] == "conversation.main"
    assert turn["follow_up"] is True and turn["control"] is True
    assert turn["changed"] == ["light.a"]


def test_build_turn_local_command() -> None:
    events = run_events(local=True, data={"success": [{"id": "light.a"}], "failed": []}, at=T0)
    turn = build_turn(Opened("dev1", T0), T0, events, [], ["light.a"], False)
    assert turn["agent"] == "local" and turn["text"] == "Lights on"
    assert turn["control"] is True and turn["outcome"] == "ok"


def test_build_turn_answer_error() -> None:
    events = run_events(response_type="error", data={"code": "no_valid_targets"}, at=T0)
    turn = build_turn(Opened("dev1", T0), T0, events, [], [], False)
    assert turn["outcome"] == "error" and turn["error_code"] == "no_valid_targets"


def test_build_turn_pipeline_error() -> None:
    events = run_events(error="intent-failed", at=T0)
    turn = build_turn(Opened("dev1", T0), T0, events, [], [], False)
    assert turn["outcome"] == "error" and turn["error_code"] == "intent-failed"
    assert turn["text"] == "Lights on"


def test_build_turn_stt_error_is_no_text() -> None:
    events = run_events(error="stt-no-text-recognized", at=T0)
    turn = build_turn(Opened("dev1", T0), T0, events, [], [], dropped=True)
    assert turn["outcome"] == "no_text" and turn["error_code"] == "stt-no-text-recognized"
    assert turn["text"] is None and turn["ms"]["stt"] is None


def test_build_turn_without_run() -> None:
    turn = build_turn(Opened("dev1", T0), T0 + timedelta(seconds=3), None, [], [], dropped=True)
    assert turn["outcome"] == "dropped" and turn["text"] is None
    assert turn["ms"] == {"stt": None, "think": None, "to_answer": None, "speak": None}
    turn = build_turn(Opened("dev1", T0), T0, None, [], [], dropped=False)
    assert turn["outcome"] == "unknown"


def test_summarize() -> None:
    def t(outcome="ok", follow_up=False, tools=(), control=False, changed=(), to_answer=None):
        return {
            "outcome": outcome,
            "follow_up": follow_up,
            "tools": list(tools),
            "control": control,
            "changed": list(changed),
            "ms": {"to_answer": to_answer},
        }

    turns = [
        t(to_answer=1000, control=True, changed=["light.a"]),
        t(to_answer=2000, follow_up=True),
        t(to_answer=3000, control=True),  # said done, nothing changed
        t(to_answer=4000, tools=[{"name": "x", "failed": True}]),
        t(outcome="error", to_answer=5000),
        t(outcome="no_text"),
        t(outcome="dropped"),
    ]
    assert summarize(turns) == {
        "turns": 7,
        "dropped": 1,
        "no_text": 1,
        "errors": 1,
        "follow_ups": 1,
        "tool_failures": 1,
        "no_change_controls": 1,
        "to_answer_ms": {"median": 3000, "p90": 5000},
    }
    assert summarize([])["to_answer_ms"] is None


# the log on the bus


@pytest.fixture
async def log(hass: HomeAssistant, hass_storage):
    turns = TurnLog(hass)
    await turns.async_load()
    stop = turns.start()
    yield turns
    stop()


async def sat(hass: HomeAssistant, kind: str, device: str) -> None:
    hass.bus.async_fire(EVENT_SATELLITE, {"device_id": device, "kind": kind})
    await hass.async_block_till_done()


async def answer(hass: HomeAssistant, tools: list[dict], device: str) -> None:
    async_dispatcher_send(
        hass,
        SIGNAL_ANSWER,
        {"device_id": device, "question": "q", "answer": "a", "tool_calls": tools},
    )
    await hass.async_block_till_done()


async def test_turn_is_stored_with_text_answer_and_tools(hass, log, devices) -> None:
    one, _ = devices
    add_run(hass, run_events(text="Turn on the desk lamp"))
    await sat(hass, "listening", one)
    await answer(hass, [{"name": "HassTurnOn", "args": {}, "result": {"success": True}}], one)
    await sat(hass, "responding", one)
    await sat(hass, "finished", one)
    [turn] = log.turns(7)
    assert turn["text"] == "Turn on the desk lamp" and turn["answer"] == "Done."
    assert turn["tools"] == [{"name": "HassTurnOn", "failed": False}]
    assert turn["outcome"] == "ok" and turn["device_id"] == one
    assert turn["ms"]["to_answer"] is not None and turn["ms"]["speak"] is not None


async def test_local_command_keeps_its_text(hass, log, devices) -> None:
    one, _ = devices
    add_run(hass, run_events(text="Lights off", local=True))
    await sat(hass, "listening", one)
    await sat(hass, "finished", one)
    [turn] = log.turns(7)
    assert turn["text"] == "Lights off" and turn["agent"] == "local"


async def test_follow_up_keeps_both_turns(hass, log, devices) -> None:
    one, _ = devices
    add_run(hass, run_events(text="Set an alarm", follow_up=True))
    await sat(hass, "listening", one)
    await sat(hass, "responding", one)
    await sat(hass, "finished", one)  # ESPHome goes idle before it listens again
    add_run(hass, run_events(text="Seven"))
    await sat(hass, "listening", one)
    await sat(hass, "responding", one)
    await sat(hass, "listening", one)  # other satellites listen again without idle
    second, first = log.turns(7)
    assert first["text"] == "Set an alarm" and first["follow_up"] is True
    assert second["text"] == "Seven" and second["ms"]["speak"] is not None


async def test_stt_failure_is_no_text(hass, log, devices) -> None:
    one, _ = devices
    add_run(hass, run_events(error="stt-no-text-recognized"))
    await sat(hass, "listening", one)
    await sat(hass, "dropped", one)  # HA goes listening → idle when STT finds nothing
    [turn] = log.turns(7)
    assert turn["outcome"] == "no_text" and turn["error_code"] == "stt-no-text-recognized"


async def test_dropped_without_run(hass, log, devices) -> None:
    one, _ = devices
    await sat(hass, "listening", one)
    await sat(hass, "dropped", one)
    [turn] = log.turns(7)
    assert turn["outcome"] == "dropped"


async def test_two_devices_are_not_mixed(hass, log, devices) -> None:
    one, two = devices
    add_run(hass, run_events(text="Bedroom question", satellite="assist_satellite.one"))
    add_run(hass, run_events(text="Kitchen question", satellite="assist_satellite.two"), "p2")
    await sat(hass, "listening", one)
    await sat(hass, "listening", two)
    await answer(hass, [{"name": "web_search", "result": {"error": "x"}}], two)
    await sat(hass, "finished", one)
    await sat(hass, "finished", two)
    by_device = {t["device_id"]: t for t in log.turns(7)}
    assert by_device[one]["text"] == "Bedroom question" and by_device[one]["tools"] == []
    assert by_device[two]["text"] == "Kitchen question"
    assert by_device[two]["tools"] == [{"name": "web_search", "failed": True}]


async def test_a_run_is_used_once(hass, log, devices) -> None:
    one, _ = devices
    add_run(hass, run_events(text="Only once"))
    for _ in range(2):
        await sat(hass, "listening", one)
        await sat(hass, "finished", one)
    assert [t["text"] for t in log.turns(7)] == [None, "Only once"]


async def test_later_run_is_not_this_turns(hass, log, devices) -> None:
    one, _ = devices
    await sat(hass, "listening", one)
    add_run(hass, run_events(at=dt_util.utcnow() + timedelta(seconds=10)))
    await sat(hass, "finished", one)
    assert log.turns(7)[0]["outcome"] == "unknown"


async def test_old_run_is_not_this_turns(hass, log, devices) -> None:
    one, _ = devices
    add_run(hass, run_events(at=dt_util.utcnow() - timedelta(minutes=5)))
    await sat(hass, "listening", one)
    await sat(hass, "finished", one)
    assert log.turns(7)[0]["outcome"] == "unknown"


async def test_unavailable_closes_the_turn(hass, log, devices) -> None:
    one, _ = devices
    await sat(hass, "listening", one)
    await sat(hass, "unavailable", one)
    assert len(log.turns(7)) == 1
    await sat(hass, "finished", one)  # nothing open any more
    assert len(log.turns(7)) == 1


async def test_announcement_without_turn_is_ignored(hass, log, devices) -> None:
    one, _ = devices
    await sat(hass, "responding", one)
    await sat(hass, "finished", one)
    assert log.turns(7) == []


async def test_old_turns_are_pruned(hass, hass_storage, devices) -> None:
    one, _ = devices
    old = (dt_util.utcnow() - timedelta(days=15)).isoformat()
    hass_storage[STORE_KEY] = {"version": 1, "data": {"turns": [{"time": old, "outcome": "ok"}]}}
    turns = TurnLog(hass)
    await turns.async_load()
    stop = turns.start()
    await sat(hass, "listening", one)
    await sat(hass, "dropped", one)
    stop()
    assert [t["outcome"] for t in hass_storage[STORE_KEY]["data"]["turns"]] == ["dropped"]


async def test_load_prunes_old_turns_and_over_the_cap(hass, hass_storage, monkeypatch) -> None:
    now = dt_util.utcnow()
    old = (now - timedelta(days=15)).isoformat()
    fresh = [(now - timedelta(minutes=m)).isoformat() for m in (3, 2, 1)]
    turns = [{"time": old, "outcome": "old"}] + [{"time": f, "outcome": "ok"} for f in fresh]
    hass_storage[STORE_KEY] = {"version": 1, "data": {"turns": turns}}
    monkeypatch.setattr(turn_log, "KEEP_TURNS", 2)
    log = TurnLog(hass)
    await log.async_load()
    assert [t["time"] for t in log.turns(14)] == fresh[:0:-1]
    assert [t["time"] for t in hass_storage[STORE_KEY]["data"]["turns"]] == fresh[1:]


async def test_keeps_at_most_keep_turns(hass, log, devices, monkeypatch) -> None:
    one, _ = devices
    monkeypatch.setattr(turn_log, "KEEP_TURNS", 2)
    for _ in range(3):
        await sat(hass, "listening", one)
        await sat(hass, "dropped", one)
    assert len(log.turns(7)) == 2


async def test_store_survives_reload(hass, hass_storage, log, devices) -> None:
    one, _ = devices
    await sat(hass, "listening", one)
    await sat(hass, "dropped", one)
    again = TurnLog(hass)
    await again.async_load()
    assert [t["outcome"] for t in again.turns(7)] == ["dropped"]


async def test_days_limits_turns(hass, hass_storage) -> None:
    now = dt_util.utcnow()
    hass_storage[STORE_KEY] = {
        "version": 1,
        "data": {
            "turns": [
                {"time": (now - timedelta(days=3)).isoformat(), "outcome": "ok"},
                {"time": (now - timedelta(hours=1)).isoformat(), "outcome": "dropped"},
            ]
        },
    }
    turns = TurnLog(hass)
    await turns.async_load()
    assert [t["outcome"] for t in turns.turns(1)] == ["dropped"]
    assert [t["outcome"] for t in turns.turns(7)] == ["dropped", "ok"]  # newest first


async def test_listener_error_does_not_raise(hass, log, devices, monkeypatch, caplog) -> None:
    one, _ = devices

    def broken(*args, **kwargs):
        raise RuntimeError("broken run")

    monkeypatch.setattr(turn_log, "build_turn", broken)
    await sat(hass, "listening", one)
    await sat(hass, "finished", one)
    assert "turn log failed" in caplog.text
    assert log.turns(7) == []


# wired into the assistant entry


async def assistant(hass: HomeAssistant, **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", version=2, options={"turn_log": True, **options}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def call(hass: HomeAssistant, **data) -> dict:
    return await hass.services.async_call(
        DOMAIN, "turn_log", data, blocking=True, return_response=True
    )


async def test_service_returns_summary_and_turns(hass, hass_storage, devices) -> None:
    one, _ = devices
    await assistant(hass)
    await sat(hass, "listening", one)
    await sat(hass, "dropped", one)
    out = await call(hass)
    assert [t["outcome"] for t in out["turns"]] == ["dropped"]
    assert out["summary"]["turns"] == 1 and out["summary"]["dropped"] == 1


async def test_service_days_limits_turns(hass, hass_storage) -> None:
    old = dt_util.utcnow() - timedelta(days=3)
    stored = build_turn(Opened("dev1", old), old, None, [], [], dropped=True)
    hass_storage[STORE_KEY] = {"version": 1, "data": {"turns": [stored]}}
    await assistant(hass)
    assert (await call(hass, days=1))["turns"] == []
    assert len((await call(hass))["turns"]) == 1  # default 7 days
    with pytest.raises(vol.Invalid):
        await call(hass, days=15)


async def test_service_is_admin_only(hass, hass_storage, hass_read_only_user) -> None:
    await assistant(hass)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "turn_log",
            {},
            blocking=True,
            return_response=True,
            context=Context(user_id=hass_read_only_user.id),
        )


async def refused(hass: HomeAssistant, reason: str) -> None:
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "turn_log", {}, blocking=True, return_response=True)
    assert err.value.translation_key == reason


async def test_unload_refuses_the_service_and_stops_listening(hass, hass_storage, devices) -> None:
    one, _ = devices
    entry = await assistant(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await refused(hass, "assistant_not_loaded")
    assert not hasattr(entry, "runtime_data")
    await sat(hass, "listening", one)
    await sat(hass, "dropped", one)
    assert STORE_KEY not in hass_storage


async def test_switched_off_keeps_nothing(hass, hass_storage, devices) -> None:
    one, _ = devices
    stored = build_turn(Opened("dev1", dt_util.utcnow()), dt_util.utcnow(), None, [], [], True)
    hass_storage[STORE_KEY] = {"version": 1, "data": {"turns": [stored]}}
    await assistant(hass, turn_log=False)
    assert STORE_KEY not in hass_storage  # switching off deletes what was kept
    await refused(hass, "turn_log_off")
    await sat(hass, "listening", one)
    await sat(hass, "dropped", one)
    assert STORE_KEY not in hass_storage


async def test_remove_entry_deletes_the_store(hass, hass_storage, devices) -> None:
    one, _ = devices
    entry = await assistant(hass)
    await sat(hass, "listening", one)
    await sat(hass, "dropped", one)
    assert STORE_KEY in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert STORE_KEY not in hass_storage


async def test_diagnostics_have_no_turns(hass, hass_storage, devices) -> None:
    one, _ = devices
    entry = await assistant(hass)
    add_run(hass, run_events(text="A private question"))
    await sat(hass, "listening", one)
    await sat(hass, "finished", one)
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert "A private question" not in json.dumps(out, default=str)


def test_build_turn_keeps_the_speech_report() -> None:
    opened = Opened("dev1", T0, speech={"end": "turn", "audio_s": 2.1})
    turn = build_turn(opened, T0, [], [], [], False)
    assert turn["speech"] == {"end": "turn", "audio_s": 2.1}
    assert build_turn(Opened("dev1", T0), T0, [], [], [], False)["speech"] is None


async def test_speech_report_goes_to_the_open_turn(hass, log, devices) -> None:
    one, _ = devices
    log.speech(one, {"end": "turn"})  # no open turn: ignored
    add_run(hass, run_events(text="Lights off", local=True))
    await sat(hass, "listening", one)
    log.speech(one, {"end": "turn", "audio_s": 1.8})
    await sat(hass, "finished", one)
    [turn] = log.turns(7)
    assert turn["speech"] == {"end": "turn", "audio_s": 1.8}


def test_timer_status_is_not_a_control_turn() -> None:
    from custom_components.openvoicedisplay.assistant.turn_log import is_control

    assert not is_control([{"name": "HassTimerStatus"}], {})
    assert is_control([{"name": "HassStartTimer"}], {})
