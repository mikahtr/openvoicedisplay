"""Discovery: every assist_satellite without an OpenVoiceDisplay device is offered once."""

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import CONF_APPLY_DEFAULTS, CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.discovery import async_discover
from tests.device_fixtures import add_device, voice_pe_entities

PE = "home_assistant_voice_0a1b2c"
PE_SATELLITE = f"assist_satellite.{PE}_assistant"


async def load_main(hass: HomeAssistant) -> MockConfigEntry:
    """The main entry, set up after the devices were arranged (setup starts discovery)."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def offered(hass: HomeAssistant) -> list[dict]:
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    return [
        f for f in flows if f["context"]["source"] == config_entries.SOURCE_INTEGRATION_DISCOVERY
    ]


async def test_startup_offers_a_satellite_without_a_device_once(
    hass: HomeAssistant, satellite, main_entry
) -> None:
    async_discover(hass)
    async_discover(hass)
    await hass.async_block_till_done()
    flows = offered(hass)
    assert len(flows) == 1
    assert flows[0]["context"]["title_placeholders"]["name"] == "VACA 0a1b2c3d4"


async def test_nothing_offered_without_main_entry(hass: HomeAssistant, satellite) -> None:
    async_discover(hass)
    await hass.async_block_till_done()
    assert offered(hass) == []


async def test_existing_device_is_not_offered(hass: HomeAssistant, satellite) -> None:
    MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    ).add_to_hass(hass)
    await load_main(hass)
    assert offered(hass) == []


async def test_confirm_creates_the_device_with_defaults_marker(
    hass: HomeAssistant, satellite
) -> None:
    area = ar.async_get(hass).async_create("Kitchen")
    dr.async_get(hass).async_update_device(satellite.device_id, area_id=area.id)
    await load_main(hass)
    flow = offered(hass)[0]
    form = await hass.config_entries.flow.async_configure(flow["flow_id"])
    assert form["type"] is FlowResultType.FORM and form["step_id"] == "confirm"
    assert form["description_placeholders"]["area"] == "Kitchen"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "VACA 0a1b2c3d4"
    assert result["data"] == {CONF_SATELLITE: satellite.satellite, CONF_APPLY_DEFAULTS: True}
    assert result["result"].unique_id == satellite.device_id


async def test_add_device_by_hand_works_while_the_satellite_is_offered(
    hass: HomeAssistant, satellite
) -> None:
    await load_main(hass)
    assert len(offered(hass)) == 1
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {CONF_SATELLITE: satellite.satellite}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == satellite.device_id
    assert offered(hass) == []


async def test_confirm_without_an_area_does_not_print_one(hass: HomeAssistant, satellite) -> None:
    await load_main(hass)
    flow = offered(hass)[0]
    form = await hass.config_entries.flow.async_configure(flow["flow_id"])
    assert form["step_id"] == "confirm_no_area"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_ignore_is_remembered(hass: HomeAssistant, satellite, main_entry) -> None:
    async_discover(hass)
    await hass.async_block_till_done()
    flow = offered(hass)[0]
    await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_IGNORE},
        data={"unique_id": flow["context"]["unique_id"], "title": "x"},
    )
    await hass.async_block_till_done()
    assert offered(hass) == []
    async_discover(hass)
    await hass.async_block_till_done()
    assert offered(hass) == []


async def test_new_satellite_entity_is_offered(hass: HomeAssistant, main_entry) -> None:
    from custom_components.openvoicedisplay.discovery import async_watch_satellites

    main_entry.async_on_unload(async_watch_satellites(hass))
    add_device(hass, "esphome", "Voice PE", voice_pe_entities(PE))
    await hass.async_block_till_done()
    flows = offered(hass)
    assert len(flows) == 1 and flows[0]["context"]["unique_id"]


async def test_disabled_satellite_is_not_offered(hass: HomeAssistant) -> None:
    _, ids = add_device(hass, "esphome", "Voice PE", voice_pe_entities(PE))
    er.async_get(hass).async_update_entity(
        ids[PE_SATELLITE], disabled_by=er.RegistryEntryDisabler.USER
    )
    await load_main(hass)
    assert offered(hass) == []
