"""Device feature options (sections stored flat, defaults) and the derived links."""

import datetime as dt

from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.device_links import links_from_entry
from custom_components.openvoicedisplay.features import FeatureOptions


async def test_defaults() -> None:
    o = FeatureOptions.from_entry(MockConfigEntry(domain=DOMAIN, options={}))
    assert o.alarm_view == "alarm" and o.alarm_return_seconds == 10
    assert o.night_start == dt.time(22) and o.night_end == dt.time(6) and o.night_lux == 2.5
    assert o.brightness_factor == 5 and o.brightness_offset == -2 and o.busy_entities == []


async def test_sections_are_stored_flat(hass, satellite) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {
            "night": {
                "night_start": "23:00:00",
                "night_end": "05:30:00",
            },
            "reminders": {
                "presence_entity": "person.alex",
                "busy_entities": [],
            },
        },
    )
    assert result["type"] == "create_entry"
    assert entry.options["presence_entity"] == "person.alex"
    assert "night" not in entry.options
    o = FeatureOptions.from_entry(entry)
    assert o.night_start == dt.time(23) and o.night_end == dt.time(5, 30)


async def test_light_sensor_and_dnd_are_derived(hass, satellite) -> None:
    registry = er.async_get(hass)
    sat = registry.async_get(satellite.satellite)
    for domain, key in (("sensor", "light_level"), ("switch", "do_not_disturb")):
        registry.async_get_or_create(
            domain,
            "vaca",
            f"SAT1-{key}",
            device_id=sat.device_id,
            suggested_object_id=f"vaca_0a1b2c3d4_{key}",
            translation_key=key,
        )
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    links = links_from_entry(hass, entry)
    assert links.light_sensor == "sensor.vaca_0a1b2c3d4_light_level"
    assert links.dnd == "switch.vaca_0a1b2c3d4_do_not_disturb"
