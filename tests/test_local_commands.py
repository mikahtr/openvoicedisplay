"""Local device commands: shipped sentence templates, written as custom sentences, matched by HA."""

import json
from pathlib import Path

import pytest
from hassil import Intents
from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import chat_session
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.openvoicedisplay import resources
from custom_components.openvoicedisplay.assistant.local_commands import setup as lc
from custom_components.openvoicedisplay.assistant.local_commands.const import CONF_LOCAL_COMMANDS
from custom_components.openvoicedisplay.const import DOMAIN

FILE = f"{DOMAIN}_local_commands.yaml"


@pytest.fixture(autouse=True)
def own_config_dir(hass: HomeAssistant, tmp_path: Path) -> None:
    """The shared test config folder must not collect custom sentences from other tests."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "configuration.yaml").write_text("")


def _file(hass: HomeAssistant, language: str) -> Path:
    return Path(hass.config.path("custom_sentences", language, FILE))


async def _home(hass: HomeAssistant, language: str) -> tuple[list, list]:
    """Entities with invented names; returns the recorded light and scene calls."""
    hass.config.language = language
    for component in ("homeassistant", "conversation", "light", "scene"):
        assert await async_setup_component(hass, component, {})
    areas = ar.async_get(hass)
    kitchen, bedroom = areas.async_create("Küche"), areas.async_create("Schlafzimmer")  # german-ok
    registry = er.async_get(hass)

    def add(entity_id: str, name: str, area, exposed: bool = True) -> None:
        domain, object_id = entity_id.split(".")
        entry = registry.async_get_or_create(
            domain, "t", object_id, suggested_object_id=object_id, original_name=name
        )
        registry.async_update_entity(entry.entity_id, area_id=area.id)
        attributes = {"friendly_name": name}
        if domain == "light":
            attributes["supported_color_modes"] = ["brightness"]
        hass.states.async_set(entry.entity_id, "off", attributes)
        async_expose_entity(hass, "conversation", entry.entity_id, exposed)

    names = {
        "de": ("Regal", "Nachttisch", "Entspannung", "Spiegel", "Gute Nacht"),  # german-ok
        "en": ("Shelf", "Bedside", "Relax", "Mirror", "Good night"),
    }[language]
    add("light.shelf", names[0], bedroom)
    add("light.bedside", names[1], bedroom)
    add("scene.relax", names[2], bedroom)
    add("script.night", names[4], bedroom)
    add("light.mirror_a", names[3], kitchen)  # same name twice: ambiguous
    add("light.mirror_b", names[3], bedroom)
    add("light.hidden", "Keller", bedroom, exposed=False)  # german-ok
    add("light.kitchen_lamp", "Kochfeld", kitchen)  # german-ok
    assert await async_setup_component(hass, "homeassistant", {})
    return async_mock_service(hass, "light", "turn_on"), async_mock_service(
        hass, "scene", "turn_on"
    )


async def _say(hass: HomeAssistant, text: str, language: str, device_id: str | None = None):
    user_input = conversation.ConversationInput(
        text=text,
        context=None,
        conversation_id=None,
        device_id=device_id,
        satellite_id=None,
        language=language,
        agent_id="conversation.home_assistant",
    )
    with (
        chat_session.async_get_chat_session(hass, None) as session,
        conversation.async_get_chat_log(hass, session, user_input) as log,
    ):
        return await conversation.async_handle_intents(hass, user_input, log)


async def _install(hass: HomeAssistant, language: str) -> tuple[list, list]:
    calls = await _home(hass, language)
    await lc.LocalCommands(hass).async_setup()
    return calls


async def _satellite(hass: HomeAssistant, area_name: str) -> str:
    """A voice satellite device placed in the named area; returns its device id."""
    area = next(a for a in ar.async_get(hass).areas.values() if a.name == area_name)
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    device = registry.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("t", "s")})
    return registry.async_update_device(device.id, area_id=area.id).id


@pytest.mark.parametrize(
    ("text", "entity"),
    [
        ("Regallicht an", "light.shelf"),  # german-ok
        ("schalte das Regallicht an", "light.shelf"),  # german-ok
        ("mach Regal licht an", "light.shelf"),  # german-ok
        ("Regallampe an", "light.shelf"),  # german-ok
        ("schalte das Regallicht im Schlafzimmer an", "light.shelf"),  # german-ok
        ("setze das Nachttischlicht auf 30%", "light.bedside"),  # german-ok
    ],
)
async def test_german_light_phrases_run_locally(
    hass: HomeAssistant, text: str, entity: str
) -> None:
    on, _ = await _install(hass, "de")
    assert await _say(hass, text, "de") is not None
    assert len(on) == 1 and on[0].data["entity_id"] in (entity, [entity])


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("Regallicht an", "Regal eingeschaltet"),  # german-ok
        ("Regallicht aus", "Regal ausgeschaltet"),  # german-ok
        ("schalte das Regallicht im Schlafzimmer an", "Licht eingeschaltet"),  # german-ok
        ("Entspannungslicht", "Entspannung aktiviert"),  # german-ok
        ("Küchenlicht an", "Licht eingeschaltet"),  # german-ok
        ("setze das Nachttischlicht auf 30%", "Helligkeit eingestellt"),  # german-ok
    ],
)
async def test_german_responses_are_spoken(hass: HomeAssistant, text: str, spoken: str) -> None:
    await _install(hass, "de")
    response = await _say(hass, text, "de")
    assert response is not None and response.speech["plain"]["speech"] == spoken


async def test_german_scene_and_area_phrases(hass: HomeAssistant) -> None:
    on, scenes = await _install(hass, "de")
    assert await _say(hass, "Entspannungslicht", "de") is not None  # german-ok
    assert scenes[0].data["entity_id"] == ["scene.relax"]
    assert await _say(hass, "Küchenlicht an", "de") is not None  # german-ok
    assert {e for c in on for e in c.data["entity_id"]} >= {"light.kitchen_lamp"}


async def test_brightness_value_is_passed(hass: HomeAssistant) -> None:
    on, _ = await _install(hass, "de")
    await _say(hass, "setze das Nachttischlicht auf 30%", "de")  # german-ok
    assert on[0].data == {"entity_id": "light.bedside", "brightness_pct": 30}


@pytest.mark.parametrize(
    "text",
    [
        "Spiegellicht an",  # shared name: the LLM answers  # german-ok
        "schalte das Kellerlicht an",  # not exposed  # german-ok
        "Wohnzimmerlicht an",  # no such device  # german-ok
        "schalte den Fernseher an",  # german-ok
        "wie warm ist es im Regal",  # german-ok
        "Regal licht",  # no command: not ours  # german-ok
        "erzähl mir was über das Licht",  # german-ok
        "mach das Regal heller",  # german-ok
        "ist das Regallicht an",  # german-ok
        "Licht aus, Wecker brauch ich nicht",  # german-ok
    ],
)
async def test_german_phrases_that_must_reach_the_llm(hass: HomeAssistant, text: str) -> None:
    on, scenes = await _install(hass, "de")
    assert await _say(hass, text, "de") is None
    assert on == [] and scenes == []


@pytest.mark.parametrize("language", resources.languages_with("local_commands"))
def test_templates_parse_and_have_examples(language: str) -> None:
    sentences = lc.build_sentences(language)
    assert Intents.from_dict(sentences).intents
    groups = resources.lang_data(language, "local_commands")["groups"]
    assert all("{name}" in e for g in groups for e in g.get("examples", []))


def test_languages_are_discovered_from_data() -> None:
    assert {"de", "en"} <= set(resources.languages_with("local_commands"))


async def test_setup_writes_once_and_reloads_only_on_change(hass: HomeAssistant) -> None:
    await _home(hass, "de")
    reloads = async_mock_service(hass, "conversation", "reload")
    module = lc.LocalCommands(hass)
    await module.async_setup()
    assert _file(hass, "de").is_file() and _file(hass, "en").is_file()
    assert len(reloads) == 1
    await module.async_setup()
    assert len(reloads) == 1  # same content: nothing to do


async def test_invalid_template_is_not_written(
    hass: HomeAssistant, monkeypatch, caplog: pytest.LogCaptureFixture
) -> None:
    await _home(hass, "de")
    real = resources.lang_data

    def broken(language, section):
        data = json.loads(json.dumps(real(language, section)))
        data["groups"][0]["sentences"] = ["(unclosed {name}"]
        return data

    monkeypatch.setattr(lc, "lang_data", broken)
    await lc.LocalCommands(hass).async_setup()
    assert not _file(hass, "de").exists()
    assert "invalid" in caplog.text


async def test_remove_deletes_only_our_files(hass: HomeAssistant) -> None:
    await _home(hass, "de")
    other = Path(hass.config.path("custom_sentences", "de", "mine.yaml"))
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text("language: de\n")
    await lc.LocalCommands(hass).async_setup()
    await lc.async_remove_files(hass)
    assert not _file(hass, "de").exists() and other.exists()


async def test_option_switches_the_module(hass: HomeAssistant) -> None:
    await _home(hass, "de")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", options={CONF_LOCAL_COMMANDS: True}
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _file(hass, "de").is_file()
    hass.config_entries.async_update_entry(entry, options={CONF_LOCAL_COMMANDS: False})
    await hass.async_block_till_done()
    assert not _file(hass, "de").exists()


async def test_report_lists_what_matches(hass: HomeAssistant) -> None:
    await _install(hass, "de")
    rows = await lc.async_report(hass, "de")
    shelf = next(r for r in rows if r["entity_id"] == "light.shelf")
    assert shelf["name"] == "Regal"  # german-ok
    assert all(p["local"] for p in shelf["phrases"]) and shelf["phrases"]
    mirror = next(r for r in rows if r["entity_id"] == "light.mirror_a")
    assert mirror["shared_name"] is True
    assert "light.hidden" not in {r["entity_id"] for r in rows}
    scene = next(r for r in rows if r["entity_id"] == "scene.relax")
    assert [p["local"] for p in scene["phrases"]] == [True]


@pytest.mark.parametrize(
    "sentence", ["{name} <lc_missing>", "{colour} (an|ein)", "(unclosed {name}"]
)
async def test_undefined_rule_or_unknown_list_is_never_written(
    hass: HomeAssistant, monkeypatch, sentence: str
) -> None:
    await _home(hass, "de")
    real = resources.lang_data

    def broken(language, section):
        data = json.loads(json.dumps(real(language, section)))
        data["groups"][0]["sentences"].append(sentence)
        return data

    monkeypatch.setattr(lc, "lang_data", broken)
    await lc.LocalCommands(hass).async_setup()
    assert not _file(hass, "de").exists()


async def test_write_is_atomic_and_leaves_nothing_behind(hass: HomeAssistant, monkeypatch) -> None:
    await _home(hass, "de")
    replaced = []
    real = lc.os.replace
    monkeypatch.setattr(lc.os, "replace", lambda a, b: (replaced.append(a), real(a, b)))
    await lc.LocalCommands(hass).async_setup()
    assert len(replaced) == 2 and not str(replaced[0]).endswith(".yaml")
    assert [p.name for p in _file(hass, "de").parent.iterdir()] == [FILE]


async def test_foreign_file_with_our_name_is_not_touched(hass: HomeAssistant) -> None:
    await _home(hass, "de")
    path = _file(hass, "de")
    path.parent.mkdir(parents=True)
    path.write_text("language: de\n")  # no header: not ours
    await lc.LocalCommands(hass).async_setup()
    await lc.async_remove_files(hass)
    assert path.read_text() == "language: de\n"


async def test_neighbouring_user_file_is_untouched(hass: HomeAssistant) -> None:
    await _home(hass, "de")
    other = Path(hass.config.path("custom_sentences", "de", "openvoicedisplay_confirm.yaml"))
    other.parent.mkdir(parents=True)
    other.write_text("language: de\n")
    await lc.LocalCommands(hass).async_setup()
    await lc.async_remove_files(hass)
    assert other.read_text() == "language: de\n"


async def test_removing_the_assistant_entry_removes_the_files(hass: HomeAssistant) -> None:
    await _home(hass, "de")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", options={CONF_LOCAL_COMMANDS: True}
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _file(hass, "de").is_file()
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not _file(hass, "de").exists()


async def test_report_skips_languages_without_data(hass: HomeAssistant) -> None:
    await _install(hass, "de")
    assert await lc.async_report(hass, "fr") == []


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Entspannungslicht", "scene"),  # german-ok
        ("bitte Entspannungslicht", "scene"),  # german-ok
        ("Entspannung an machen", "scene"),  # german-ok
        ("mach mal Entspannung an", "scene"),  # german-ok
        ("kannst du bitte Entspannung an machen", "scene"),  # german-ok
        ("Regallicht an machen", "light"),  # german-ok
        ("bitte Regallicht ausschalten", "light"),  # german-ok
        ("bitte Licht an", "area"),  # german-ok
        ("mach mal das Licht an", "area"),  # german-ok
        ("kannst du das Licht einschalten", "area"),  # german-ok
        ("Licht aus", "area"),  # german-ok
    ],
)
async def test_german_polite_scene_script_and_area_phrases_run_locally(
    hass: HomeAssistant, text: str, kind: str
) -> None:
    on, scenes = await _install(hass, "de")
    scripts = async_mock_service(hass, "script", "turn_on")
    off = async_mock_service(hass, "light", "turn_off")
    satellite = await _satellite(hass, "Schlafzimmer")  # german-ok
    assert await _say(hass, text, "de", satellite) is not None
    assert {"scene": scenes, "script": scripts}.get(kind, on + off)


@pytest.mark.parametrize(
    "text",
    [
        "Licht an",  # area word missing and no satellite: nothing to resolve  # german-ok
        "bitte Licht an",  # german-ok
        "Regal",  # a bare device name: question or command, left to the LLM  # german-ok
        "Spiegellicht an",  # shared name  # german-ok
        "Wohnzimmer",  # unknown name  # german-ok
        "mach mal Wohnzimmer an",  # german-ok
        "Entspannung wie spät",  # german-ok
    ],
)
async def test_german_phrases_without_a_clear_target_reach_the_llm(
    hass: HomeAssistant, text: str
) -> None:
    on, scenes = await _install(hass, "de")
    assert await _say(hass, text, "de") is None
    assert on == [] and scenes == []


async def test_satellite_area_is_the_default_target(hass: HomeAssistant) -> None:
    on, _ = await _install(hass, "de")
    satellite = await _satellite(hass, "Küche")  # german-ok
    await _say(hass, "bitte Licht an", "de", satellite)  # german-ok
    assert {e for c in on for e in c.data["entity_id"]} == {"light.kitchen_lamp", "light.mirror_a"}
