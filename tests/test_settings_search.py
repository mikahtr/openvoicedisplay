"""Search in the OpenVoiceDisplay settings: words of field labels, page names and help texts."""

import json

from homeassistant.data_entry_flow import FlowResultType

from custom_components.openvoicedisplay.assistant.settings_search import PATH_SEP as SEP
from custom_components.openvoicedisplay.assistant.settings_search import find_hits
from tests.test_config_flow import EXPERT, add_main_entry


def item(page, path, label="", help_text=""):
    return {"page": page, "path": path, "label": label, "help": help_text}


INDEX = [
    item(
        "chips", "Display" + SEP + "Clock & chips", "Long titles on the clock chips", "Fewer chips"
    ),
    item("memory", "Assistant & voice" + SEP + "Memory", "Clock time of the nightly clean-up"),
    item("mail", "Calendar & planner" + SEP + "Mail", "Accounts"),
    item("costs", "Costs & limit", "Daily limit"),
    item("web_search", "Assistant & voice" + SEP + "Web search", "On", "Counts to the daily limit"),
]


def pages(query):
    return [hit["page"] for hit in find_hits(INDEX, query)]


def test_label_and_choice_words_find_their_page() -> None:
    assert pages("chips") == ["chips"]
    assert pages("fewer chips") == ["chips"]  # a choice of a select field
    label = "Display" + SEP + "Clock & chips: Long titles on the clock chips"
    assert [hit["label"] for hit in find_hits(INDEX, "chips")] == [label]


def test_word_forms_compounds_and_short_words() -> None:
    assert pages("account") == ["mail"]  # same stem
    assert pages("dai lim") == ["costs"]  # short words at the start of a word
    assert pages("ail") == []  # ... but not inside one ("mail", "daily")
    assert pages("xyz") == [] and pages("  ") == []


def test_a_word_on_its_own_ranks_first_and_help_only_hits_give_way() -> None:
    assert pages("clock") == ["chips", "memory"]  # "Clock & chips" before "Clock time"
    assert pages("limit") == ["costs"]  # web search only mentions it in its help text


async def _search(hass, entry, query):
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": "search"}
    )
    return await hass.config_entries.options.async_configure(form["flow_id"], {"query": query})


async def test_search_lists_pages_and_opens_them(hass) -> None:
    hass.config.language = "en"
    entry = add_main_entry(hass)
    hits = await _search(hass, entry, "chips")
    assert hits["type"] is FlowResultType.MENU and hits["step_id"] == "search_results"
    assert list(hits["menu_options"]) == ["general", "search"]
    assert hits["menu_options"]["general"].startswith("General: Info on the clock")
    # the panel labels the hits itself: where each page is and which fields matched
    assert json.loads(hits["description_placeholders"]["hits"]) == {
        "general": {"menu": "init", "fields": [["", "chip_titles"]]}
    }
    page = await hass.config_entries.options.async_configure(
        hits["flow_id"], {"next_step_id": "general"}
    )
    assert page["type"] is FlowResultType.FORM and page["step_id"] == "general"


async def test_nothing_found_and_hidden_expert_fields(hass) -> None:
    hass.config.language = "en"
    entry = add_main_entry(hass)
    result = await _search(hass, entry, "pattern catalog")
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"query": "no_match"}
    hass.config_entries.async_update_entry(entry, options=EXPERT)
    result = await _search(hass, entry, "pattern catalog")
    assert "display_agent" in result["menu_options"]


def test_hits_name_the_menu_and_the_fields_for_clients_that_label_them_themselves() -> None:
    index = [
        {
            **item("memory", "Modules" + SEP + "Memory", "Embeddings from"),
            "menu": "modules",
            "section": "",
            "key": "embed",
        },
        {
            **item("memory", "Modules" + SEP + "Memory", "Folded prompt"),
            "menu": "modules",
            "section": "prompt_texts",
            "key": "prompt",
        },
    ]
    assert find_hits(index, "embeddings") == [
        {
            "page": "memory",
            "label": "Modules" + SEP + "Memory: Embeddings from",
            "menu": "modules",
            "fields": [["", "embed"]],
        }
    ]
    assert find_hits(index, "folded")[0]["fields"] == [["prompt_texts", "prompt"]]
