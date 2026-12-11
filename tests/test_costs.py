"""Costs and limit: booking of usage events, levels, brake, pause, midnight, storage, sensor."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from probatio import to_field_list
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.openvoicedisplay.assistant.util import paused
from custom_components.openvoicedisplay.const import DOMAIN
from custom_components.openvoicedisplay.costs.const import COST_CURRENCY

SENSOR = "sensor.openvoicedisplay_costs_today"
BRAKE = "binary_sensor.openvoicedisplay_brake"
MAIN = "conversation.openai_conversation"
FALLBACK = "conversation.home_assistant"
# 100k output tokens of gpt-5.4-mini: $0.45. Limit $1: notice 0.15, save 0.5, stop 1
BIG = {"source": "memory", "model": "gpt-5.4-mini", "output_tokens": 100_000}
OPTIONS = {
    "pipeline": "p1",
    "fallback_agent": FALLBACK,
    "main_agent": MAIN,
    "cost_limit": 1.0,
}


@pytest.fixture(autouse=True)
async def utc(hass: HomeAssistant, freezer) -> None:
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to("2026-10-18 12:00:00+00:00")
    MockConfigEntry(domain="openai_conversation").add_to_hass(hass)  # reports usage: costs on


@pytest.fixture
def pipeline():
    state = SimpleNamespace(engine=MAIN)

    def get(hass, pipeline_id=None):
        return SimpleNamespace(id="p1", conversation_engine=state.engine)

    async def update(hass, pipeline, *, conversation_engine):
        state.engine = conversation_engine

    with (
        patch("custom_components.openvoicedisplay.assistant.brake.async_get_pipeline", get),
        patch("custom_components.openvoicedisplay.assistant.brake.async_update_pipeline", update),
    ):
        yield state


async def setup(hass: HomeAssistant, **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", title="Assistant", options={**OPTIONS, **options}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def usage(hass: HomeAssistant, **data) -> None:
    hass.bus.async_fire("openvoicedisplay_usage", data)
    await hass.async_block_till_done()


def attrs(hass: HomeAssistant) -> dict:
    return dict(hass.states.get(SENSOR).attributes)


async def test_books_every_kind_of_event_per_source(hass: HomeAssistant, pipeline) -> None:
    await setup(hass)
    assert hass.states.get(SENSOR).state == "0.0"
    await usage(hass, agent_id=MAIN, model="gpt-5.4-mini", input_tokens=1000, output_tokens=100)
    await usage(hass, source="speech", model="gpt-transcribe", seconds=60)
    await usage(hass, source="web_search", model="gpt-5.4-nano", input_tokens=1000, extra_usd=0.01)
    await usage(hass, source="memory", model="mystery", input_tokens=5)
    a = attrs(hass)
    agent = (1000 * 0.75 + 100 * 4.5) / 1e6
    assert a["sources"]["agent"]["usd"] == pytest.approx(agent, abs=1e-5)
    assert a["sources"]["speech"]["usd"] == pytest.approx(0.0045, abs=1e-5)
    assert a["sources"]["speech"]["seconds"] == 60
    assert a["sources"]["web_search"]["usd"] == pytest.approx(0.0002 + 0.01, abs=1e-5)
    assert a["sources"]["memory"]["calls"] == 1 and a["sources"]["memory"]["usd"] == 0
    assert a["unpriced_models"] == {"mystery": 1}
    total = agent + 0.0045 + 0.0002 + 0.01
    assert float(hass.states.get(SENSOR).state) == pytest.approx(total, abs=1e-4)
    assert a["level"] == "ok"
    assert hass.states.get(SENSOR).attributes["unit_of_measurement"] == COST_CURRENCY == "USD"


async def test_prices_come_from_the_options(hass: HomeAssistant, pipeline) -> None:
    await setup(
        hass,
        prices=[{"model": "mystery", "input": 500.0, "output": 0}],
    )
    await usage(hass, model="mystery", input_tokens=1000)
    assert float(hass.states.get(SENSOR).state) == pytest.approx(0.5)  # 1000 tokens at $500 per 1M


async def test_levels_pause_the_optional_calls_and_stop_brakes(
    hass: HomeAssistant, pipeline
) -> None:
    entry = await setup(hass, cost_notice=15, cost_save=50)
    assert not paused(hass, entry)
    await usage(hass, **BIG)  # $0.45
    assert attrs(hass)["level"] == "notice" and not paused(hass, entry)
    await usage(hass, **BIG)  # 0.90
    assert attrs(hass)["level"] == "save" and paused(hass, entry)
    assert pipeline.engine == MAIN
    await usage(hass, **BIG)  # 1.35
    assert attrs(hass)["level"] == "stop" and paused(hass, entry)
    assert pipeline.engine == FALLBACK
    assert hass.states.get(BRAKE).state == "on"


async def test_midnight_resets_releases_the_brake_and_keeps_the_history(
    hass: HomeAssistant, pipeline, freezer
) -> None:
    await setup(hass)
    for _ in range(3):
        await usage(hass, **BIG)
    assert pipeline.engine == FALLBACK
    freezer.move_to("2026-10-19 00:00:00+00:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(SENSOR).state == "0.0" and attrs(hass)["level"] == "ok"
    assert pipeline.engine == MAIN and hass.states.get(BRAKE).state == "off"
    assert attrs(hass)["history"] == [{"day": "2026-10-18", "usd": 1.35, "level": "stop"}]


async def test_a_brake_set_by_hand_is_not_released(hass: HomeAssistant, pipeline, freezer) -> None:
    await setup(hass)
    await hass.services.async_call(DOMAIN, "assistant_brake", {"active": True}, blocking=True)
    for _ in range(3):
        await usage(hass, **BIG)
    freezer.move_to("2026-10-19 00:00:00+00:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(BRAKE).state == "on"


async def test_books_survive_a_reload_and_a_new_day_starts_fresh(
    hass: HomeAssistant, pipeline, freezer
) -> None:
    entry = await setup(hass)
    await usage(hass, **BIG)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert float(hass.states.get(SENSOR).state) == pytest.approx(0.45, abs=1e-4)
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.move_to("2026-10-19 09:00:00+00:00")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SENSOR).state == "0.0"
    assert [h["day"] for h in attrs(hass)["history"]] == ["2026-10-18"]


async def test_stop_is_restored_after_a_restart_and_released_at_midnight(
    hass: HomeAssistant, pipeline, freezer
) -> None:
    entry = await setup(hass)
    for _ in range(3):
        await usage(hass, **BIG)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert attrs(hass)["level"] == "stop" and pipeline.engine == FALLBACK
    freezer.move_to("2026-10-19 00:00:00+00:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert pipeline.engine == MAIN


async def test_raising_the_limit_lifts_the_stop(hass: HomeAssistant, pipeline) -> None:
    entry = await setup(hass)
    for _ in range(3):
        await usage(hass, **BIG)
    assert pipeline.engine == FALLBACK
    hass.config_entries.async_update_entry(entry, options={**entry.options, "cost_limit": 10.0})
    await hass.async_block_till_done()
    assert attrs(hass)["level"] == "ok" and pipeline.engine == MAIN


async def test_switched_off_counts_nothing(hass: HomeAssistant, pipeline) -> None:
    entry = await setup(hass, costs=False)
    assert hass.states.get(SENSOR) is None
    await usage(hass, **BIG)
    assert not paused(hass, entry)


async def test_the_history_is_bounded(hass: HomeAssistant, pipeline, freezer) -> None:
    await setup(hass)
    for day in range(65):
        freezer.move_to("2026-10-18 12:00:00+00:00") if day == 0 else freezer.tick(
            timedelta(days=1)
        )
        await usage(hass, **BIG)
    assert len(attrs(hass)["history"]) == 60


async def test_the_costs_form_is_serializable(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={"expert_mode": True})
    entry.add_to_hass(hass)
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": "advanced"}
    )
    fields = to_field_list(form["data_schema"], custom_serializer=cv.custom_serializer)
    names = {f["name"]: f for f in fields}
    assert names["prices"]["selector"]["object"]["fields"]["model"]["required"] is True
    assert names["prices"]["default"] == []  # the library prices apply until a row overrides


async def _costs_step(hass: HomeAssistant, entry, data):
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": "advanced"}
    )
    return await hass.config_entries.options.async_configure(form["flow_id"], data)


async def test_levels_must_rise(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={"expert_mode": True})
    entry.add_to_hass(hass)
    result = await _costs_step(hass, entry, {"cost_notice": 60, "cost_save": 50})
    assert result["errors"] == {"base": "cost_levels_order"}
    result = await _costs_step(hass, entry, {"cost_notice": 10, "cost_save": 40, "cost_stop": 80})
    assert entry.options == {
        "expert_mode": True,
        "cost_notice": 10,
        "cost_save": 40,
        "cost_stop": 80,
    }


async def test_the_price_table_is_checked_and_stored(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={"expert_mode": True})
    entry.add_to_hass(hass)
    bad = [{"model": "  ", "input": 1, "output": 1}]
    assert (await _costs_step(hass, entry, {"prices": bad}))["errors"] == {
        "prices": "invalid_prices"
    }
    good = [{"model": "m", "input": 1, "output": 2}]
    await _costs_step(hass, entry, {"prices": good})
    assert entry.options["prices"] == [{"model": "m", "input": 1.0, "output": 2.0}]


async def test_costs_off_by_default_without_a_usage_reporting_provider(hass: HomeAssistant) -> None:
    from custom_components.openvoicedisplay import settings

    assert settings.get(hass, {}, "costs") is True  # the fixture's OpenAI entry
    for entry in hass.config_entries.async_entries("openai_conversation"):
        await hass.config_entries.async_remove(entry.entry_id)
    assert settings.get(hass, {}, "costs") is False
    assert settings.get(hass, {"costs": True}, "costs") is True


async def test_budget_sensors_follow_the_level(hass: HomeAssistant, pipeline) -> None:
    await setup(hass, cost_notice=15, cost_save=50)
    level, used = "sensor.openvoicedisplay_budget", "sensor.openvoicedisplay_budget_used"
    assert hass.states.get(level).state == "normal"
    assert hass.states.get(level).attributes["options"] == ["normal", "notice", "saving", "stopped"]
    assert float(hass.states.get(used).state) == 0
    await usage(hass, **BIG)  # $0.45 of $1
    assert hass.states.get(level).state == "notice"
    assert float(hass.states.get(used).state) == pytest.approx(45, abs=0.1)
    assert hass.states.get(used).attributes["unit_of_measurement"] == "%"
    await usage(hass, **BIG)
    assert hass.states.get(level).state == "saving"
    await usage(hass, **BIG)
    assert hass.states.get(level).state == "stopped"


async def test_global_entities_are_visible_and_privacy_ones_are_off(
    hass: HomeAssistant, pipeline
) -> None:
    from homeassistant.const import EntityCategory
    from homeassistant.helpers import entity_registry as er

    await setup(hass)
    registry = er.async_get(hass)
    brake = registry.async_get(BRAKE)
    assert brake.entity_category is None and brake.translation_key == "brake"
    last_answer = registry.async_get("sensor.openvoicedisplay_last_answer")
    assert last_answer.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert brake.entity_category != EntityCategory.DIAGNOSTIC
