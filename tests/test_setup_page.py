"""Setup page websocket API: rows derived from Home Assistant, admin only, safe fills."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.components import stt, tts
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.assistant.memory.const import CONF_MEMORY
from custom_components.openvoicedisplay.assistant.web_search.const import CONF_WEB_SEARCH
from custom_components.openvoicedisplay.const import (
    CONF_LANGUAGE,
    CONF_MAIN_AGENT,
    CONF_SATELLITE,
    DOMAIN,
)
from custom_components.openvoicedisplay.display import setup_page

AGENT = "conversation.gpt"


async def rows(client, command="openvoicedisplay/setup", **extra):
    await client.send_json_auto_id({"type": command, **extra})
    msg = await client.receive_json()
    assert msg["success"], msg
    return {row["key"]: row for row in msg["result"]}


def text_of(row) -> str:
    return row["lines"][0]["text"]


def texts_of(row) -> list[str]:
    return [line["text"] for line in row["lines"]]


@pytest.fixture
def options(hass) -> dict:
    """Options of the main entry (the entry is added with them)."""
    return {}


@pytest.fixture
async def main(hass, options):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
async def client(hass, hass_ws_client, main):
    return await hass_ws_client(hass)


async def test_setup_needs_an_admin(hass, hass_ws_client, hass_admin_user, main) -> None:
    hass_admin_user.groups = []
    client = await hass_ws_client(hass)
    for message in (
        {"type": "openvoicedisplay/setup"},
        {"type": "openvoicedisplay/setup/agent", "entity_id": AGENT},
        {"type": "openvoicedisplay/setup/speech"},
    ):
        await client.send_json_auto_id(message)
        assert (await client.receive_json())["error"]["code"] == "unauthorized"


# agent ---------------------------------------------------------------------------------------


async def test_agent_missing_without_any_agent_links_to_adding_one(hass, client) -> None:
    row = (await rows(client))["agent"]
    assert row["state"] == "missing"
    assert text_of(row) == "setup.agent.none"
    assert row["action"]["href"] == "/config/integrations/dashboard"
    assert row["action"]["text"] == "setup.action.add_integration"


async def test_agent_missing_with_agents_offers_a_choice_without_the_built_in_one(
    hass, client
) -> None:
    hass.states.async_set("conversation.home_assistant", "unknown")
    hass.states.async_set(AGENT, "unknown", {"friendly_name": "GPT"})
    row = (await rows(client))["agent"]
    assert text_of(row) == "setup.agent.unset"
    assert row["action"]["id"] == "choose"
    assert row["action"]["choices"] == [{"id": AGENT, "name": "GPT"}]


@pytest.mark.parametrize("options", [{CONF_MAIN_AGENT: AGENT}])
async def test_agent_done_when_set_and_api_ticked(hass, client) -> None:
    hass.states.async_set(AGENT, "unknown", {"friendly_name": "GPT"})
    with patch.object(setup_page, "llm_api_active", return_value=True):
        row = (await rows(client))["agent"]
    assert row["state"] == "done"
    assert row["lines"][0]["values"] == {"name": "GPT"}
    assert row["action"] is None


@pytest.mark.parametrize("options", [{CONF_MAIN_AGENT: AGENT}])
async def test_agent_with_unticked_api_links_to_its_integration(hass, client) -> None:
    config = MockConfigEntry(domain="gpt_integration")
    config.add_to_hass(hass)
    from homeassistant.helpers import entity_registry as er

    er.async_get(hass).async_get_or_create(
        "conversation", "gpt_integration", "a", suggested_object_id="gpt", config_entry=config
    )
    hass.states.async_set(AGENT, "unknown")
    with patch.object(setup_page, "llm_api_active", return_value=False):
        row = (await rows(client))["agent"]
    assert row["state"] == "missing"
    assert text_of(row) == "setup.agent.api_missing"
    assert row["action"]["href"] == "/config/integrations/integration/gpt_integration"


@pytest.mark.parametrize("options", [{CONF_MAIN_AGENT: AGENT}])
async def test_agent_that_no_longer_exists_is_missing(hass, client) -> None:
    row = (await rows(client))["agent"]
    assert row["state"] == "missing"
    assert text_of(row) == "setup.agent.none"


async def test_setting_the_agent_saves_the_option_and_returns_the_rows(hass, client, main) -> None:
    hass.states.async_set(AGENT, "unknown")
    with patch.object(setup_page, "llm_api_active", return_value=True):
        result = await rows(client, "openvoicedisplay/setup/agent", entity_id=AGENT)
    assert main.options[CONF_MAIN_AGENT] == AGENT
    assert result["agent"]["state"] == "done"


@pytest.mark.parametrize(
    "entity_id", ["conversation.home_assistant", "conversation.nope", "light.x"]
)
async def test_setting_an_invalid_agent_is_refused(hass, client, main, entity_id) -> None:
    hass.states.async_set("conversation.home_assistant", "unknown")
    hass.states.async_set("light.x", "on")
    await client.send_json_auto_id({"type": "openvoicedisplay/setup/agent", "entity_id": entity_id})
    assert (await client.receive_json())["error"]["code"] == "invalid_agent"
    assert CONF_MAIN_AGENT not in main.options


# speech --------------------------------------------------------------------------------------


def engine(*languages, voice=None):
    return SimpleNamespace(
        supported_languages=list(languages),
        async_get_supported_voices=lambda language: (
            [SimpleNamespace(voice_id=voice)] if voice else []
        ),
    )


@pytest.fixture
async def pipeline(hass, main):
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "assist_pipeline", {})
    from homeassistant.components.assist_pipeline import async_get_pipeline, async_update_pipeline

    current = async_get_pipeline(hass)
    await async_update_pipeline(hass, current, stt_engine=None, tts_engine=None)
    return current.id


def engines(monkeypatch, hass, stts: dict, ttss: dict) -> None:
    """Fake speech entities: {entity_id: engine}."""
    for entity_id in (*stts, *ttss):
        hass.states.async_set(entity_id, "unknown")
    monkeypatch.setattr(stt, "async_get_speech_to_text_entity", lambda h, e: stts.get(e))
    monkeypatch.setattr(tts, "get_engine_instance", lambda h, e: ttss.get(e))


def current(hass):
    from homeassistant.components.assist_pipeline import async_get_pipeline

    return async_get_pipeline(hass)


async def test_speech_missing_without_assist(hass, client) -> None:
    row = (await rows(client))["speech"]
    assert row["state"] == "missing"
    assert text_of(row) == "setup.speech.no_engine"
    assert row["action"]["href"] == "/config/voice-assistants/assistants"


async def test_speech_missing_without_engines_links_to_voice_assistants(
    hass, pipeline, client
) -> None:
    row = (await rows(client))["speech"]
    assert texts_of(row) == [
        "setup.speech.stt_missing",
        "setup.speech.tts_missing",
        "setup.speech.no_engine",
    ]


async def test_speech_done_with_both_engines(hass, pipeline, client) -> None:
    from homeassistant.components.assist_pipeline import async_update_pipeline

    await async_update_pipeline(
        hass,
        current(hass),
        stt_engine="stt.a",
        stt_language="en",
        tts_engine="tts.a",
        tts_language="en",
    )
    row = (await rows(client))["speech"]
    assert row["state"] == "done" and row["action"] is None


async def test_speech_fill_uses_the_engine_of_the_main_agent_before_the_first_one(
    hass, pipeline, client, main, monkeypatch
) -> None:
    from homeassistant.helpers import entity_registry as er

    language = current(hass).language
    registry = er.async_get(hass)
    for domain in ("stt", "tts"):
        for platform in ("alpha", "openai"):
            registry.async_get_or_create(domain, platform, "x", suggested_object_id=platform)
    registry.async_get_or_create("conversation", "openai", "c", suggested_object_id="gpt")
    engines(
        monkeypatch,
        hass,
        {"stt.alpha": engine(language), "stt.openai": engine(language)},
        {"tts.alpha": engine(language, voice="v0"), "tts.openai": engine(language, voice="nova")},
    )
    hass.config_entries.async_update_entry(main, options={CONF_MAIN_AGENT: AGENT})
    hass.states.async_set(AGENT, "unknown")
    row = (await rows(client))["speech"]
    assert texts_of(row) == ["setup.speech.stt_missing", "setup.speech.tts_missing"]
    assert row["action"]["id"] == "recommended"
    result = await rows(client, "openvoicedisplay/setup/speech")
    assert result["speech"]["state"] == "done"
    saved = current(hass)
    assert (saved.stt_engine, saved.tts_engine, saved.tts_voice) == (
        "stt.openai",
        "tts.openai",
        "nova",
    )


async def test_speech_fill_prefers_openvoicedisplay_own_engine(
    hass, pipeline, client, monkeypatch
) -> None:
    from homeassistant.helpers import entity_registry as er

    language = current(hass).language
    registry = er.async_get(hass)
    registry.async_get_or_create("stt", "alpha", "x", suggested_object_id="alpha")
    registry.async_get_or_create("stt", DOMAIN, "x", suggested_object_id="openvoicedisplay")
    engines(
        monkeypatch,
        hass,
        {"stt.alpha": engine(language), "stt.openvoicedisplay": engine(language)},
        {},
    )
    row = (await rows(client))["speech"]
    assert texts_of(row) == ["setup.speech.stt_missing", "setup.speech.tts_missing"]
    await rows(client, "openvoicedisplay/setup/speech")
    assert current(hass).stt_engine == "stt.openvoicedisplay"
    assert current(hass).tts_engine is None  # nothing to fill it with
    assert (await rows(client))["speech"]["state"] == "missing"


async def test_speech_fill_keeps_a_set_engine_and_fills_the_missing_part(
    hass, pipeline, client, monkeypatch
) -> None:
    from homeassistant.components.assist_pipeline import async_update_pipeline

    language = current(hass).language
    engines(monkeypatch, hass, {"stt.new": engine(language)}, {"tts.new": engine(language)})
    await async_update_pipeline(
        hass, current(hass), stt_engine="stt.mine", stt_language=language, tts_engine=None
    )
    row = (await rows(client))["speech"]
    assert texts_of(row) == ["setup.speech.in_use", "setup.speech.tts_missing"]
    await rows(client, "openvoicedisplay/setup/speech")
    saved = current(hass)
    assert (saved.stt_engine, saved.stt_language) == ("stt.mine", language)
    assert saved.tts_engine == "tts.new"


async def test_speech_fill_skips_engines_without_the_pipeline_language(
    hass, pipeline, client, monkeypatch
) -> None:
    engines(monkeypatch, hass, {"stt.other": engine("zz")}, {})
    await client.send_json_auto_id({"type": "openvoicedisplay/setup/speech"})
    assert (await client.receive_json())["error"]["code"] == "no_engine"


# speech in the household language ---------------------------------------------------------------


@pytest.fixture
async def german_house(hass, pipeline):
    """A German household whose preferred pipeline is English (as Home Assistant created it)."""
    from homeassistant.components.assist_pipeline import async_update_pipeline

    await async_update_pipeline(
        hass,
        current(hass),
        language="en",
        conversation_language="en",
        stt_engine="stt.whisper",
        stt_language="en",
        tts_engine="tts.piper",
        tts_language="en",
        tts_voice="en_voice",
    )
    hass.config.language = "de"


def german_engines(monkeypatch, hass) -> None:
    engines(
        monkeypatch,
        hass,
        {"stt.whisper": engine("en", "de")},
        {"tts.piper": engine("en", "de", voice="de_voice")},
    )


async def test_english_speech_in_a_german_house_is_not_done(
    hass, german_house, client, monkeypatch
) -> None:
    german_engines(monkeypatch, hass)
    row = (await rows(client))["speech"]
    assert row["state"] == "missing"
    assert texts_of(row) == [
        "setup.speech.in_use",
        "setup.speech.pipeline_language",
        "setup.speech.stt_language",
        "setup.speech.tts_language",
    ]
    assert row["lines"][2]["values"] == {"set_language": "en", "language": "de"}
    assert row["action"]["id"] == "recommended"


async def test_recommended_fill_uses_the_household_language_everywhere(
    hass, german_house, client, monkeypatch
) -> None:
    german_engines(monkeypatch, hass)
    result = await rows(client, "openvoicedisplay/setup/speech")
    assert result["speech"]["state"] == "done"
    saved = current(hass)
    assert (saved.language, saved.conversation_language) == ("de", "de")  # the agent too
    assert (saved.stt_engine, saved.stt_language) == ("stt.whisper", "de")
    assert (saved.tts_engine, saved.tts_language, saved.tts_voice) == (
        "tts.piper",
        "de",
        "de_voice",
    )


async def test_a_german_pipeline_with_an_english_agent_is_not_done(
    hass, german_house, client, monkeypatch
) -> None:
    from homeassistant.components.assist_pipeline import async_update_pipeline

    german_engines(monkeypatch, hass)
    await async_update_pipeline(
        hass, current(hass), language="de", stt_language="de", tts_language="de"
    )
    row = (await rows(client))["speech"]
    assert texts_of(row) == ["setup.speech.in_use", "setup.speech.pipeline_language"]
    assert row["lines"][1]["values"] == {"set_language": "en", "language": "de"}


async def test_the_voice_of_the_household_language_is_preferred(
    hass, pipeline, client, monkeypatch
) -> None:
    hass.config.language = "de"
    engines(
        monkeypatch,
        hass,
        {"stt.de": engine("de")},
        {"tts.mute": engine("de"), "tts.voiced": engine("de", voice="de_voice")},
    )
    await rows(client, "openvoicedisplay/setup/speech")
    assert (current(hass).tts_engine, current(hass).tts_voice) == ("tts.voiced", "de_voice")


async def test_openvoicedisplay_language_setting_wins_over_the_one_of_home_assistant(
    hass, pipeline, client, main, monkeypatch
) -> None:
    german_engines(monkeypatch, hass)
    hass.config_entries.async_update_entry(main, options={CONF_LANGUAGE: "de"})
    assert (await rows(client))["speech"]["state"] == "missing"  # the pipeline is not German


async def test_an_engine_without_the_household_language_is_replaced(
    hass, german_house, client, monkeypatch
) -> None:
    engines(
        monkeypatch,
        hass,
        {"stt.whisper": engine("en"), "stt.de": engine("de")},
        {"tts.piper": engine("en", "de", voice="de_voice")},
    )
    row = (await rows(client))["speech"]
    assert "setup.speech.stt_unsupported" in texts_of(row)
    await rows(client, "openvoicedisplay/setup/speech")
    assert current(hass).stt_engine == "stt.de"
    assert current(hass).stt_language == "de"


async def test_an_unsupported_engine_without_a_replacement_links_to_voice_assistants(
    hass, german_house, client, monkeypatch
) -> None:
    engines(monkeypatch, hass, {"stt.whisper": engine("en")}, {"tts.piper": engine("en")})
    row = (await rows(client))["speech"]
    assert row["action"]["id"] == "recommended"  # the pipeline language alone can be fixed
    row = (await rows(client, "openvoicedisplay/setup/speech"))["speech"]
    assert texts_of(row)[-1] == "setup.speech.no_engine"
    assert row["lines"][-1]["values"] == {"language": "de"}
    assert row["action"]["href"] == "/config/voice-assistants/assistants"


# which recogniser, and a stronger one ------------------------------------------------------------


def openai_present(hass) -> None:
    from homeassistant.config_entries import ConfigEntryState

    entry = MockConfigEntry(domain="openai_conversation")
    entry.add_to_hass(hass)
    entry.mock_state(hass, ConfigEntryState.LOADED)


async def test_done_names_the_recogniser_and_the_speaker(hass, pipeline, client) -> None:
    from homeassistant.components.assist_pipeline import async_update_pipeline

    language = current(hass).language
    hass.states.async_set("stt.whisper", "unknown", {"friendly_name": "faster-whisper"})
    hass.states.async_set("tts.piper", "unknown", {"friendly_name": "Piper"})
    await async_update_pipeline(
        hass,
        current(hass),
        stt_engine="stt.whisper",
        stt_language=language,
        tts_engine="tts.piper",
        tts_language=language,
    )
    row = (await rows(client))["speech"]
    assert row["state"] == "done"
    assert row["lines"][0] == {
        "text": "setup.speech.done",
        "values": {"stt": "faster-whisper", "tts": "Piper"},
    }


async def test_a_working_local_recogniser_is_not_green_while_openai_is_there(
    hass, pipeline, client
) -> None:
    from homeassistant.components.assist_pipeline import async_update_pipeline

    language = current(hass).language
    openai_present(hass)
    await async_update_pipeline(
        hass,
        current(hass),
        stt_engine="stt.whisper",
        stt_language=language,
        tts_engine="tts.piper",
        tts_language=language,
    )
    row = (await rows(client))["speech"]
    assert row["state"] == "optional"  # works, but there is a better way: never "done"
    assert texts_of(row) == ["setup.speech.in_use", "setup.speech.stt_upgrade"]
    assert row["action"]["id"] == "recommended"
    assert current(hass).stt_engine == "stt.whisper"  # nothing changed by looking


async def test_recommended_switches_openvoicedisplay_speech_to_openai(
    hass, pipeline, client, main
) -> None:
    from homeassistant.components.assist_pipeline import async_update_pipeline

    language = current(hass).language
    openai_present(hass)
    await async_update_pipeline(
        hass,
        current(hass),
        stt_engine="stt.whisper",
        stt_language=language,
        tts_engine="tts.piper",
        tts_language=language,
    )
    result = await rows(client, "openvoicedisplay/setup/speech")
    assert main.options["speech"] is True and main.options["speech_backend"] == "openai_streaming"
    saved = current(hass)
    assert saved.stt_engine == "stt.openvoicedisplay_speech"
    assert saved.stt_language == language
    assert result["speech"]["state"] == "done"


@pytest.mark.parametrize(
    "entity", ["stt.openvoicedisplay_speech", "stt.openvoicedisplay_speech_long_commands"]
)
async def test_either_own_speech_entity_with_openai_counts_as_upgraded(
    hass, pipeline, client, main, entity
) -> None:
    from homeassistant.components.assist_pipeline import async_update_pipeline

    language = current(hass).language
    openai_present(hass)
    hass.config_entries.async_update_entry(
        main, options={"speech": True, "speech_backend": "openai_streaming"}
    )
    await hass.config_entries.async_reload(main.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(entity), "the entity ids of the two own entities"
    await async_update_pipeline(
        hass,
        current(hass),
        stt_engine=entity,
        stt_language=language,
        tts_engine="tts.piper",
        tts_language=language,
    )
    row = (await rows(client))["speech"]
    assert "setup.speech.stt_upgrade" not in texts_of(row)
    assert row["state"] == "done"


async def test_a_language_mismatch_is_never_done_even_with_openai(
    hass, german_house, client, monkeypatch
) -> None:
    german_engines(monkeypatch, hass)
    openai_present(hass)
    row = (await rows(client))["speech"]
    assert row["state"] == "missing"


# voice AI ---------------------------------------------------------------------------------------


@pytest.fixture
async def voice(hass, pipeline, main):
    """An AI chosen as main agent while the pipeline answers with the built-in one."""
    hass.states.async_set(
        "conversation.home_assistant", "unknown", {"friendly_name": "Home Assistant"}
    )
    hass.states.async_set(AGENT, "unknown", {"friendly_name": "GPT"})
    hass.config_entries.async_update_entry(main, options={CONF_MAIN_AGENT: AGENT})
    return current(hass)


async def test_voice_agent_row_says_the_voice_uses_another_ai(hass, voice, client) -> None:
    row = (await rows(client))["voice_agent"]
    assert row["state"] == "missing"
    assert row["lines"][0] == {
        "text": "setup.voice_agent.other",
        "values": {"name": "GPT", "current": "Home Assistant"},
    }
    assert row["action"] == {
        "id": "voice_agent",
        "text": "setup.action.voice_agent",
        "values": {"name": "GPT"},
    }
    assert current(hass).conversation_engine != AGENT  # reading the page changes nothing


async def test_voice_agent_fill_sets_the_conversation_engine(hass, voice, client) -> None:
    result = await rows(client, "openvoicedisplay/setup/voice_agent")
    assert current(hass).conversation_engine == AGENT
    assert (result["voice_agent"]["state"], result["voice_agent"]["action"]) == ("done", None)


async def test_voice_agent_uses_the_pipeline_a_device_selects(
    hass, voice, client, satellite
) -> None:
    from homeassistant.components.assist_pipeline.const import DOMAIN as ASSIST
    from homeassistant.helpers import entity_registry as er

    store = hass.data[ASSIST].pipeline_store
    settings = {k: v for k, v in current(hass).to_json().items() if k != "id"}
    await store.async_create_item({**settings, "name": "Mine", "conversation_engine": AGENT})
    MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        title="Tablet",
        data={CONF_SATELLITE: satellite.satellite},
    ).add_to_hass(hass)
    select = er.async_get(hass).async_get_or_create(
        "select",
        "vaca",
        "SAT1-pipeline",
        device_id=satellite.device_id,
        suggested_object_id="tablet_pipeline",
        translation_key="pipeline",
    )
    hass.states.async_set(select.entity_id, "Mine")
    assert (await rows(client))["voice_agent"]["state"] == "done"  # preferred one is not used
    hass.states.async_set(select.entity_id, "preferred")
    assert (await rows(client))["voice_agent"]["state"] == "missing"


async def test_voice_agent_row_is_absent_without_an_ai(hass, pipeline, client) -> None:
    assert "voice_agent" not in await rows(client)
    await client.send_json_auto_id({"type": "openvoicedisplay/setup/voice_agent"})
    assert (await client.receive_json())["error"]["code"] == "no_agent"


# devices and extras ---------------------------------------------------------------------------


async def test_devices_missing_without_one(hass, client) -> None:
    row = (await rows(client))["devices"]
    assert row["state"] == "missing"
    assert text_of(row) == "setup.devices.none"
    assert row["action"]["href"] == "#add-device"


async def test_devices_list_area_and_availability(hass, client, satellite) -> None:
    area = ar.async_get(hass).async_create("Kitchen")
    dr.async_get(hass).async_update_device(satellite.device_id, area_id=area.id)
    dr.async_get(hass).async_update_device(satellite.device_id, name_by_user="Tablet")
    MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        title="Old name",
        data={CONF_SATELLITE: satellite.satellite},
    ).add_to_hass(hass)
    other = MockConfigEntry(
        domain=DOMAIN, unique_id="dev2", title="Hall", data={CONF_SATELLITE: "assist_satellite.x"}
    )
    other.add_to_hass(hass)
    hass.states.async_set("assist_satellite.x", "unavailable")
    row = (await rows(client))["devices"]
    assert row["state"] == "done"
    assert row["action"] is None
    assert [(line["text"], line["values"]["name"]) for line in row["lines"]] == [
        ("setup.devices.ready", "Tablet · Kitchen"),
        ("setup.devices.offline", "Hall"),
    ]


async def test_devices_offers_discovered_satellites(hass, client, satellite) -> None:
    flow = {"context": {"title_placeholders": {"name": "Voice PE"}}}
    flows = hass.config_entries.flow
    with patch.object(flows, "async_progress_by_handler", return_value=[flow]):
        row = (await rows(client))["devices"]
    assert row["lines"][-1] == {"text": "setup.devices.discovered", "values": {"name": "Voice PE"}}
    assert row["action"] == {"id": "link", "text": "setup.action.add", "href": "#add-device"}


async def test_extras_optional_until_weather_or_calendars_exist(hass, client, main) -> None:
    row = (await rows(client))["extras"]
    assert (row["state"], text_of(row)) == ("optional", "setup.extras.none")
    hass.states.async_set("weather.home", "sunny", {"friendly_name": "Forecast"})
    row = (await rows(client))["extras"]
    assert texts_of(row) == ["setup.extras.weather"]  # no "calendars 0"
    assert row["lines"][0]["values"] == {"weather": "Forecast"}
    hass.states.async_set("calendar.a", "off")
    hass.states.async_set("calendar.b", "off")
    row = (await rows(client))["extras"]
    assert row["state"] == "done"
    assert texts_of(row) == ["setup.extras.weather", "setup.extras.calendars"]
    assert row["lines"][1]["values"] == {"calendars": 2}


async def test_extras_change_opens_the_weather_and_calendar_pages(hass, client, main) -> None:
    action = (await rows(client))["extras"]["action"]
    assert action["id"] == "choose"
    assert [(c["text"], c["href"]) for c in action["choices"]] == [
        ("setup.extras.weather_page", f"#settings/{main.entry_id}/modules/weather"),
        ("setup.extras.calendars_page", f"#settings/{main.entry_id}/modules/calendars"),
    ]


# features and what they lack ---------------------------------------------------------------------


async def test_features_row_names_what_is_on_and_off_with_one_link(hass, client, main) -> None:
    row = (await rows(client))["features"]
    assert row["lines"][0]["text"] == "setup.features.none_on"
    assert row["lines"][1]["text"] == "setup.features.off"
    assert "Display with answers" in row["lines"][1]["values"]["names"]  # off by default
    assert row["action"]["href"] == f"#settings/{main.entry_id}/modules"
    hass.config_entries.async_update_entry(main, options={CONF_MEMORY: True})
    row = (await rows(client))["features"]
    assert row["lines"][0] == {"text": "setup.features.on", "values": {"names": "Memory"}}
    assert "Memory" not in row["lines"][1]["values"]["names"]


@pytest.mark.parametrize("options", [{CONF_MEMORY: True}])
async def test_a_feature_without_an_ai_task_is_listed_with_the_setting(hass, client, main) -> None:
    row = (await rows(client))["needs"]
    assert row["state"] == "missing"
    assert row["lines"][0] == {"text": "setup.needs.ai_task", "values": {"feature": "Memory"}}
    assert row["action"]["href"] == f"#settings/{main.entry_id}/assistant"


async def test_the_features_row_lists_only_features_with_a_page(hass, client) -> None:
    from custom_components.openvoicedisplay.assistant.modules import option_sections

    row = (await rows(client))["features"]
    names = row["lines"][1]["values"]["names"].split(", ")
    pages = {s.step for _, s in option_sections(hass) if s.step}
    assert len(names) == len([1 for m, s in option_sections(hass) if m.option and s.step])
    assert pages and all(name[0].isupper() and "_" not in name for name in names)


async def test_texts_the_integration_translates_follow_the_panel_language(
    hass, client, main
) -> None:
    hass.config_entries.async_update_entry(main, options={CONF_MEMORY: True})
    english = (await rows(client))["features"]
    german = (await rows(client, language="de"))["features"]
    assert english["lines"][0]["values"]["names"] == "Memory"
    assert german["lines"][0]["values"]["names"] == "Gedächtnis"  # german-ok


async def test_the_needs_row_is_absent_when_nothing_lacks_anything(hass, client) -> None:
    assert "needs" not in await rows(client)


@pytest.mark.parametrize("options", [{CONF_WEB_SEARCH: True}])
async def test_a_need_of_a_module_is_listed(hass, client, main) -> None:
    row = (await rows(client))["needs"]
    assert row["lines"][0]["values"]["feature"] == "Web search"
    assert "search" in row["lines"][0]["values"]["text"]
    assert row["action"]["href"] == f"#settings/{main.entry_id}/assistant"


def test_every_text_key_of_the_rows_exists_in_both_panel_languages() -> None:
    import json
    import re
    from pathlib import Path

    source = Path(setup_page.__file__).read_text()
    keys = {f"setup.{k}" for k in re.findall(r'_line\(\s*f?"([a-z_.]+)"', source)}
    keys |= {f"setup.action.{k}" for k in re.findall(r'_link\(\s*"([a-z_]+)"', source)}
    keys |= {"setup.action.recommended", "setup.action.choose_agent", "setup.action.voice_agent"}
    keys |= {
        f"setup.speech.{p}"
        for p in (
            "pipeline_language",
            "stt_upgrade",
            "in_use",
            *(
                f"{kind}_{what}"
                for kind in ("stt", "tts")
                for what in ("missing", "language", "unsupported")
            ),
        )
    }
    keys |= {f"setup.extras.{p}_page" for p in ("weather", "calendars")}
    keys |= {
        f"setup.title.{k}"
        for k in ("agent", "voice_agent", "speech", "devices", "extras", "features", "needs")
    }
    assert len(keys) > 15
    for language in ("de", "en"):
        table = json.loads(
            Path(f"custom_components/openvoicedisplay/frontend/texts/{language}.json").read_text()
        )
        assert keys <= set(table), keys - set(table)
