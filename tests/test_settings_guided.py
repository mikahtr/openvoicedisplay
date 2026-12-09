"""Guided settings: the assistant page, the next step after switching something on, refused
saves with a how-to, the menu in expert mode."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import DOMAIN, NAME
from tests.fake_ai_task import add_fake_task
from tests.settings_nav import open_page

EXPERT = {"expert_mode": True}


def main_entry(hass: HomeAssistant, **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        title=NAME,
        version=2,
        options=options,
    )
    entry.add_to_hass(hass)
    return entry


def keys(form) -> list[str]:
    return [str(k) for k in form["data_schema"].schema]


async def save(hass, form, data):
    return await hass.config_entries.options.async_configure(form["flow_id"], data)


async def test_menu_shows_advanced_only_in_expert_mode(hass: HomeAssistant) -> None:
    entry = main_entry(hass)
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert "advanced" not in menu["menu_options"] and "costs" not in menu["menu_options"]
    hass.config_entries.async_update_entry(entry, options=EXPERT)
    expert = await hass.config_entries.options.async_init(entry.entry_id)
    assert expert["menu_options"][-1] == "advanced"


async def test_assistant_page_lists_ai_choices_of_switched_on_parts(hass: HomeAssistant) -> None:
    base = ["main_agent", "scripts", "default_task", "costs", "cost_limit", "turn_log"]
    assert keys(await open_page(hass, main_entry(hass), "assistant")) == base
    on = main_entry(
        hass,
        memory=True,
        display_agent=True,
        chip_titles="ai",
        web_search=True,
    )
    form = await open_page(hass, on, "assistant")
    assert keys(form)[:3] == ["main_agent", "scripts", "default_task"]
    assert set(keys(form)) == {
        *base,
        *("memory_task", "display_task", "chip_task", "search_agent"),
        "memory_embeddings",
    }  # in the order of the registry


async def test_related_memories_option_shows_with_the_memory_and_the_model_in_expert_mode(
    hass: HomeAssistant,
) -> None:
    assert "memory_embeddings" not in keys(await open_page(hass, main_entry(hass), "assistant"))
    entry = main_entry(hass, memory=True)
    form = await open_page(hass, entry, "assistant")
    assert "memory_embeddings" in keys(form) and "memory_ollama_model" not in keys(form)
    hass.config_entries.async_update_entry(entry, options={**entry.options, **EXPERT})
    form = await open_page(hass, entry, "assistant")
    assert keys(form).index("memory_ollama_model") == keys(form).index("memory_embeddings") + 1


async def test_related_memories_choice_is_stored_only_when_it_differs(hass: HomeAssistant) -> None:
    await add_fake_task(hass, {}, name="fake", preferred=True)
    entry = main_entry(hass, memory=True)
    form = await open_page(hass, entry, "assistant")
    await save(hass, form, {"memory_embeddings": "auto"})
    assert "memory_embeddings" not in entry.options
    form = await open_page(hass, entry, "assistant")
    await save(hass, form, {"memory_embeddings": "ollama"})
    assert entry.options["memory_embeddings"] == "ollama"


async def test_assistant_page_names_the_model_of_each_part(hass: HomeAssistant) -> None:
    hass.config.language = "en"
    await add_fake_task(hass, {}, name="fake", preferred=True)
    entry = main_entry(hass, memory=True, main_agent="conversation.gone")
    form = await open_page(hass, entry, "assistant")
    info = form["description_placeholders"]
    assert info["main_agent_info"] == "conversation.gone"  # an agent is set, its model is unknown
    assert info["memory_task_info"] != "-"  # the preferred task
    assert info["api"] == "-"  # unknown: the agent does not exist
    assert "search_agent_info" in info and "display_task_info" in info


async def test_saving_refused_when_a_part_has_no_ai_task(hass: HomeAssistant) -> None:
    entry = main_entry(hass, memory=True)
    form = await open_page(hass, entry, "assistant")
    result = await save(hass, form, {})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"default_task": "no_ai_task"}


async def test_a_default_task_satisfies_every_part(hass: HomeAssistant) -> None:
    fake = await add_fake_task(hass, {})
    entry = main_entry(hass, memory=True, display_agent=True)
    form = await open_page(hass, entry, "assistant")
    result = await save(hass, form, {"default_task": fake.entity_id})
    assert result["type"] is FlowResultType.MENU
    assert entry.options["default_task"] == fake.entity_id


async def test_preferred_task_satisfies_the_page(hass: HomeAssistant) -> None:
    await add_fake_task(hass, {}, preferred=True)
    entry = main_entry(hass, memory=True)
    result = await save(hass, await open_page(hass, entry, "assistant"), {})
    assert result["type"] is FlowResultType.MENU


@pytest.mark.parametrize(
    ("page", "data"),
    [("memory", {"memory": True}), ("display_agent", {"display_agent": True})],
)
async def test_switching_on_without_an_ai_task_leads_to_the_assistant_page(
    hass: HomeAssistant, page, data
) -> None:
    entry = main_entry(hass)
    result = await save(hass, await open_page(hass, entry, page), data)
    assert entry.options == data
    assert result["step_id"] == "assistant" and result["errors"] == {"base": "no_ai_task"}


async def test_switching_on_with_an_ai_task_goes_back_to_the_menu(hass: HomeAssistant) -> None:
    await add_fake_task(hass, {}, preferred=True)
    entry = main_entry(hass)
    result = await save(hass, await open_page(hass, entry, "memory"), {"memory": True})
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "modules"


async def test_speech_needs_the_openai_integration(hass: HomeAssistant) -> None:
    entry = main_entry(hass)
    result = await save(
        hass,
        await open_page(hass, entry, "voice"),
        {"speech": True, "speech_backend": "openai_streaming"},
    )
    assert result["errors"] == {"speech": "needs_openai"} and "speech" not in entry.options
    result = await save(hass, result, {"speech": False})
    assert result["type"] is FlowResultType.MENU


async def test_web_search_without_a_source_leads_to_the_search_agent_choice(
    hass: HomeAssistant,
) -> None:
    entry = main_entry(hass)
    result = await save(hass, await open_page(hass, entry, "web_search"), {"web_search": True})
    assert entry.options["web_search"] is True
    assert result["step_id"] == "assistant" and result["errors"] == {"base": "needs_search_source"}
    assert "search_agent" in keys(result)  # the choice is there now
    result = await save(hass, result, {"search_agent": "conversation.search"})
    assert result["type"] is FlowResultType.MENU
    assert entry.options["search_agent"] == "conversation.search"


async def test_web_search_with_a_tavily_key_goes_back_to_the_menu(hass: HomeAssistant) -> None:
    entry = main_entry(hass)
    result = await save(
        hass,
        await open_page(hass, entry, "web_search"),
        {"web_search": True, "tavily_api_key": "k"},
    )
    assert result["type"] is FlowResultType.MENU and entry.options["web_search"] is True


async def test_web_search_source_can_be_the_search_agent(hass: HomeAssistant) -> None:
    entry = main_entry(hass, search_agent="conversation.search")
    result = await save(hass, await open_page(hass, entry, "web_search"), {"web_search": True})
    assert result["type"] is FlowResultType.MENU


async def test_general_has_the_user_choices_and_expert_the_rest(hass: HomeAssistant) -> None:
    entry = main_entry(hass)
    normal = await open_page(hass, entry, "general")
    assert keys(normal) == [
        "user_name",
        "search_city",
        "chip_titles",
        "rain_threshold",
        "time_format",
        "expert_mode",
    ]
    hass.config_entries.async_update_entry(entry, options=EXPERT)
    expert = await open_page(hass, entry, "general")
    assert keys(expert)[-2:] == ["language", "debug"]


async def test_a_module_declares_its_ai_choices_for_the_assistant_page(hass: HomeAssistant) -> None:
    """Another integration's module gets its AI task and agent on the assistant page, while on."""
    import voluptuous as vol

    from custom_components.openvoicedisplay.assistant.modules import (
        AssistantModule,
        OptionSection,
        Started,
        register,
    )

    async def start(ctx):
        return Started()

    section = OptionSection(
        "fake_page",
        lambda form: {**form.switch("fake_on")},
        defaults={"fake_on": False},
        ai_tasks=("fake_task",),
        agents=("fake_agent",),
    )
    entry = main_entry(hass)
    register(hass, AssistantModule("fake", "fake_on", start, options=section))
    assert {"fake_task", "fake_agent"}.isdisjoint(keys(await open_page(hass, entry, "assistant")))
    hass.config_entries.async_update_entry(entry, options={"fake_on": True, "default_task": "x.y"})
    form = await open_page(hass, entry, "assistant")
    assert {"fake_task", "fake_agent"} <= set(keys(form))
    assert isinstance(next(iter(form["data_schema"].schema)), vol.Optional)


@pytest.mark.parametrize(
    ("need_step", "page_result"),
    [(None, FlowResultType.FORM), ("assistant", "assistant")],
)
async def test_a_module_declares_what_it_needs_before_it_can_run(
    hass: HomeAssistant, need_step, page_result
) -> None:
    """The one prerequisite mechanism: without a step the page is refused and the hint shows on
    the module's switch, with a step the page is saved and that page opens with the hint."""
    from custom_components.openvoicedisplay.assistant.modules import (
        AssistantModule,
        Need,
        OptionSection,
        Started,
        register,
    )

    async def start(ctx):
        return Started()

    section = OptionSection(
        "fake_page",
        lambda form: {**form.switch("fake_on")},
        defaults={"fake_on": False},
        needs=lambda form, user_input: Need("needs_fake", need_step),
    )
    entry = main_entry(hass)
    register(hass, AssistantModule("fake", "fake_on", start, options=section))
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    menu = await save(hass, menu, {"next_step_id": "modules"})
    form = await save(hass, menu, {"next_step_id": "fake_page"})
    off = await save(hass, form, {"fake_on": False})
    assert off["type"] is FlowResultType.MENU  # nothing is lacking while it is off
    form = await save(hass, await save(hass, off, {"next_step_id": "fake_page"}), {"fake_on": True})
    if need_step is None:
        assert form["step_id"] == "fake_page" and form["errors"] == {"fake_on": "needs_fake"}
        assert "fake_on" not in entry.options
    else:
        assert form["step_id"] == page_result and form["errors"] == {"base": "needs_fake"}
        assert entry.options["fake_on"] is True
