"""Config and options flow."""

import json
from pathlib import Path

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.config_flow import OpenVoiceDisplayConfigFlow
from custom_components.openvoicedisplay.const import (
    CONF_ALARM,
    CONF_ALARM_SOUND,
    CONF_MEDIA_PLAYER,
    CONF_SATELLITE,
    CONF_WAKE_THRESHOLD,
    DEFAULT_DISPLAY_VIEWS,
    DOMAIN,
    NAME,
)
from tests.settings_nav import add_agent, install, open_page


def prefill(key):
    """Suggested value (clearable fields) or default."""
    if key.description and "suggested_value" in key.description:
        return key.description["suggested_value"]
    return key.default() if callable(key.default) else None


def add_main_entry(hass: HomeAssistant, **kwargs) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", title=NAME, version=2, **kwargs)
    entry.add_to_hass(hass)
    return entry


async def _create(hass: HomeAssistant, satellite_entity: str):
    """Add a satellite the way the user does: the first entry of the integration is the main
    entry, so there is one before the satellite flow."""
    if hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, "assistant") is None:
        add_main_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "satellite"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SATELLITE: satellite_entity}
    )


async def test_first_entry_is_the_main_entry(hass: HomeAssistant) -> None:
    result = await install(hass)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == NAME and result["data"] == {}
    entry = result["result"]
    assert entry.unique_id == "assistant" and entry.options == {}
    assert (entry.version, entry.minor_version) == (2, OpenVoiceDisplayConfigFlow.MINOR_VERSION)


async def _start(hass: HomeAssistant, agent: str | None):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] in ("user", "user_no_agent")
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"main_agent": agent} if agent else {}
    )


async def test_install_with_an_agent_that_has_the_api(hass: HomeAssistant) -> None:
    agent = add_agent(hass, ["assist", "openvoicedisplay"])
    result = await _start(hass, agent)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "summary"
    done = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert done["result"].options == {"main_agent": agent}


def register_api(hass: HomeAssistant):
    """OpenVoiceDisplay's LLM API as it exists once the main entry is set up."""
    from homeassistant.helpers import llm

    class _Api(llm.API):
        async def async_get_api_instance(self, llm_context):
            raise NotImplementedError

    return llm.async_register_api(hass, _Api(hass=hass, id=DOMAIN, name=NAME))


async def test_first_install_skips_the_check_while_the_api_does_not_exist(
    hass: HomeAssistant,
) -> None:
    # the API is registered by the main entry itself: before it exists it cannot be ticked
    agent = add_agent(hass, ["assist"])
    assert (await _start(hass, agent))["step_id"] == "summary"


async def test_install_agent_without_the_api_shows_the_how_to(hass: HomeAssistant) -> None:
    register_api(hass)
    agent = add_agent(hass, ["assist"])
    result = await _start(hass, agent)
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "api_check"
    assert result["menu_options"] == ["api_check", "summary"]
    assert result["description_placeholders"] == {"agent": "Agent"}
    # check again: still missing
    again = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "api_check"}
    )
    assert again["step_id"] == "api_check"
    # the user ticks the API, then checks again: on to the summary
    entry, sub = (
        hass.config_entries.async_entries("openai_conversation")[0],
        next(iter(hass.config_entries.async_entries("openai_conversation")[0].subentries.values())),
    )
    hass.config_entries.async_update_subentry(
        entry, sub, data={"llm_hass_api": ["assist", "openvoicedisplay"]}
    )
    fixed = await hass.config_entries.flow.async_configure(
        again["flow_id"], {"next_step_id": "api_check"}
    )
    assert fixed["step_id"] == "summary"


async def test_install_can_continue_anyway(hass: HomeAssistant) -> None:
    unregister = register_api(hass)
    agent = add_agent(hass, None)
    result = await _start(hass, agent)
    assert result["step_id"] == "api_check"
    summary = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "summary"}
    )
    unregister()  # the entry's own setup registers it
    done = await hass.config_entries.flow.async_configure(summary["flow_id"], {})
    assert done["result"].options == {"main_agent": agent}


async def test_install_skips_the_check_for_unknown_storage(hass: HomeAssistant) -> None:
    from homeassistant.helpers import entity_registry as er

    entry = MockConfigEntry(domain="some_llm")  # no subentries, no llm_hass_api option
    entry.add_to_hass(hass)
    agent = (
        er.async_get(hass)
        .async_get_or_create("conversation", "some_llm", "x", config_entry=entry)
        .entity_id
    )
    assert (await _start(hass, agent))["step_id"] == "summary"


async def test_install_without_an_agent_explains_how_to_add_one(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["step_id"] == "user_no_agent"  # its translated description says how to add one
    selector_config = next(iter(result["data_schema"].schema.values())).config
    assert selector_config["exclude_entities"] == ["conversation.home_assistant"]
    skipped = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert skipped["step_id"] == "summary"


async def test_install_summary_lists_what_is_taken_from_home_assistant(
    hass: HomeAssistant,
) -> None:
    hass.config.language, hass.config.location_name = "de", "Springfield"
    hass.states.async_set("person.alex", "home", {"friendly_name": "Alex"})
    hass.states.async_set("weather.a", "sunny", {"friendly_name": "Forecast"})
    result = await _start(hass, None)
    assert result["description_placeholders"] == {
        "user_name": "Alex",
        "language": "Deutsch",  # the name, not the code
        "weather": "Forecast",
    }


async def test_install_summary_says_what_is_not_set_up(hass: HomeAssistant) -> None:
    hass.config.language = "de"
    result = await _start(hass, None)
    placeholders = result["description_placeholders"]
    texts = json.loads(
        (
            Path(__file__).parent.parent / "custom_components" / DOMAIN / "translations" / "de.json"
        ).read_text()
    )
    assert placeholders["weather"] == texts["selector"]["summary_value"]["options"]["unset"]
    assert "-" not in placeholders.values()


async def test_later_entries_add_a_satellite(hass: HomeAssistant, satellite) -> None:
    add_main_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "satellite"


async def test_adding_a_device_without_any_satellite_says_where_to_get_one(
    hass: HomeAssistant,
) -> None:
    add_main_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "no_satellite"
    assert result["description_placeholders"] == {
        "devices_url": "https://github.com/mikahtr/openvoicedisplay/blob/main/docs/devices/android.md"
    }


async def test_satellites_that_are_already_devices_are_left_out(
    hass: HomeAssistant, satellite
) -> None:
    hass.states.async_set("assist_satellite.other", "idle")
    assert (await _create(hass, satellite.satellite))["type"] is FlowResultType.CREATE_ENTRY
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    selector_config = next(iter(result["data_schema"].schema.values())).config
    assert selector_config["exclude_entities"] == [satellite.satellite]


async def test_no_second_main_entry(hass: HomeAssistant, satellite) -> None:
    await install(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["step_id"] == "satellite"


async def test_user_flow_creates_entry(hass: HomeAssistant, satellite) -> None:
    result = await _create(hass, satellite.satellite)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "VACA 0a1b2c3d4"
    assert result["data"] == {CONF_SATELLITE: satellite.satellite, "apply_household_defaults": True}
    assert result["result"].unique_id == satellite.device_id


async def test_user_flow_rejects_duplicate(hass: HomeAssistant, satellite) -> None:
    assert (await _create(hass, satellite.satellite))["type"] is FlowResultType.CREATE_ENTRY
    # the only satellite is taken: nothing is left to add
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "no_satellite"


def set_expert(hass: HomeAssistant, on: bool = True) -> None:
    main = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, "assistant")
    hass.config_entries.async_update_entry(main, options={**main.options, "expert_mode": on})


async def test_options_flow_defaults_to_derived_links(hass: HomeAssistant, satellite) -> None:
    entry = (await _create(hass, satellite.satellite))["result"]
    set_expert(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    links = next(v for k, v in result["data_schema"].schema.items() if k == "links")
    defaults = {str(key): prefill(key) for key in links.schema.schema}
    assert defaults[CONF_ALARM] == satellite.alarm
    assert defaults[CONF_MEDIA_PLAYER] == satellite.media
    assert defaults[CONF_WAKE_THRESHOLD] == satellite.threshold
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "links": {
                CONF_ALARM: satellite.alarm,
                CONF_MEDIA_PLAYER: satellite.media,
                CONF_WAKE_THRESHOLD: satellite.threshold,
                CONF_ALARM_SOUND: "",
            },
            "browser_id": "dev-1",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_ALARM_SOUND] == ""
    assert entry.options["browser_id"] == "dev-1"
    assert "links" not in entry.options


async def test_device_options_hide_the_links_without_expert_mode(
    hass: HomeAssistant, satellite
) -> None:
    entry = (await _create(hass, satellite.satellite))["result"]
    hass.config_entries.async_update_entry(
        entry, options={"browser_id": "dev-1", CONF_ALARM: "switch.custom_alarm"}
    )
    hass.states.async_set("switch.custom_alarm", "off")
    result = await hass.config_entries.options.async_init(entry.entry_id)
    keys = {str(key) for key in result["data_schema"].schema}
    assert keys == {
        "alarm_display",
        "local",
        "night",
        "auto_brightness",
        "reminders",
        "cards",
    }
    saved = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert saved["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["browser_id"] == "dev-1"  # expert field: stays when hidden
    assert entry.options[CONF_ALARM] == "switch.custom_alarm"


async def test_browser_id_is_an_expert_field(hass: HomeAssistant, satellite) -> None:
    entry = (await _create(hass, satellite.satellite))["result"]
    set_expert(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "browser_id" in {str(key) for key in result["data_schema"].schema}


async def test_device_options_no_longer_hold_the_views(hass: HomeAssistant, satellite) -> None:
    entry = (await _create(hass, satellite.satellite))["result"]
    set_expert(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "device"
    keys = {str(key) for key in result["data_schema"].schema}
    assert not {"views", "home_view"} & keys


async def _step(hass: HomeAssistant, entry, step, data=None, sub=None):
    """The form of a page (old call shape: `"modules", sub=page`), or its result after saving."""
    form = await open_page(hass, entry, sub if step == "modules" else step)
    if data is None:
        return form
    return await hass.config_entries.options.async_configure(form["flow_id"], data)


async def _views_step(hass: HomeAssistant, entry, data):
    return await _step(hass, entry, "advanced", data)


async def test_chip_titles_are_a_normal_setting(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass)
    result = await _step(hass, entry, "general", {"chip_titles": "ai"})
    assert entry.options == {"chip_titles": "ai"}
    # no AI task entity yet: the flow goes on to the page where the AI is chosen
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "assistant"
    assert result["errors"] == {"base": "no_ai_task"}


async def test_rain_threshold_and_look_ahead_store_only_what_differs(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    await _step(
        hass,
        entry,
        "general",
        {"rain_threshold": 30.0, "event_ahead_min": 90.0, "rain_ahead_h": 6.0},
    )
    assert entry.options == {**EXPERT, "event_ahead_min": 90}
    await _step(hass, entry, "general", {"rain_threshold": 50.0})
    assert entry.options["rain_threshold"] == 50


async def test_home_view_must_be_a_view(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    result = await _views_step(hass, entry, {"home_view": "uhr"})  # german-ok
    assert result["errors"] == {"home_view": "home_not_in_views"}
    assert entry.options == EXPERT


BOARD = {"name": "board", "card": {"type": "custom:b"}}


async def test_home_view_can_be_an_own_view(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass, options={**EXPERT, "views": [BOARD]})
    result = await _views_step(hass, entry, {"home_view": "board"})
    assert result["type"] is FlowResultType.MENU
    # only overrides are stored; the view rows stay as they are
    assert entry.options == {**EXPERT, "views": [BOARD], "home_view": "board"}


async def test_views_step_offers_the_effective_view_names(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass, options={**EXPERT, "views": [BOARD]})
    form = await _step(hass, entry, "advanced")
    schema = form["data_schema"].schema
    home = next(v for k, v in schema.items() if k == "home_view")
    assert home.config["options"][-1] == "board" and "clock" in home.config["options"]
    assert home.config["custom_value"] is True
    section_schema = next(v for k, v in schema.items() if k == "display_views").schema.schema
    assert [str(k) for k in section_schema] == ["pattern", "radar", "weather", "calendar"]
    assert {str(k): k.default() for k in section_schema} == DEFAULT_DISPLAY_VIEWS


async def test_display_views_are_stored_as_overrides(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    result = await _views_step(hass, entry, {"display_views": {"weather": "info"}})
    assert result["type"] is FlowResultType.MENU
    assert entry.options == {
        **EXPERT,
        "display_views": {**DEFAULT_DISPLAY_VIEWS, "weather": "info"},
    }
    result = await _views_step(hass, entry, {"display_views": {"weather": "weather"}})
    assert entry.options == EXPERT  # back to the default: nothing stored


async def test_untouched_views_step_stores_nothing_and_keeps_extra_mappings(
    hass: HomeAssistant,
) -> None:
    extra = {**EXPERT, "display_views": {**DEFAULT_DISPLAY_VIEWS, "map": "x"}}
    entry = add_main_entry(hass, options=extra)
    result = await _views_step(hass, entry, {})
    assert result["type"] is FlowResultType.MENU
    assert entry.options == extra


EXPERT = {"expert_mode": True}
MENU = [
    "search",
    "general",
    "assistant",
    "voice",
    "devices",
    "modules",
]  # + "advanced" in expert mode
MODULES = [
    "memory",
    "music",
    "web_search",
    "good_night",
    "display_agent",
    "local_commands",
    "weather",
    "calendars",
]
# (step, submenu) -> keys a normal user sees / keys that only the expert mode adds
NORMAL_KEYS = {
    ("general", None): {
        "user_name",
        "search_city",
        "chip_titles",
        "rain_threshold",
        "time_format",
        "expert_mode",
    },
    ("assistant", None): {
        "main_agent",
        "scripts",
        "default_task",
        "costs",
        "cost_limit",
        "turn_log",
    },
    ("voice", None): {"speech", "speech_backend", "smart_turn"},
    ("memory", "modules"): {"memory", "memory_notes"},
    ("music", "modules"): {"music"},
    ("web_search", "modules"): {"web_search", "tavily_api_key", "search_notes"},
    ("good_night", "modules"): {
        "good_night",
        "no_alarm_after",
        "wake_earliest",
        "lead_online",
        "lead_unknown",
        "lead_place",
        "good_night_lights",
        "lights_from",
        "lights_until",
    },
    ("display_agent", "modules"): {"display_agent", "display_notes"},
    ("local_commands", "modules"): {"local_commands"},
    ("weather", "modules"): {"weather_entity", "hours", "days"},
    ("calendars", "modules"): {"calendar", "calendar_list", "display_card"},
}
MEMORY_PROMPTS = {"prompt_texts"}  # the folded section with the prompt texts
# fields that the expert mode replaces by a fuller version of the same thing
REPLACED = {("assistant", None): {"scripts"}}
EXPERT_KEYS = {
    ("general", None): {
        "event_ahead_min",
        "rain_ahead_h",
        "reminder_ahead_h",
        "language",
        "debug",
    },
    ("assistant", None): {"prompt_tail", "assistant_tools", "llm_warmup", "own_timer_tools"},
    ("voice", None): {
        "speech_max_seconds",
        "speech_start_timeout",
        "turn_pause",
        "turn_threshold",
    },
    ("memory", "modules"): {
        "consolidate_at",
        *MEMORY_PROMPTS,
    },
    ("web_search", "modules"): {
        "search_limit",
        "search_fallback_agent",
        "search_tool",
        "prompt_texts",
    },
    ("display_agent", "modules"): {
        "display_catalog",
        "tool_views",
        "prompt_texts",
    },
    ("advanced", None): {
        "home_view",
        "answer_view",
        "display_views",
        "views",
        "cost_notice",
        "cost_save",
        "cost_stop",
        "prices",
        "price_per_minute",
        "price_web_search",
        "pipeline",
        "fallback_agent",
        "pause_entity",
    },
}
ALL_STEPS = [*NORMAL_KEYS, *(k for k in EXPERT_KEYS if k not in NORMAL_KEYS)]


def step_args(step, sub):
    return (sub, step) if sub else (step, None)


async def _form(hass: HomeAssistant, entry, step, sub):
    top, inner = step_args(step, sub)
    return await _step(hass, entry, top, sub=inner)


async def test_main_entry_options_open_the_menu(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass)
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert menu["type"] is FlowResultType.MENU and menu["step_id"] == "init"
    assert menu["menu_options"] == MENU
    modules = await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": "modules"}
    )
    assert modules["type"] is FlowResultType.MENU and modules["menu_options"] == MODULES


async def test_a_saved_page_is_stored_and_leads_back_to_its_menu(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass)
    form = await open_page(hass, entry, "weather")
    back = await hass.config_entries.options.async_configure(form["flow_id"], {"hours": 24})
    assert back["type"] is FlowResultType.MENU and back["step_id"] == "modules"
    assert entry.options == {"hours": 24}  # saved right away, the dialog closes with its X
    again = await hass.config_entries.options.async_configure(
        back["flow_id"], {"next_step_id": "memory"}
    )
    await hass.config_entries.options.async_configure(again["flow_id"], {"memory": True})
    assert entry.options == {"hours": 24, "memory": True}


async def test_expert_mode_adds_the_advanced_page_to_the_menu(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert menu["menu_options"] == [*MENU, "advanced"]


@pytest.mark.parametrize(("step", "sub"), NORMAL_KEYS)
async def test_a_normal_user_sees_only_the_normal_fields(hass: HomeAssistant, step, sub) -> None:
    entry = add_main_entry(hass)
    form = await _form(hass, entry, step, sub)
    assert form["type"] is FlowResultType.FORM and form["step_id"] == step
    assert {str(key) for key in form["data_schema"].schema} == NORMAL_KEYS[(step, sub)]


@pytest.mark.parametrize(("step", "sub"), ALL_STEPS)
async def test_expert_mode_adds_the_expert_fields(hass: HomeAssistant, step, sub) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    form = await _form(hass, entry, step, sub)
    expected = (
        NORMAL_KEYS.get((step, sub), set()) - REPLACED.get((step, sub), set())
    ) | EXPERT_KEYS.get((step, sub), set())
    assert {str(key) for key in form["data_schema"].schema} == expected


async def test_openai_fields_show_only_with_the_openai_backend(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass, options={**EXPERT, "speech_backend": "openai_streaming"})
    keys = {str(key) for key in (await _form(hass, entry, "voice", None))["data_schema"].schema}
    assert {"speech_model", "speech_prompt", "speech_keywords"} <= keys


def test_every_form_field_has_a_label_in_both_languages() -> None:
    import json
    from pathlib import Path

    folder = Path(__file__).parent.parent / "custom_components" / DOMAIN / "translations"
    texts = {
        lang: json.loads((folder / f"{lang}.json").read_text())["options"]["step"]
        for lang in ("de", "en")
    }
    assert texts["de"].keys() == texts["en"].keys()
    for step in {s for s, _ in ALL_STEPS} | {"modules", "init", "device"}:
        assert texts["de"][step].keys() == texts["en"][step].keys(), step
    for lang, steps in texts.items():
        for step, sub in ALL_STEPS:
            keys = NORMAL_KEYS.get((step, sub), set()) | EXPERT_KEYS.get((step, sub), set())
            data = steps[step]["data"]
            shown = keys - {"display_views", "display_card", "prompt_texts"}
            assert shown <= data.keys(), (lang, step, shown - data.keys())
            assert all(data[k] for k in shown), (lang, step)


SWITCH = {"calendars": "calendar"}  # the option that switches the calendar tool on


async def test_module_steps_start_with_their_switch(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    for step in ("memory", "web_search", "good_night", "display_agent", "calendars"):
        form = await _form(hass, entry, step, "modules")
        assert str(next(iter(form["data_schema"].schema))) == SWITCH.get(step, step)


@pytest.mark.parametrize(("step", "sub"), ALL_STEPS)
async def test_every_step_keeps_the_keys_of_the_others(hass: HomeAssistant, step, sub) -> None:
    others = {"future_key": 1, "other_url": "https://dav.test", "other_rows": []}
    stored = {"user_name": "Alex", "music": True, **others}
    if (step, sub) not in NORMAL_KEYS:
        stored |= EXPERT  # the step is only there in expert mode
    entry = add_main_entry(hass, options=dict(stored))
    form = await _form(hass, entry, step, sub)
    result = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert result["type"] is FlowResultType.MENU, step
    own = NORMAL_KEYS.get((step, sub), set())
    for key, value in stored.items():
        if key not in own:
            assert entry.options[key] == value, (step, key)


async def test_hidden_expert_values_stay_while_the_step_is_saved(hass: HomeAssistant) -> None:
    expert_values = {
        "assistant_tools": [{"name": "t", "description": "d", "script": "script.t"}],
        "prompts": {"web_search_instruction": "own text"},
        "tool_views": [{"tool": "x", "actions": ["a"], "view": "info"}],
        "views": [BOARD],
        "calendar_list": [{"entity": "calendar.x", "name": "X"}],
        "fallback_agent": "conversation.other",
        "speech_model": "m1",
        "turn_pause": 0.9,
        "memory_task": "ai_task.m2",
        "search_agent": "conversation.search",
        "display_task": "ai_task.m3",
        "geocoder_url": "https://geo.test",
        "pause_entity": "input_boolean.pause",
        "debug": True,
        "home_view": "info",
    }
    entry = add_main_entry(hass, options=dict(expert_values))
    for step, sub in NORMAL_KEYS:
        form = await _form(hass, entry, step, sub)
        result = await hass.config_entries.options.async_configure(form["flow_id"], {})
        assert result["type"] is FlowResultType.MENU, step
        assert {k: entry.options[k] for k in expert_values} == expert_values, step


async def test_new_fields_default_to_empty_and_are_not_stored(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass)
    for step, sub in (("general", None), ("calendars", "modules"), ("weather", "modules")):
        form = await _form(hass, entry, step, sub)
        shown = {str(k): prefill(k) for k in form["data_schema"].schema}
        if step == "general":
            assert shown["chip_titles"] == "fewer"
            assert shown["expert_mode"] is False
        if step == "calendars":
            assert shown["calendar_list"] == []
        await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert dict(entry.options) == {}


async def test_expert_mode_is_stored_and_switched_off_again(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass)
    await _step(hass, entry, "general", {"expert_mode": True})
    assert entry.options == EXPERT
    await _step(hass, entry, "general", {"expert_mode": False})
    assert entry.options == {}


async def test_general_step_shows_what_it_takes_from_home_assistant(hass: HomeAssistant) -> None:
    hass.config.language, hass.config.location_name = "de", "Springfield"
    hass.states.async_set("person.alex", "home", {"friendly_name": "Alex"})
    hass.states.async_set("weather.a", "sunny")
    entry = add_main_entry(hass)
    form = await _step(hass, entry, "general")
    assert form["description_placeholders"] == {
        "language": "de",
        "time_format": "auto",
        "user_name": "Alex",
    }
    form = await _step(hass, entry, "modules", sub="weather")
    assert form["description_placeholders"] == {"weather_entity": "weather.a"}


async def test_general_step_stores_language_and_time_format(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    await _step(hass, entry, "general", {"language": "de", "time_format": "12"})
    assert entry.options == {**EXPERT, "language": "de", "time_format": "12"}


async def test_card_options_are_stored_flat(hass: HomeAssistant, satellite) -> None:
    entry = (await _create(hass, satellite.satellite))["result"]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"cards": {"background": "/local/openvoicedisplay/background.jpg"}},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["background"] == "/local/openvoicedisplay/background.jpg"
    assert "cards" not in entry.options
    # shown again pre-filled; cleared, the keys disappear (empty = card defaults)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    cards = next(k for k in result["data_schema"].schema if str(k) == "cards")
    fields = result["data_schema"].schema[cards].schema.schema
    assert {str(k): prefill(k) for k in fields} == {
        "background": "/local/openvoicedisplay/background.jpg",
    }
    await hass.config_entries.options.async_configure(result["flow_id"], {"cards": {}})
    assert "background" not in entry.options


def test_the_prompt_section_has_its_labels_in_both_languages() -> None:
    import json
    from pathlib import Path

    folder = Path(__file__).parent.parent / "custom_components" / DOMAIN / "translations"
    for lang in ("de", "en"):
        steps = json.loads((folder / f"{lang}.json").read_text())["options"]["step"]
        for step, names in (
            ("memory", 4),
            ("web_search", 1),
            ("display_agent", 3),
        ):
            sec = steps[step]["sections"]["prompt_texts"]
            assert sec["name"] and len(sec["data"]) == names, (lang, step)


async def test_a_second_install_flow_while_one_is_open_is_aborted(hass: HomeAssistant) -> None:
    await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    second = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert second["type"] is FlowResultType.ABORT


async def test_saving_the_device_options_drops_links_equal_to_the_derived(
    hass: HomeAssistant, satellite
) -> None:
    entry = (await _create(hass, satellite.satellite))["result"]
    hass.config_entries.async_update_entry(
        entry, options={"browser_id": "dev-1", CONF_ALARM: satellite.alarm}
    )
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["description_placeholders"]["device"] == "VACA 0a1b2c3d4"
    await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert CONF_ALARM not in entry.options


async def test_unchanged_device_options_store_no_defaults_and_no_floats(
    hass: HomeAssistant, satellite
) -> None:
    entry = (await _create(hass, satellite.satellite))["result"]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert entry.options == {}
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "alarm_display": {"alarm_return_seconds": 20.0},
            "auto_brightness": {"brightness_max": 100.0},
        },
    )
    assert entry.options["alarm_return_seconds"] == 20
    assert isinstance(entry.options["alarm_return_seconds"], int)
    assert "brightness_max" not in entry.options


async def test_flows_load_the_language_files_in_the_executor(hass: HomeAssistant) -> None:
    """A flow can run before `async_setup`: its first step loads the resources off the loop."""
    from unittest.mock import patch

    from custom_components.openvoicedisplay import resources

    entry = add_main_entry(hass)
    for start in (
        lambda: hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        ),
        lambda: hass.config_entries.options.async_init(entry.entry_id),
    ):
        resources._loaded = False
        with patch.object(resources, "preload", wraps=resources.preload) as preload:
            await start()
        assert preload.call_count == 1
        assert resources._loaded
        await start()  # already loaded: nothing is read again
        assert preload.call_count == 1


async def test_modules_menu_carries_each_feature_state(hass: HomeAssistant) -> None:
    entry = add_main_entry(hass, options={"memory": True})
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    modules = await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": "modules"}
    )
    states = json.loads(modules["description_placeholders"]["states"])
    assert states["memory"] is True and states["music"] is False
    assert "weather" not in states  # no switch: nothing to say


async def test_general_page_names_only_the_home_assistant_name(hass: HomeAssistant) -> None:
    hass.states.async_set("person.sam", "home", {"friendly_name": "Sam"})
    entry = add_main_entry(hass, options={"user_name": "Robin"})
    form = await open_page(hass, entry, "general")
    assert form["description_placeholders"]["user_name"] == "Sam"
