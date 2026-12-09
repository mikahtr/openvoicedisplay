"""Settings v2: the lists (scripts, calendars, views) and the prompts in the options flow."""

import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import selector
from homeassistant.setup import async_setup_component

from custom_components.openvoicedisplay.assistant.tools import tools_from_entry, trivial_tools
from custom_components.openvoicedisplay.data_sources.calendar import (
    calendars_from_entry,
    default_calendar_name,
    good_night_ignored,
    read_only_names,
    source_names,
)
from custom_components.openvoicedisplay.display.views import views_from_entry
from custom_components.openvoicedisplay.prompts import is_valid_replacement, prompt, with_notes
from tests.test_config_flow import EXPERT, _form, _step, add_main_entry

MEMORY = {
    "name": "memory",
    "description": "Remember things",
    "builtin": "memory",
    "parameters": {"type": "object", "properties": {"action": {"type": "string"}}},
}
LAMP = {"name": "lamp", "description": "Switch the lamp", "script": "script.lamp"}


def fields_of(form, key: str) -> dict[str, dict]:
    sel = next(v for k, v in form["data_schema"].schema.items() if str(k) == key)
    assert isinstance(sel, selector.ObjectSelector)
    return sel.config["fields"]


# ---- scripts of the assistant: the plain choice is a view on the rows ----


async def test_choosing_scripts_creates_rows_from_the_scripts_own_description(hass) -> None:
    assert await async_setup_component(
        hass,
        "script",
        {
            "script": {
                "timer": {"description": "Set a timer", "sequence": []},
                "lamp": {"alias": "Lamp script", "sequence": []},
            }
        },
    )
    entry = add_main_entry(hass, options={"assistant_tools": [MEMORY]})
    result = await _step(hass, entry, "assistant", {"scripts": ["script.timer", "script.lamp"]})
    assert result["type"] is FlowResultType.MENU
    assert entry.options["assistant_tools"] == [
        MEMORY,  # a built-in function is not touched by the plain choice
        {"name": "timer", "description": "Set a timer", "script": "script.timer"},
        {"name": "lamp", "description": "Lamp script", "script": "script.lamp"},
    ]
    assert [t.name for t in tools_from_entry(hass, entry)] == ["memory", "timer", "lamp"]


async def test_deselecting_a_script_removes_its_row_and_keeps_the_edited_others(hass) -> None:
    edited = {**LAMP, "description": "Only when asked", "view": "info", "view_actions": ["on"]}
    other = {"name": "fan", "description": "Fan", "script": "script.fan"}
    entry = add_main_entry(hass, options={"assistant_tools": [edited, other]})
    form = await _form(hass, entry, "assistant", None)
    scripts = next(k for k in form["data_schema"].schema if str(k) == "scripts")
    assert scripts.default() == ["script.lamp", "script.fan"]  # the rows, as a plain choice
    await hass.config_entries.options.async_configure(form["flow_id"], {"scripts": ["script.lamp"]})
    assert entry.options["assistant_tools"] == [edited]


async def test_the_expert_rows_and_the_plain_choice_never_contradict(hass) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    hass.states.async_set("script.lamp", "off")
    form = await _form(hass, entry, "assistant", None)
    assert "scripts" not in {str(k) for k in form["data_schema"].schema}  # one list, not two
    rows = [
        LAMP,
        MEMORY,
        {"name": "fan", "description": "Fan", "script": "script.fan", "trivial": True},
    ]
    await hass.config_entries.options.async_configure(form["flow_id"], {"assistant_tools": rows})
    assert entry.options["assistant_tools"] == rows
    assert trivial_tools(entry) == ["fan"]
    # without the expert mode the plain choice shows exactly the scripts of those rows
    hass.config_entries.async_update_entry(entry, options={**entry.options, "expert_mode": False})
    form = await _form(hass, entry, "assistant", None)
    scripts = next(k for k in form["data_schema"].schema if str(k) == "scripts")
    assert scripts.default() == ["script.lamp", "script.fan"]


async def test_expert_rows_drop_empty_values_and_are_checked(hass) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    row = {**LAMP, "trivial": False, "view": "", "parameters": {}}
    await _step(hass, entry, "assistant", {"assistant_tools": [row]})
    assert entry.options["assistant_tools"] == [LAMP]
    for rows, error in (
        ([LAMP, LAMP], "duplicate_tool_name"),
        ([{"name": "bad name", "description": "d", "script": "script.x"}], "invalid_tool"),
        ([{"name": "x", "description": "d"}], "invalid_tool"),  # neither script nor function
        ([{**LAMP, "view": "info"}], "invalid_tool"),  # a view needs its actions
        ([{"name": "x", "description": "d", "builtin": "memory"}], "invalid_tool"),
    ):
        result = await _step(hass, entry, "assistant", {"assistant_tools": rows})
        assert result["errors"] == {"assistant_tools": error}, rows
    assert entry.options["assistant_tools"] == [LAMP]


async def test_the_script_choice_keeps_the_typed_input_after_an_error(hass) -> None:
    entry = add_main_entry(hass, options={"memory": True})  # no AI task entity: refused
    result = await _step(hass, entry, "assistant", {"scripts": ["script.lamp"]})
    assert result["errors"] == {"default_task": "no_ai_task"}
    scripts = next(k for k in result["data_schema"].schema if str(k) == "scripts")
    assert scripts.description["suggested_value"] == ["script.lamp"]
    assert "assistant_tools" not in entry.options


# ---- calendars: one row each ----


async def test_calendar_rows_are_stored_without_their_empty_flags(hass) -> None:
    entry = add_main_entry(hass)
    rows = [
        {"entity": "calendar.work", "color": [1, 2, 3], "hidden": False, "read_only": True},
        {"entity": "calendar.home", "default": True, "skip_good_night": True},
    ]
    result = await _step(hass, entry, "modules", {"calendar_list": rows}, sub="calendars")
    assert result["type"] is FlowResultType.MENU
    assert entry.options["calendar_list"] == [
        {"entity": "calendar.work", "color": [1, 2, 3], "read_only": True},
        {"entity": "calendar.home", "default": True, "skip_good_night": True},
    ]
    hass.states.async_set("calendar.work", "off", {"friendly_name": "Work"})
    hass.states.async_set("calendar.home", "off", {"friendly_name": "Home"})
    assert good_night_ignored(entry) == ["calendar.home"]
    assert default_calendar_name(hass, entry) == "Home"
    assert read_only_names(hass, entry) == {"Work"}
    assert calendars_from_entry(hass, entry)[0] == {"entity": "calendar.work", "color": "#010203"}
    assert source_names(entry) == []  # no names: the whole account is searched


@pytest.mark.parametrize(
    ("rows", "error"),
    [
        ([{"entity": "calendar.a"}, {"entity": "calendar.a"}], "duplicate_calendar"),
        (
            [{"entity": "calendar.a", "default": True}, {"entity": "calendar.b", "default": True}],
            "several_default_calendars",
        ),
    ],
)
async def test_calendar_rows_are_checked(hass, rows, error) -> None:
    entry = add_main_entry(hass)
    result = await _step(hass, entry, "modules", {"calendar_list": rows}, sub="calendars")
    assert result["errors"] == {"calendar_list": error}
    assert "calendar_list" not in entry.options


async def test_a_calendar_row_needs_its_calendar(hass) -> None:
    from homeassistant.data_entry_flow import InvalidData

    entry = add_main_entry(hass)
    with pytest.raises(InvalidData):
        await _step(
            hass, entry, "modules", {"calendar_list": [{"color": [1, 2, 3]}]}, sub="calendars"
        )


async def test_the_calendar_name_field_is_there_when_it_can_matter(hass) -> None:
    entry = add_main_entry(hass)
    form = await _form(hass, entry, "calendars", "modules")
    assert "name" not in fields_of(form, "calendar_list")
    hass.config_entries.async_update_entry(entry, options={"calendar_list": [{"name": "Uni"}]})
    form = await _form(hass, entry, "calendars", "modules")  # a stored name must stay valid
    assert "name" in fields_of(form, "calendar_list")
    hass.config_entries.async_update_entry(entry, options=EXPERT)
    form = await _form(hass, entry, "calendars", "modules")
    assert "name" in fields_of(form, "calendar_list")


async def test_calendar_display_settings_are_stored_flat_and_cleared_with_the_field(hass) -> None:
    entry = add_main_entry(hass, options={"geocoder_url": "https://geo.test", "expert_mode": True})
    section = {"calendar_days": 5, "max_events": 20, "geocoding": False}
    await _step(hass, entry, "modules", {"display_card": section}, sub="calendars")
    assert entry.options["calendar_days"] == 5 and entry.options["geocoding"] is False
    assert "geocoder_url" not in entry.options  # emptied with the field
    assert "display_card" not in entry.options


# ---- views ----


async def test_view_rows_keep_only_what_differs_from_the_shipped_views(hass) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    form = await _form(hass, entry, "advanced", None)
    shown = next(k for k in form["data_schema"].schema if str(k) == "views").default()
    assert [v["name"] for v in shown][:2] == ["clock", "alarm"]  # all, shipped ones included
    changed = [
        {"name": "clock", "card": {"type": "builtin:clock", "ui_scale": 2}},
        *shown[1:],
        {"name": "board", "card": {"type": "custom:b"}, "module": "/local/b.js"},
    ]
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"views": changed, "home_view": "board"}
    )
    assert result["type"] is FlowResultType.MENU
    assert entry.options["views"] == [changed[0], changed[-1]]
    assert entry.options["home_view"] == "board"
    assert [v.name for v in views_from_entry(entry)][-1] == "board"


@pytest.mark.parametrize(
    "rows",
    [
        [{"name": "a", "card": {"type": "builtin:nope"}}],
        [{"name": "a", "card": {"x": 1}}],
        [{"name": "a", "card": {"type": "x"}}, {"name": "a", "card": {"type": "y"}}],
        [{"name": "", "card": {"type": "x"}}],
    ],
)
async def test_invalid_view_rows_are_refused(hass, rows) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    result = await _step(hass, entry, "advanced", {"views": rows})
    assert result["errors"] == {"views": "invalid_views"}
    assert "views" not in entry.options


# ---- prompts ----


async def test_expert_prompt_fields_are_prefilled_with_the_built_in_text(hass) -> None:
    hass.config.language = "de"
    entry = add_main_entry(hass, options=EXPERT)
    form = await _form(hass, entry, "memory", "modules")
    (texts,) = (v for k, v in form["data_schema"].schema.items() if str(k) == "prompt_texts")
    assert texts.options == {"collapsed": True}
    defaults = {str(k): k.default() for k in texts.schema.schema}
    assert defaults == {
        f"prompt_{name}": prompt("de", name)
        for name in (
            "memory_extract",
            "memory_consolidate",
            "memory_not_remember",
            "memory_sensitive",
        )
    }
    for sel in texts.schema.schema.values():
        assert sel.config["multiline"] is True


async def test_normal_users_get_no_prompt_fields_but_own_instructions(hass) -> None:
    entry = add_main_entry(hass)
    form = await _form(hass, entry, "memory", "modules")
    keys = {str(k) for k in form["data_schema"].schema}
    assert keys == {"memory", "memory_notes"}
    await hass.config_entries.options.async_configure(
        form["flow_id"], {"memory": True, "memory_notes": "Never remember my shoe size"}
    )
    assert entry.options["memory_notes"] == "Never remember my shoe size"


async def test_only_changed_prompts_are_stored(hass) -> None:
    hass.config.language = "de"
    entry = add_main_entry(hass, options={**EXPERT, "prompts": {"memory_sensitive": "old {name}"}})
    base = {f"prompt_{n}": prompt("de", n) for n in ("memory_extract", "memory_consolidate")}
    sensitive = {"prompt_memory_sensitive": "old {name}"}
    # untouched (the stored one is prefilled, the others are the built-in text): nothing new
    await _step(hass, entry, "modules", {"prompt_texts": {**base, **sensitive}}, sub="memory")
    assert entry.options["prompts"] == {"memory_sensitive": "old {name}"}
    # a changed text is stored, the built-in text or an empty field brings the default back
    changed = {**base, "prompt_memory_extract": "Remember {name} well. {not_remember} {sensitive}"}
    await _step(
        hass,
        entry,
        "modules",
        {"prompt_texts": {**changed, "prompt_memory_sensitive": ""}},
        sub="memory",
    )
    assert entry.options["prompts"] == {"memory_extract": changed["prompt_memory_extract"]}
    await _step(hass, entry, "modules", {"prompt_texts": base}, sub="memory")
    assert "prompts" not in entry.options


async def test_a_prompt_with_an_unknown_placeholder_is_refused(hass) -> None:
    entry = add_main_entry(hass, options=EXPERT)
    for text in ("Hello {nobody}", "A single { brace"):
        result = await _step(
            hass, entry, "modules", {"prompt_texts": {"prompt_memory_extract": text}}, sub="memory"
        )
        assert result["errors"] == {
            "prompt_memory_extract": "invalid_prompt",
            "base": "invalid_prompt",
        }, text
    assert "prompts" not in entry.options


async def test_prompts_of_other_modules_stay_when_a_step_is_saved(hass) -> None:
    entry = add_main_entry(hass, options={**EXPERT, "prompts": {"other_system": "mine {name}"}})
    await _step(hass, entry, "modules", {"memory": True}, sub="memory")
    assert entry.options["prompts"]["other_system"] == "mine {name}"


def test_replacement_rules() -> None:
    assert is_valid_replacement("de", "memory_extract", "Merke {name}. {{today}} {sensitive}", True)
    assert not is_valid_replacement("de", "memory_extract", "{other}", True)
    assert is_valid_replacement(
        "de", "display_agent_outro", "braces { are } fine here", False
    )  # raw text


def test_own_instructions_follow_the_built_in_text() -> None:
    assert with_notes("built-in", "mine") == "built-in\n\nmine"
    assert with_notes("built-in", "") == "built-in"
    assert with_notes("built-in", None) == "built-in"


def test_memory_prompts_use_overrides_and_append_own_notes_last() -> None:
    from custom_components.openvoicedisplay.assistant.memory.prompts import prompts

    plain = prompts("Alex", "de")
    own = prompts("Alex", "de", {"memory_extract": "Remember {name}. {{today}}"}, "no {shoes}")
    assert own.extract == "Remember Alex. {today}\n\nno {{shoes}}"
    assert own.consolidate == plain.consolidate + "\n\nno {{shoes}}"  # the stable part first
    assert own.extract.format(today="2026-10-18").endswith("no {shoes}")


def test_display_prompt_replacement_and_notes() -> None:
    from custom_components.openvoicedisplay.assistant.display_agent.logic import build

    catalog = {"views": {"weather": "w"}, "patterns": {}, "fields": {}}
    plain, _ = build(catalog, "Alex", "de")
    system, _ = build(catalog, "Alex", "de", {"display_agent_outro": "THE END"}, "prefer maps")
    assert system.startswith(plain.split("\n")[0])
    assert system.endswith("THE END\n\nprefer maps")
    assert "THE END" not in plain
