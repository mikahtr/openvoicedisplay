"""Settings usability: views as choices, tuning only for experts, translated select options and
description placeholders that carry codes (the translation chooses the words)."""

import json
import re
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, section
from homeassistant.helpers import selector
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay import settings
from custom_components.openvoicedisplay.const import CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.device_options_flow import EXPERT_KEYS, VIEW_KEYS
from custom_components.openvoicedisplay.display.views import DEFAULT_VIEWS
from tests.settings_nav import open_page
from tests.test_config_flow import add_main_entry

TRANSLATIONS = {
    lang: json.loads(
        (Path(settings.__file__).parent / "translations" / f"{lang}.json").read_text("utf-8")
    )
    for lang in ("de", "en")
}
BOARD = {"name": "board", "card": {"type": "custom:b"}}


async def device_form(hass: HomeAssistant, satellite, main: dict) -> tuple[ConfigEntry, dict]:
    add_main_entry(hass, options=main)
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()  # the platforms of both entries are up before the test ends
    return entry, await hass.config_entries.options.async_init(entry.entry_id)


def device_fields(form: dict) -> dict[str, selector.Selector]:
    fields = {}
    for value in form["data_schema"].schema.values():
        if isinstance(value, section):
            fields.update({str(k): v for k, v in value.schema.schema.items()})
    return fields


async def test_device_view_fields_choose_among_the_views_that_exist(hass, satellite) -> None:
    _, form = await device_form(hass, satellite, {"views": [BOARD]})
    fields = device_fields(form)
    shipped = [v["name"] for v in DEFAULT_VIEWS]
    for key in VIEW_KEYS:
        config = fields[key].config
        assert config["options"] == [*shipped, "board"]
        assert config["translation_key"] == "view" and not config["custom_value"]


async def test_device_view_field_keeps_a_stored_name_that_is_gone(hass, satellite) -> None:
    add_main_entry(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={"alarm_view": "retired"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert "retired" in device_fields(form)["alarm_view"].config["options"]


async def test_tuning_is_only_in_the_expert_form_and_stays_stored(hass, satellite) -> None:
    entry, form = await device_form(hass, satellite, {})
    assert not set(EXPERT_KEYS) & set(device_fields(form))
    entry_options = {"brightness_factor": 7.0, "night_lux": 3.0, "alarm_return_seconds": 30}
    hass.config_entries.async_update_entry(entry, options=entry_options)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        form["flow_id"], {"alarm_display": {"alarm_return_seconds": 30}}
    )
    assert dict(entry.options) == entry_options  # hidden values are not dropped by a save


async def test_expert_form_has_the_tuning(hass, satellite) -> None:
    _, form = await device_form(hass, satellite, {"expert_mode": True})
    assert set(EXPERT_KEYS) <= set(device_fields(form))


async def test_speech_backend_options_are_translated_by_the_selector(hass) -> None:
    form = await open_page(hass, add_main_entry(hass), "voice")
    config = next(v for k, v in form["data_schema"].schema.items() if k == "speech_backend").config
    assert config["translation_key"] == "speech_backend"
    assert [o["value"] for o in config["options"][:2]] == ["auto", "openai_streaming"]


def test_translated_selects_have_every_option_in_both_languages() -> None:
    wanted = {
        "view": [v["name"] for v in DEFAULT_VIEWS],
        "speech_backend": ["auto", "openai_streaming"],
        "wake_sound": ["on", "off"],
    }
    for lang, file in TRANSLATIONS.items():
        for key, options in wanted.items():
            assert set(options) <= set(file["selector"][key]["options"]), (lang, key)


async def test_every_placeholder_of_a_page_text_has_a_value(hass, satellite) -> None:
    """The `{name}` of a step's description and field helps find a value in the page's
    placeholders (the texts hold the words, the placeholders only codes and values)."""
    hass.config.language = "en"
    _, device = await device_form(hass, satellite, {"memory": True, "main_agent": "conversation.x"})
    entry = settings.main_entry(hass)  # the one main entry: a second would double every platform
    pages = {"assistant": await open_page(hass, entry, "assistant"), "device": device}
    pages["devices"] = await open_page(hass, entry, "devices")
    for step, form in pages.items():
        for lang, file in TRANSLATIONS.items():
            page = file["options"]["step"][step]
            texts = [page["description"], *page.get("data_description", {}).values()]
            used = set(re.findall(r"\{(\w+)\}", " ".join(texts)))
            shown = {str(k) for k in form["data_schema"].schema}
            assert used - set(form["description_placeholders"]) - {"query"} == set(), (lang, step)
            assert form["type"] is FlowResultType.FORM and shown
