"""Settings registry: defaults in one place, options store overrides only."""

from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay import settings
from custom_components.openvoicedisplay.const import ASSISTANT_ID, DOMAIN
from tests.settings_nav import open_page


def test_get_override_wins_over_default(hass: HomeAssistant) -> None:
    assert settings.get(hass, {"hours": 12}, "hours") == 12


def test_get_static_default(hass: HomeAssistant) -> None:
    assert settings.get(hass, {}, "hours") == 48
    assert settings.get(hass, {}, "fallback_agent") == "conversation.home_assistant"
    assert settings.get(hass, {}, "geocoding") is True


def test_get_unset_value_uses_the_default(hass: HomeAssistant) -> None:
    assert settings.get(hass, {"answer_view": "", "display_views": {}}, "answer_view") == "info"
    assert settings.get(hass, {"display_views": {}}, "display_views")["pattern"] == "visual"


def test_get_keeps_explicit_falsy_overrides(hass: HomeAssistant) -> None:
    assert settings.get(hass, {"trivial_tools": []}, "trivial_tools") == []
    assert settings.get(hass, {"geocoding": False}, "geocoding") is False


def test_get_callable_default_receives_hass(hass: HomeAssistant) -> None:
    with patch.dict(settings.DEFAULTS, {"hours": lambda h: h.config.language}):
        assert settings.get(hass, {}, "hours") == hass.config.language
        assert settings.get(hass, {"hours": 5}, "hours") == 5


def test_user_name_is_the_only_person(hass: HomeAssistant) -> None:
    assert settings.get(hass, {}, "user_name") == ""
    hass.states.async_set("person.alex", "home", {"friendly_name": "Alex"})
    assert settings.get(hass, {}, "user_name") == "Alex"
    assert settings.get(hass, {"user_name": "Sam"}, "user_name") == "Sam"
    hass.states.async_set("person.kim", "home", {"friendly_name": "Kim"})
    assert settings.get(hass, {}, "user_name") == ""  # two people: no guess


def test_search_city_is_empty_unless_set(hass: HomeAssistant) -> None:
    hass.config.location_name = "Springfield"
    assert settings.get(hass, {}, "search_city") == ""
    assert settings.get(hass, {"search_city": "Springfield"}, "search_city") == "Springfield"


def test_weather_entity_is_the_first_weather_entity(hass: HomeAssistant) -> None:
    assert settings.get(hass, {}, "weather_entity") == ""
    hass.states.async_set("weather.z", "sunny")
    hass.states.async_set("weather.a", "sunny")
    hass.states.async_set("sensor.weather_x", "1")
    assert settings.get(hass, {}, "weather_entity") == "weather.a"
    assert settings.get(hass, {"weather_entity": "weather.z"}, "weather_entity") == "weather.z"


def test_language_is_home_assistants_unless_set(hass: HomeAssistant) -> None:
    hass.config.language = "de"
    assert settings.get(hass, {}, "language") == "de"
    assert settings.get(hass, {"language": "en"}, "language") == "en"


def test_derived_values_are_not_stored_as_overrides(hass: HomeAssistant) -> None:
    assert settings.strip(hass, {"user_name": "", "search_city": None, "weather_entity": ""}) == {}


def test_strip_removes_values_equal_to_the_default(hass: HomeAssistant) -> None:
    options = {"hours": 48, "days": 3, "fallback_agent": "conversation.home_assistant"}
    assert settings.strip(hass, options) == {"days": 3}


def test_strip_compares_numbers_and_booleans(hass: HomeAssistant) -> None:
    assert settings.strip(hass, {"turn_pause": 0.7, "geocoding": True, "memory": False}) == {}
    assert settings.strip(hass, {"hours": 48.0, "memory": True, "geocoding": False}) == {
        "memory": True,
        "geocoding": False,
    }


def test_strip_removes_empty_values_when_the_default_is_empty(hass: HomeAssistant) -> None:
    options = {"main_agent": "", "user_name": None, "speech_keywords": [], "display_catalog": ""}
    assert settings.strip(hass, options) == {}
    assert settings.strip(hass, {"main_agent": "conversation.x", "speech_keywords": ["a"]}) == {
        "main_agent": "conversation.x",
        "speech_keywords": ["a"],
    }


def test_strip_keeps_empty_values_when_the_default_is_not_empty(hass: HomeAssistant) -> None:
    assert settings.strip(hass, {"trivial_tools": []}) == {"trivial_tools": []}


def test_strip_keeps_unknown_keys_untouched(hass: HomeAssistant) -> None:
    options = {"future_flag": False, "mail_about": "", "future_key": [], "planner_model": "x"}
    assert settings.strip(hass, options) == options


def test_strip_drops_empty_value_of_a_callable_default(hass: HomeAssistant) -> None:
    with patch.dict(settings.DEFAULTS, {"search_city": lambda hass: "Home"}):
        assert settings.strip(hass, {"search_city": ""}) == {}
        assert settings.strip(hass, {"search_city": "Berlin"}) == {"search_city": "Berlin"}


def test_strip_does_not_modify_its_input(hass: HomeAssistant) -> None:
    options = {"hours": 48, "days": 3}
    settings.strip(hass, options)
    assert options == {"hours": 48, "days": 3}


async def test_saved_assistant_step_with_defaults_stores_none_of_them(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", options={"planner_model": "gpt-5.4-nano"}
    )
    entry.add_to_hass(hass)
    form = await open_page(hass, entry, "assistant")
    # submit the form exactly as shown: every field carries its default
    result = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert result["type"] is FlowResultType.MENU
    # other steps' keys are untouched; "costs" equals what the providers give, so it is not pinned
    assert entry.options == {"planner_model": "gpt-5.4-nano"}


def test_strip_drops_a_value_equal_to_what_home_assistant_gives(hass: HomeAssistant) -> None:
    """Saving a page unchanged must not pin a derived default (costs follows the providers)."""
    with patch.dict(settings.DEFAULTS, {"costs": lambda hass: True}):
        assert settings.strip(hass, {"costs": True}) == {}
        assert settings.strip(hass, {"costs": False}) == {"costs": False}


async def test_main_entry_and_options(hass: HomeAssistant) -> None:
    assert settings.main_entry(hass) is None
    assert settings.main_options(hass) == {}
    MockConfigEntry(domain=DOMAIN, unique_id="device-1", options={"x": 1}).add_to_hass(hass)
    main = MockConfigEntry(domain=DOMAIN, unique_id=ASSISTANT_ID, options={"language": "de"})
    main.add_to_hass(hass)
    assert settings.main_entry(hass) is main
    assert settings.main_options(hass) == {"language": "de"}
