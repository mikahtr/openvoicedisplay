"""Household device defaults: the page "Devices" and their application to linked satellites."""

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.openvoicedisplay.const import CONF_APPLY_DEFAULTS, CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.household_defaults import async_apply_defaults
from tests.device_fixtures import add_device, voice_pe_entities
from tests.settings_nav import open_page

PE = "home_assistant_voice_0a1b2c"
PE_SATELLITE = f"assist_satellite.{PE}_assistant"
PE_WORDS = ["No wake word", "okay_nabu", "hey_jarvis", "hey_mycroft"]


async def add_voice_pe(hass: HomeAssistant, **data) -> MockConfigEntry:
    """A Voice PE with an OpenVoiceDisplay device entry (not yet set up)."""
    device_id, _ = add_device(hass, "esphome", "Voice PE", voice_pe_entities(PE))
    hass.states.async_set(f"select.{PE}_wake_word", "okay_nabu", {"options": PE_WORDS})
    hass.states.async_set(f"switch.{PE}_wake_sound", "on")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=device_id, data={CONF_SATELLITE: PE_SATELLITE, **data}
    )
    entry.add_to_hass(hass)
    return entry


async def load(hass: HomeAssistant, *entries: MockConfigEntry) -> None:
    for entry in entries:
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def setup_household(hass, satellite, main_entry, **options):
    """VACA fixture and Voice PE loaded; the main entry carries the household options."""
    vaca = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    vaca.add_to_hass(hass)
    pe = await add_voice_pe(hass)
    await load(hass, vaca, pe)
    hass.config_entries.async_update_entry(main_entry, options=options)
    await hass.async_block_till_done()
    return vaca, pe


async def save(hass, main_entry, data):
    form = await open_page(hass, main_entry, "devices")
    return await hass.config_entries.options.async_configure(form["flow_id"], data)


async def test_page_offers_the_union_of_wake_words_and_marks_partial_ones(
    hass: HomeAssistant, satellite, main_entry
) -> None:
    await setup_household(hass, satellite, main_entry)
    form = await open_page(hass, main_entry, "devices")
    select = form["data_schema"].schema["household_wake_word"]
    assert set(select.config["options"]) == {"Alexa", "Hey Jarvis", "Okay Nabu", "hey_mycroft"}
    # the words that not every device offers are named by the description (codes and values only)
    assert set(form["description_placeholders"]["partial"].split(", ")) == {"Alexa", "hey_mycroft"}
    sound = form["data_schema"].schema["household_wake_sound"]
    assert set(sound.config["options"]) == {"off", "on", "Ding", "Bubble"}
    assert sound.config["translation_key"] == "wake_sound"


async def test_saving_sets_the_wake_word_on_devices_that_offer_it(
    hass: HomeAssistant, satellite, main_entry
) -> None:
    await setup_household(hass, satellite, main_entry)
    calls = async_mock_service(hass, "select", "select_option")
    await save(hass, main_entry, {"household_wake_word": "Okay Nabu"})
    chosen = {c.data["entity_id"]: c.data["option"] for c in calls}
    assert chosen == {satellite.wake_word: "Okay Nabu"}  # Voice PE already has okay_nabu
    assert main_entry.options["household_wake_word"] == "Okay Nabu"


async def test_wake_word_match_ignores_case_spaces_and_underscores(
    hass: HomeAssistant, satellite, main_entry
) -> None:
    await setup_household(hass, satellite, main_entry)
    calls = async_mock_service(hass, "select", "select_option")
    await save(hass, main_entry, {"household_wake_word": "Hey Jarvis"})
    chosen = {c.data["entity_id"]: c.data["option"] for c in calls}
    assert chosen == {satellite.wake_word: "Hey Jarvis", f"select.{PE}_wake_word": "hey_jarvis"}


async def test_a_word_a_device_lacks_leaves_that_device_alone(
    hass: HomeAssistant, satellite, main_entry
) -> None:
    await setup_household(hass, satellite, main_entry)
    calls = async_mock_service(hass, "select", "select_option")
    await save(hass, main_entry, {"household_wake_word": "hey_mycroft"})
    assert [c.data["entity_id"] for c in calls] == [f"select.{PE}_wake_word"]


async def test_empty_defaults_touch_nothing(hass: HomeAssistant, satellite, main_entry) -> None:
    await setup_household(hass, satellite, main_entry)
    selects = async_mock_service(hass, "select", "select_option")
    switches = async_mock_service(hass, "switch", "turn_off")
    await save(hass, main_entry, {})
    assert not selects and not switches
    assert "household_wake_word" not in main_entry.options


async def test_wake_sound_is_a_switch_or_a_select_depending_on_the_device(
    hass: HomeAssistant, satellite, main_entry
) -> None:
    await setup_household(hass, satellite, main_entry)
    selects = async_mock_service(hass, "select", "select_option")
    switches = async_mock_service(hass, "switch", "turn_off")
    await save(hass, main_entry, {"household_wake_sound": "off"})
    assert [(c.data["entity_id"], c.data["option"]) for c in selects] == [
        (satellite.wake_sound, "None")
    ]
    assert [c.data["entity_id"] for c in switches] == [f"switch.{PE}_wake_sound"]


async def test_a_named_sound_sets_selects_and_switches_the_switch_on(
    hass: HomeAssistant, satellite, main_entry
) -> None:
    await setup_household(hass, satellite, main_entry)
    hass.states.async_set(f"switch.{PE}_wake_sound", "off")
    selects = async_mock_service(hass, "select", "select_option")
    switches = async_mock_service(hass, "switch", "turn_on")
    await save(hass, main_entry, {"household_wake_sound": "Bubble"})
    assert [(c.data["entity_id"], c.data["option"]) for c in selects] == [
        (satellite.wake_sound, "Bubble")
    ]
    assert [c.data["entity_id"] for c in switches] == [f"switch.{PE}_wake_sound"]


async def test_a_new_device_gets_the_household_defaults_once(
    hass: HomeAssistant, satellite, main_entry
) -> None:
    hass.config_entries.async_update_entry(
        main_entry, options={"household_wake_word": "Hey Mycroft", "household_wake_sound": "off"}
    )
    await async_setup_component(hass, "select", {})  # the real services would replace the mocks
    await async_setup_component(hass, "switch", {})
    selects = async_mock_service(hass, "select", "select_option")
    switches = async_mock_service(hass, "switch", "turn_off")
    new = await add_voice_pe(hass, **{CONF_APPLY_DEFAULTS: True})
    await load(hass, new)
    assert [c.data["entity_id"] for c in selects] == [f"select.{PE}_wake_word"]
    assert [c.data["entity_id"] for c in switches] == [f"switch.{PE}_wake_sound"]
    assert CONF_APPLY_DEFAULTS not in new.data
    await hass.config_entries.async_reload(new.entry_id)
    await hass.async_block_till_done()
    assert len(selects) == 1 and len(switches) == 1  # a reload does not apply them again


async def test_a_new_device_starts_in_the_area_of_its_satellite(
    hass: HomeAssistant, main_entry
) -> None:
    """The blueprints act on the area of the device's event entity."""
    kitchen, hall = (ar.async_get(hass).async_create(name) for name in ("Kitchen", "Hall"))
    new = await add_voice_pe(hass, **{CONF_APPLY_DEFAULTS: True})
    registry = dr.async_get(hass)
    registry.async_update_device(new.unique_id, area_id=kitchen.id)
    await load(hass, new)
    own = registry.async_get_device_by_identifier((DOMAIN, new.unique_id), new.entry_id)
    assert own.area_id == kitchen.id
    registry.async_update_device(own.id, area_id=hall.id)  # the user's choice stays
    await hass.config_entries.async_reload(new.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(own.id).area_id == hall.id


async def test_a_device_without_its_wake_sound_entity_is_skipped(
    hass: HomeAssistant, satellite, main_entry
) -> None:
    await setup_household(hass, satellite, main_entry)
    hass.states.async_remove(f"switch.{PE}_wake_sound")
    selects = async_mock_service(hass, "select", "select_option")
    switches = async_mock_service(hass, "switch", "turn_off")
    await save(hass, main_entry, {"household_wake_sound": "off"})
    assert [c.data["entity_id"] for c in selects] == [satellite.wake_sound]
    assert not switches


async def test_defaults_without_a_main_entry_change_nothing(hass: HomeAssistant) -> None:
    selects = async_mock_service(hass, "select", "select_option")
    await async_apply_defaults(hass)
    assert not selects


async def test_a_failing_device_does_not_stop_the_others(
    hass: HomeAssistant, satellite, main_entry, caplog
) -> None:
    await setup_household(hass, satellite, main_entry)
    seen = []

    async def fail_on_vaca(call: ServiceCall) -> None:
        seen.append(call.data["entity_id"])
        if call.data["entity_id"] == satellite.wake_word:
            raise HomeAssistantError("device offline")

    hass.services.async_register("select", "select_option", fail_on_vaca)
    await save(hass, main_entry, {"household_wake_word": "Hey Jarvis"})
    assert seen == [satellite.wake_word, f"select.{PE}_wake_word"]  # the second one still ran
    assert "Household default for" in caplog.text
