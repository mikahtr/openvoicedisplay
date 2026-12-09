"""Undo of the last voice command: what a satellite run changed, restored by
OpenVoiceDisplayUndo."""

from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.helpers import chat_session
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.assistant.command_history import CommandHistory
from custom_components.openvoicedisplay.assistant.llm_api import render_tail
from custom_components.openvoicedisplay.assistant.local_commands import setup as lc
from tests.assistant_data import fake_assistant_data


@pytest.fixture(autouse=True)
def own_config_dir(hass: HomeAssistant, tmp_path: Path) -> None:
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "configuration.yaml").write_text("")


@pytest.fixture
async def home(hass: HomeAssistant):
    """Three lights, a fan, a satellite on its own device; returns (history, device_id)."""
    for component in ("homeassistant", "conversation", "light"):
        assert await async_setup_component(hass, component, {})
    source = MockConfigEntry(domain="test")
    source.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=source.entry_id, identifiers={("test", "echo")}
    )
    er.async_get(hass).async_get_or_create(
        "assist_satellite", "test", "echo", device_id=device.id, suggested_object_id="echo"
    )
    for entity_id in ("light.shelf", "light.desk", "light.bedside", "fan.air"):
        hass.states.async_set(entity_id, "off")
        async_expose_entity(hass, "conversation", entity_id, True)
    history = CommandHistory(hass)
    history.start()
    fake_assistant_data(hass, command_history=history)
    local = lc.LocalCommands(hass)
    await local.async_setup()
    entry = MockConfigEntry(domain="openvoicedisplay")
    entry.add_to_hass(hass)
    local.register_undo(entry, history)
    return history, device.id


async def run(hass: HomeAssistant, changes: dict[str, str | tuple[str, dict]]) -> Context:
    """One satellite run: its listening state, then the changes it makes."""
    context = Context()
    hass.states.async_set("assist_satellite.echo", "listening", context=context)
    for entity_id, value in changes.items():
        state, attributes = value if isinstance(value, tuple) else (value, {})
        hass.states.async_set(entity_id, state, attributes, context=context)
    await hass.async_block_till_done()
    return context


async def say(hass: HomeAssistant, text: str, device_id: str, language: str = "de"):
    """A new satellite run that speaks `text`; HA's local intents answer or decline (None)."""
    context = await run(hass, {})
    user_input = conversation.ConversationInput(
        text=text,
        context=context,
        conversation_id=None,
        device_id=device_id,
        satellite_id="assist_satellite.echo",
        language=language,
        agent_id="conversation.home_assistant",
    )
    with (
        chat_session.async_get_chat_session(hass, None) as session,
        conversation.async_get_chat_log(hass, session, user_input) as log,
    ):
        response = await conversation.async_handle_intents(hass, user_input, log)
    await hass.async_block_till_done()
    return response


def states(hass: HomeAssistant, *entity_ids: str) -> list[str]:
    return [hass.states.get(e).state for e in entity_ids]


async def turn_on_calls(hass: HomeAssistant) -> None:
    """light/fan services that really switch (async_reproduce_state calls them)."""

    def handler(state: str):
        @callback
        def turn(call) -> None:
            ids = call.data["entity_id"]
            for entity_id in [ids] if isinstance(ids, str) else ids:
                hass.states.async_set(entity_id, state, context=call.context)

        return turn

    for domain in ("light", "fan"):
        hass.services.async_register(domain, "turn_on", handler("on"))
        hass.services.async_register(domain, "turn_off", handler("off"))


LIGHTS = ("light.shelf", "light.desk", "light.bedside")


async def test_back_on_restores_only_what_the_command_turned_off(hass, home) -> None:
    """2026-10-18: lights off for the room, then "back on" also lit the bedside lamp."""
    _, device = home
    await turn_on_calls(hass)
    hass.states.async_set("light.shelf", "on")
    hass.states.async_set("light.desk", "on")
    # the room turn-off also targets the bedside lamp, but it was off: no state change
    await run(hass, {"light.shelf": "off", "light.desk": "off", "light.bedside": "off"})
    response = await say(hass, "Mach's wieder an.", device)  # german-ok
    assert response is not None
    assert response.speech["plain"]["speech"] == "Wieder eingeschaltet."  # german-ok
    assert states(hass, *LIGHTS) == ["on", "on", "off"]
    # matched states let the pipeline play the acknowledge tone instead of speaking
    assert {s.entity_id for s in response.matched_states} == {"light.shelf", "light.desk"}


@pytest.mark.parametrize(
    "text",
    [
        "mach es wieder an",  # german-ok
        "machs wieder an",  # german-ok
        "schalte das Licht wieder ein",  # german-ok
        "Licht wieder an",  # german-ok
        "wieder an",  # german-ok
        "mach die Lampen wieder an",  # german-ok
    ],
)
async def test_german_back_on_phrases(hass, home, text) -> None:
    _, device = home
    await turn_on_calls(hass)
    hass.states.async_set("light.shelf", "on")
    await run(hass, {"light.shelf": "off"})
    assert await say(hass, text, device) is not None
    assert states(hass, "light.shelf") == ["on"]


async def test_undo_restores_brightness_and_both_directions(hass, home) -> None:
    _, device = home
    await turn_on_calls(hass)
    hass.states.async_set("light.shelf", "on", {"brightness": 40})
    await run(hass, {"light.shelf": ("on", {"brightness": 255}), "light.desk": "on"})
    calls: list = []
    hass.services.async_register("light", "turn_on", lambda c: calls.append(c.data))
    assert await say(hass, "mach das rückgängig", device) is not None  # german-ok
    await hass.async_block_till_done()
    assert {"entity_id": "light.shelf", "brightness": 40} in [
        {k: v for k, v in c.items() if k in ("entity_id", "brightness")} for c in calls
    ]
    assert states(hass, "light.desk") == ["off"]


async def test_back_on_after_turning_on_goes_to_the_llm(hass, home) -> None:
    """Back on never turns off what the last command turned on."""
    _, device = home
    await run(hass, {"light.shelf": "on"})
    assert await say(hass, "mach es wieder an", device) is None  # german-ok
    assert states(hass, "light.shelf") == ["on"]


async def test_back_off_only_turns_off_what_the_command_turned_on(hass, home) -> None:
    _, device = home
    await turn_on_calls(hass)
    hass.states.async_set("light.desk", "on")
    # the command turns the shelf on and the desk off: back off may only touch the shelf
    await run(hass, {"light.shelf": "on", "light.desk": "off"})
    response = await say(hass, "mach es wieder aus", device)  # german-ok
    assert response is not None
    assert states(hass, "light.shelf", "light.desk", "light.bedside") == ["off", "off", "off"]


async def test_back_off_after_turning_off_goes_to_the_llm(hass, home) -> None:
    _, device = home
    hass.states.async_set("light.shelf", "on")
    await run(hass, {"light.shelf": "off"})
    assert await say(hass, "wieder aus", device) is None  # german-ok
    assert states(hass, "light.shelf") == ["off"]


async def test_light_phrase_leaves_other_devices(hass, home) -> None:
    _, device = home
    await turn_on_calls(hass)
    hass.states.async_set("light.shelf", "on")
    hass.states.async_set("fan.air", "on")
    await run(hass, {"light.shelf": "off", "fan.air": "off"})
    assert await say(hass, "mach das Licht wieder an", device) is not None  # german-ok
    assert states(hass, "light.shelf", "fan.air") == ["on", "off"]


async def test_nothing_to_undo_goes_to_the_llm(hass, home) -> None:
    _, device = home
    assert await say(hass, "mach es wieder an", device) is None  # german-ok


async def test_old_command_is_not_undone(hass, home, freezer) -> None:
    _, device = home
    hass.states.async_set("light.shelf", "on")
    await run(hass, {"light.shelf": "off"})
    freezer.tick(timedelta(minutes=11))
    assert await say(hass, "mach es wieder an", device) is None  # german-ok


async def test_command_without_changes_in_between_keeps_the_last_one(hass, home) -> None:
    _, device = home
    await turn_on_calls(hass)
    hass.states.async_set("light.shelf", "on")
    await run(hass, {"light.shelf": "off"})
    await run(hass, {})  # a question
    assert await say(hass, "mach es wieder an", device) is not None  # german-ok
    assert states(hass, "light.shelf") == ["on"]


async def test_undo_twice_does_not_repeat(hass, home) -> None:
    _, device = home
    await turn_on_calls(hass)
    hass.states.async_set("light.shelf", "on")
    await run(hass, {"light.shelf": "off"})
    assert await say(hass, "mach es wieder an", device) is not None  # german-ok
    hass.states.async_set("light.shelf", "off")  # switched off by hand
    assert await say(hass, "mach es wieder an", device) is None  # german-ok


async def test_changes_outside_a_run_are_ignored(hass, home) -> None:
    history, device = home
    hass.states.async_set("light.shelf", "on")
    hass.states.async_set("light.shelf", "off", context=Context())  # automation, wall switch
    await hass.async_block_till_done()
    assert history.last(device) is None


async def test_automation_triggered_by_a_run_is_not_part_of_it(hass, home) -> None:
    history, device = home
    hass.states.async_set("light.shelf", "on")
    run_context = await run(hass, {})
    hass.states.async_set("light.shelf", "off", context=Context(parent_id=run_context.id))
    await hass.async_block_till_done()
    assert history.last(device) is None


async def test_english_back_on(hass, home) -> None:
    _, device = home
    hass.config.language = "en"
    await lc.LocalCommands(hass).async_setup()
    await turn_on_calls(hass)
    hass.states.async_set("light.shelf", "on")
    await run(hass, {"light.shelf": "off"})
    response = await say(hass, "turn it back on", device, "en")
    assert response is not None and response.speech["plain"]["speech"] == "Turned back on."
    assert states(hass, "light.shelf") == ["on"]


async def test_prompt_tail_gets_the_last_command_of_this_device(hass, home) -> None:
    _, device = home
    hass.states.async_set("light.shelf", "on")
    hass.states.async_set("light.desk", "on")
    await run(hass, {"light.shelf": "off", "light.desk": "off", "light.bedside": "off"})
    tail = "{{ last_command }}"
    lines = render_tail(hass, tail, device).splitlines()
    assert [line.split()[:2] for line in lines] == [
        ["light.shelf", "on→off"],
        ["light.desk", "on→off"],
    ]
    assert render_tail(hass, tail, "other-device") == ""


async def test_changed_lists_entities_that_differ_now(hass, home) -> None:
    history, device = home
    hass.states.async_set("light.desk", "on")
    since = dt_util.utcnow()
    await run(hass, {"light.shelf": "on", "light.desk": ("on", {"brightness": 10})})
    assert history.changed(device, since) == ["light.shelf"]


async def test_changed_ignores_commands_before_since(hass, home) -> None:
    history, device = home
    await run(hass, {"light.shelf": "on"})
    assert history.changed(device, dt_util.utcnow() + timedelta(seconds=1)) == []


async def test_changed_unknown_device(hass, home) -> None:
    history, _ = home
    await run(hass, {"light.shelf": "on"})
    assert history.changed("other", dt_util.utcnow() - timedelta(minutes=1)) == []
