"""Stop: stop what rings, else the first stop fallback that acts (intent
OpenVoiceDisplayStop, service openvoicedisplay.stop)."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.components import conversation
from homeassistant.core import Context
from homeassistant.helpers import intent, llm
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.openvoicedisplay.assistant.llm_api import OpenVoiceDisplayAPI
from custom_components.openvoicedisplay.assistant.music.setup import MusicModule
from custom_components.openvoicedisplay.const import (
    CONF_BROWSER_ID,
    CONF_SATELLITE,
    CONF_VIEWS,
    DOMAIN,
)
from custom_components.openvoicedisplay.data import household
from custom_components.openvoicedisplay.texts import text
from custom_components.openvoicedisplay.timers.engine import ENGINE
from custom_components.openvoicedisplay.timers.models import Kind
from custom_components.openvoicedisplay.timers.speech import text as speech_text
from custom_components.openvoicedisplay.timers.stop import (
    LAST_DEVICE_KEY,
    async_register_stop_fallback,
    last_device,
)

T0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)
VIEWS = [{"name": n, "card": {"type": f"custom:{n}"}} for n in ("clock", "alarm")]


@pytest.fixture
async def entry(hass, freezer, satellite):
    freezer.move_to(T0)
    patcher = patch(
        "custom_components.openvoicedisplay.timers.reminders.SETTLE", 0
    )  # idle counts at once
    patcher.start()
    hass.config.language = "de"  # service speech (and the music fallback) follow HA's language
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1", CONF_VIEWS: VIEWS},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    household(hass).warning_seconds = 0
    yield entry
    patcher.stop()


async def ring(hass, freezer, satellite, kind="timer") -> None:
    hass.data[ENGINE].start(satellite.device_id, Kind(kind), seconds=60)
    freezer.tick(timedelta(seconds=60))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    await asyncio.sleep(0)  # a reminder's announcement passes its idle check
    await hass.async_block_till_done(wait_background_tasks=True)


async def stop(hass, **data) -> dict:
    result = await hass.services.async_call(
        DOMAIN, "stop", data, blocking=True, return_response=True
    )
    await hass.async_block_till_done()
    return result


async def say_stop(hass, device_id=None) -> str:
    response = await intent.async_handle(
        hass, "conversation", "OpenVoiceDisplayStop", {}, language="de", device_id=device_id
    )
    await hass.async_block_till_done()
    return response.speech["plain"]["speech"]


@pytest.mark.parametrize(
    ("kind", "text"),
    [("timer", "Timer aus"), ("alarm", "Wecker aus")],  # german-ok
)  # german-ok
async def test_stops_ringing(hass, freezer, entry, satellite, kind, text) -> None:
    await ring(hass, freezer, satellite, kind)
    assert entry.runtime_data.display.mode.value == "hold"
    result = await stop(hass, device_id=satellite.device_id)
    assert result == {"speech": text, "count": 1, "alarm": kind == "alarm", "paused": False}
    assert hass.data[ENGINE].list(satellite.device_id) == []
    assert entry.runtime_data.display.mode.value == "normal"


async def test_ringing_wins_over_fallbacks(hass, freezer, entry, satellite) -> None:
    called = []

    async def fallback(device_id):
        called.append(device_id)
        return "Pausiert"

    async_register_stop_fallback(hass, fallback)
    await ring(hass, freezer, satellite)
    assert (await stop(hass, device_id=satellite.device_id))["speech"] == "Timer aus"  # german-ok
    assert called == []


async def test_fallbacks_in_order_until_one_acts(hass, entry, satellite) -> None:
    called = []

    def make(name, speech):
        async def fallback(device_id):
            called.append((name, device_id))
            return speech

        return fallback

    unsubs = [
        async_register_stop_fallback(hass, make("a", None)),
        async_register_stop_fallback(hass, make("b", "Pausiert")),
        async_register_stop_fallback(hass, make("c", "Anders")),
    ]
    result = await stop(hass, device_id=satellite.device_id)
    assert result == {"speech": "Pausiert", "count": 0, "alarm": False, "paused": True}
    assert called == [("a", satellite.device_id), ("b", satellite.device_id)]
    for unsub in unsubs:
        unsub()


# --- pending reminders: „Stopp“ / „Ok“ right after the announcement confirm them -------------


DONE = text("de", "reminders.done")


def pending(hass, satellite) -> list[str]:
    return [t.id for t in hass.data[ENGINE].pending(satellite.device_id)]


async def test_stop_confirms_announced_reminder(hass, freezer, entry, satellite) -> None:
    async_mock_service(hass, "assist_satellite", "announce")
    await ring(hass, freezer, satellite, "reminder")
    result = await stop(hass, device_id=satellite.device_id)
    assert result == {"speech": DONE, "count": 0, "alarm": False, "paused": False}
    assert pending(hass, satellite) == []
    await ring(hass, freezer, satellite, "reminder")
    assert await say_stop(hass, satellite.device_id) == ""  # barge-in: stays silent
    assert pending(hass, satellite) == []


async def test_stop_after_window_leaves_reminder(hass, freezer, entry, satellite) -> None:
    async_mock_service(hass, "assist_satellite", "announce")
    await ring(hass, freezer, satellite, "reminder")
    freezer.tick(timedelta(seconds=91))
    result = await stop(hass, device_id=satellite.device_id)
    assert result["speech"] == speech_text("de", "nothing") and len(pending(hass, satellite)) == 1


async def test_stop_confirms_and_fallback_acts(hass, freezer, entry, satellite) -> None:
    async_mock_service(hass, "assist_satellite", "announce")

    async def fallback(device_id):
        return "Pausiert"

    unsub = async_register_stop_fallback(hass, fallback)
    await ring(hass, freezer, satellite, "reminder")
    result = await stop(hass, device_id=satellite.device_id)
    assert result == {"speech": "Pausiert", "count": 0, "alarm": False, "paused": True}
    assert pending(hass, satellite) == []
    unsub()


async def say_confirm(hass, device_id=None) -> str:
    response = await intent.async_handle(
        hass, "conversation", "OpenVoiceDisplayConfirm", {}, language="de", device_id=device_id
    )
    await hass.async_block_till_done()
    return response.speech["plain"]["speech"]


async def confirm_error(hass, device_id) -> intent.IntentResponseErrorCode | None:
    response = await intent.async_handle(
        hass, "conversation", "OpenVoiceDisplayConfirm", {}, language="de", device_id=device_id
    )
    return response.error_code


async def test_confirm_nothing_pending_falls_through(hass, freezer, entry, satellite) -> None:
    """No error code FAILED_TO_HANDLE/UNKNOWN: the pipeline passes the text on to the agent."""
    code = await confirm_error(hass, satellite.device_id)
    assert code == intent.IntentResponseErrorCode.NO_VALID_TARGETS
    async_mock_service(hass, "assist_satellite", "announce")
    await ring(hass, freezer, satellite, "reminder")
    freezer.tick(timedelta(seconds=91))
    assert await confirm_error(hass, satellite.device_id) == code
    assert len(pending(hass, satellite)) == 1


async def test_confirm_intent(hass, freezer, entry, satellite) -> None:
    async_mock_service(hass, "assist_satellite", "announce")
    await ring(hass, freezer, satellite, "reminder")
    freezer.tick(timedelta(seconds=91))
    await ring(hass, freezer, satellite, "reminder")
    assert await say_confirm(hass, satellite.device_id) == DONE
    assert len(pending(hass, satellite)) == 1  # only the one just announced


@pytest.mark.parametrize("phrase", ["Ok", "erledigt", "Verstanden."])  # german-ok
async def test_confirm_phrase_through_conversation(hass, freezer, entry, satellite, phrase) -> None:
    """End to end with custom sentences for OpenVoiceDisplayConfirm."""
    async_mock_service(hass, "assist_satellite", "announce")
    sentences = Path(hass.config.path("custom_sentences", "de"))
    sentences.mkdir(parents=True, exist_ok=True)
    (sentences / "openvoicedisplay_confirm_test.yaml").write_text(
        'language: "de"\n'
        "intents:\n"
        "  OpenVoiceDisplayConfirm:\n"
        "    data:\n"
        '      - sentences: ["(ok|okay|erledigt|verstanden)"]\n',  # german-ok
        encoding="utf-8",
    )
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    await ring(hass, freezer, satellite, "reminder")
    result = await conversation.async_converse(
        hass, phrase, None, Context(), language="de", device_id=satellite.device_id
    )
    assert result.response.speech["plain"]["speech"] == DONE
    assert pending(hass, satellite) == []


async def test_nothing_running(hass, entry, satellite) -> None:
    result = await stop(hass, device_id=satellite.device_id)
    assert result == {
        "speech": "Es läuft nichts",  # german-ok
        "count": 0,
        "alarm": False,
        "paused": False,
    }  # german-ok
    assert entry.runtime_data.display.mode.value == "normal"


async def test_intent_uses_its_device(hass, freezer, entry, satellite) -> None:
    hass.data[LAST_DEVICE_KEY] = "someone-else"
    await ring(hass, freezer, satellite)
    assert await say_stop(hass, satellite.device_id) == "Timer aus"  # german-ok


@pytest.mark.parametrize("device_id", [None, "esphome-1"])
async def test_typed_or_foreign_device_uses_last_used(
    hass, freezer, entry, satellite, device_id
) -> None:
    hass.data[LAST_DEVICE_KEY] = satellite.device_id
    await ring(hass, freezer, satellite)
    assert await say_stop(hass, device_id) == "Timer aus"  # german-ok


async def test_service_without_device(hass, freezer, entry, satellite) -> None:
    await ring(hass, freezer, satellite, "alarm")
    assert (await stop(hass))["speech"] == "Wecker aus"  # german-ok


async def test_last_device(hass, entry, satellite) -> None:
    assert last_device(hass) == satellite.device_id  # nothing stored: first display device
    hass.data[LAST_DEVICE_KEY] = "unknown"
    assert last_device(hass) == satellite.device_id
    hass.data[LAST_DEVICE_KEY] = satellite.device_id
    assert last_device(hass) == satellite.device_id


async def test_last_device_without_any(hass) -> None:
    assert last_device(hass) is None


async def test_music_fallback_pauses_running_player(hass, entry, satellite) -> None:
    pause = async_mock_service(hass, "media_player", "media_pause")
    module = MusicModule(hass, MockConfigEntry(domain=DOMAIN))
    await module.async_setup()
    module.speaker_list = [
        {"id": "media_player.zimmer", "name": "Zimmer", "aliases": [], "area": ""}
    ]
    hass.states.async_set("media_player.zimmer", "paused", {"active_queue": "q"})
    assert (await stop(hass))["speech"] == "Es läuft nichts"  # german-ok
    hass.states.async_set(
        "media_player.zimmer",
        "playing",
        {"active_queue": "q", "group_members": ["media_player.leader", "media_player.zimmer"]},
    )
    result = await stop(hass)
    assert result == {"speech": "Pausiert", "count": 0, "alarm": False, "paused": True}
    assert [c.data["entity_id"] for c in pause] == ["media_player.leader"]


async def test_intent_with_nothing_running_is_silent(hass, entry, satellite) -> None:
    """Barge-in: „Alexa — Stopp“ after the satellite already cut the speech must not answer.
    The speech is set (empty), so the default agent fills in no sentence response template."""
    response = await intent.async_handle(
        hass,
        "conversation",
        "OpenVoiceDisplayStop",
        {},
        language="de",
        device_id=satellite.device_id,
    )
    assert response.speech == {"plain": {"speech": "", "extra_data": None}}


@pytest.mark.parametrize(
    "phrase",
    ["Stopp", "stop", "aus", "halt", "Ruhe", "Sei still."],  # german-ok
)  # german-ok
async def test_stop_phrase_through_conversation_gives_no_speech(
    hass, entry, satellite, phrase
) -> None:
    """End to end through the default agent with custom sentences (incl. a response
    template, which must not win over the empty speech): the pipeline then skips TTS
    (assist_pipeline: `if tts_input.strip()` else END)."""
    sentences = Path(hass.config.path("custom_sentences", "de"))
    sentences.mkdir(parents=True, exist_ok=True)
    (sentences / "openvoicedisplay_stop_test.yaml").write_text(
        'language: "de"\n'
        "intents:\n"
        "  OpenVoiceDisplayStop:\n"
        "    data:\n"
        '      - sentences: ["(stopp|stop|aus|halt|ruhe|sei still)"]\n'  # german-ok
        "responses:\n"
        "  intents:\n"
        "    OpenVoiceDisplayStop:\n"
        '      default: "Template-Antwort"\n',  # german-ok
        encoding="utf-8",
    )
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    result = await conversation.async_converse(
        hass, phrase, None, Context(), language="de", device_id=satellite.device_id
    )
    assert result.response.response_type == intent.IntentResponseType.ACTION_DONE
    assert result.response.speech.get("plain", {}).get("speech", "") == ""


async def test_confirm_window_closes_when_the_assistant_takes_over(
    hass, freezer, entry, satellite
) -> None:
    """An LLM turn after the announcement: a later „ja“ answers the assistant, not the reminder."""
    async_mock_service(hass, "assist_satellite", "announce")
    await ring(hass, freezer, satellite, "reminder")
    context = llm.LLMContext(
        platform="test",
        context=None,
        language="de",
        assistant="conversation",
        device_id=satellite.device_id,
    )
    await OpenVoiceDisplayAPI(hass, [], "").async_get_api_instance(context)
    code = await confirm_error(hass, satellite.device_id)
    assert code == intent.IntentResponseErrorCode.NO_VALID_TARGETS
    assert len(pending(hass, satellite)) == 1
