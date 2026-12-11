"""Assistant brake swaps the pipeline's conversation engine."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import DOMAIN

MAIN = "conversation.openai_conversation"
SENSOR = "binary_sensor.openvoicedisplay_brake"


@pytest.fixture
def pipeline():
    """A fake pipeline store with one pipeline."""
    state = SimpleNamespace(engine=MAIN, updates=[])

    def get(hass, pipeline_id=None):
        assert pipeline_id == "p1"
        return SimpleNamespace(id="p1", conversation_engine=state.engine)

    async def update(hass, pipeline, *, conversation_engine):
        state.engine = conversation_engine
        state.updates.append(conversation_engine)

    with (
        patch("custom_components.openvoicedisplay.assistant.brake.async_get_pipeline", get),
        patch("custom_components.openvoicedisplay.assistant.brake.async_update_pipeline", update),
    ):
        yield state


async def setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        title="Assistant",
        options={
            "pipeline": "p1",
            "fallback_agent": "conversation.home_assistant",
            "main_agent": MAIN,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def brake(hass, active: bool) -> None:
    await hass.services.async_call(DOMAIN, "assistant_brake", {"active": active}, blocking=True)
    await hass.async_block_till_done()


async def test_brake_swaps_and_restores(hass, pipeline) -> None:
    await setup(hass)
    assert hass.states.get(SENSOR).state == "off"
    await brake(hass, True)
    assert pipeline.engine == "conversation.home_assistant"
    assert hass.states.get(SENSOR).state == "on"
    await brake(hass, True)  # idempotent: original stays remembered
    await brake(hass, False)
    assert pipeline.engine == MAIN
    assert hass.states.get(SENSOR).state == "off"


async def test_brake_persists_and_restores(hass, pipeline) -> None:
    entry = await setup(hass)
    await brake(hass, True)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SENSOR).state == "on"
    await brake(hass, False)
    assert pipeline.engine == MAIN


async def test_brake_without_pipeline_is_an_error(hass) -> None:
    from homeassistant.exceptions import ServiceValidationError

    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    with pytest.raises(ServiceValidationError):
        await brake(hass, True)


async def test_failed_update_keeps_brake_off(hass, pipeline) -> None:
    from homeassistant.exceptions import HomeAssistantError

    await setup(hass)

    async def broken(hass, pipeline, *, conversation_engine):
        raise HomeAssistantError("store broken")

    with (
        patch("custom_components.openvoicedisplay.assistant.brake.async_update_pipeline", broken),
        pytest.raises(HomeAssistantError),
    ):
        await brake(hass, True)
    assert hass.states.get(SENSOR).state == "off"
    await brake(hass, True)
    assert pipeline.engine == "conversation.home_assistant"


async def test_brake_changes_the_real_assist_pipeline(hass) -> None:
    """Without fakes: the user's stored pipeline points to the fallback agent while the brake is
    on and gets its own agent back afterwards."""
    from homeassistant.components.assist_pipeline import async_get_pipeline
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "assist_pipeline", {})
    pipeline_id = async_get_pipeline(hass).id
    original = async_get_pipeline(hass, pipeline_id).conversation_engine
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        options={"pipeline": pipeline_id, "fallback_agent": "conversation.fallback"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await brake(hass, True)
    assert async_get_pipeline(hass, pipeline_id).conversation_engine == "conversation.fallback"
    assert hass.states.get(SENSOR).state == "on"
    await brake(hass, False)
    assert async_get_pipeline(hass, pipeline_id).conversation_engine == original
    assert hass.states.get(SENSOR).state == "off"


@pytest.fixture
def two_pipelines():
    """Two fake pipelines by id; the engines are kept per pipeline."""
    engines = {"p1": MAIN, "p2": MAIN}

    def get(hass, pipeline_id=None):
        return SimpleNamespace(id=pipeline_id, conversation_engine=engines[pipeline_id])

    async def update(hass, pipeline, *, conversation_engine):
        engines[pipeline.id] = conversation_engine

    with (
        patch("custom_components.openvoicedisplay.assistant.brake.async_get_pipeline", get),
        patch("custom_components.openvoicedisplay.assistant.brake.async_update_pipeline", update),
    ):
        yield engines


async def test_removing_the_entry_while_braked_restores_the_pipeline(hass, two_pipelines) -> None:
    entry = await setup(hass)
    await brake(hass, True)
    assert two_pipelines["p1"] == "conversation.home_assistant"
    await hass.config_entries.async_remove(entry.entry_id)
    assert two_pipelines["p1"] == MAIN


async def test_a_changed_pipeline_option_does_not_receive_the_original(hass, two_pipelines) -> None:
    entry = await setup(hass)
    await brake(hass, True)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "pipeline": "p2"})
    await hass.async_block_till_done()
    await brake(hass, False)
    assert two_pipelines == {"p1": MAIN, "p2": MAIN}
    assert hass.states.get(SENSOR).state == "off"


async def test_costs_off_releases_the_brake_the_cost_level_set(
    hass, two_pipelines, hass_storage
) -> None:
    hass_storage["openvoicedisplay.costs"] = {"version": 1, "data": {"braked": True}}
    hass_storage["openvoicedisplay.brake"] = {
        "version": 1,
        "data": {"pipeline_id": "p1", "original": MAIN},
    }
    two_pipelines["p1"] = "conversation.home_assistant"
    await setup(hass)  # no usage-reporting provider: the costs module is off
    assert two_pipelines["p1"] == MAIN
    assert hass.states.get(SENSOR).state == "off"
    assert hass_storage["openvoicedisplay.costs"]["data"]["braked"] is False
