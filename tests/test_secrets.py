"""Secrets never go back to the browser: no options page shows a stored key, the field is a
password field, and a field left empty keeps the stored value."""

import json

import probatio
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_validation as cv
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.assistant.bundled import BUNDLED
from custom_components.openvoicedisplay.assistant.options_flow import main_menu, modules_menu
from custom_components.openvoicedisplay.const import DOMAIN
from tests.settings_nav import open_page

SECRET = "tvly-STORED-SECRET"
PAGES = [p for p in main_menu(True) if p not in ("modules", "search")] + modules_menu(BUNDLED)


def stored(hass: HomeAssistant, **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        version=2,
        options={"expert_mode": True, "tavily_api_key": SECRET, **options},
    )
    entry.add_to_hass(hass)
    return entry


def sent_to_browser(form) -> str:
    """What the frontend receives for the form (schema with defaults and suggestions)."""
    schema = probatio.to_field_list(form["data_schema"], custom_serializer=cv.custom_serializer)
    return json.dumps(
        [schema, form.get("description_placeholders"), form.get("errors")], default=str
    )


@pytest.mark.parametrize("page", PAGES)
async def test_no_page_sends_a_stored_secret_to_the_browser(hass: HomeAssistant, page) -> None:
    form = await open_page(hass, stored(hass), page)
    assert SECRET not in sent_to_browser(form)


async def test_the_key_is_a_password_field(hass: HomeAssistant) -> None:
    form = await open_page(hass, stored(hass), "web_search")
    field = probatio.to_field_list(form["data_schema"], custom_serializer=cv.custom_serializer)
    (key,) = [f for f in field if f["name"] == "tavily_api_key"]
    assert key["selector"]["text"]["type"] == "password"


async def test_a_rejected_page_does_not_echo_the_key(hass: HomeAssistant) -> None:
    entry = stored(hass)
    form = await open_page(hass, entry, "web_search")
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {"web_search": True, "tavily_api_key": "tvly-TYPED-SECRET", "search_limit": float("nan")},
    )
    assert result["type"] is FlowResultType.FORM and result["errors"]
    assert "TYPED-SECRET" not in sent_to_browser(result)
    assert entry.options["tavily_api_key"] == SECRET


@pytest.mark.parametrize(("typed", "result_key"), [({}, SECRET), ({"tavily_api_key": ""}, SECRET)])
async def test_an_empty_field_keeps_the_stored_key(hass: HomeAssistant, typed, result_key) -> None:
    entry = stored(hass)
    form = await open_page(hass, entry, "web_search")
    await hass.config_entries.options.async_configure(
        form["flow_id"], {"web_search": True, **typed}
    )
    assert entry.options["tavily_api_key"] == result_key


async def test_a_typed_key_replaces_the_stored_one(hass: HomeAssistant) -> None:
    entry = stored(hass)
    form = await open_page(hass, entry, "web_search")
    await hass.config_entries.options.async_configure(
        form["flow_id"], {"web_search": True, "tavily_api_key": "tvly-NEW"}
    )
    assert entry.options["tavily_api_key"] == "tvly-NEW"
