"""Links are derived from the satellite's HA device."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import (
    CONF_ALARM,
    CONF_MUSIC_PLAYER,
    CONF_SATELLITE,
    DOMAIN,
)
from custom_components.openvoicedisplay.device_links import (
    DeviceLinks,
    derive_links,
    links_from_entry,
    satellite_device_id,
)


async def test_derive_links_from_device(hass: HomeAssistant, satellite) -> None:
    assert satellite_device_id(hass, satellite.satellite) == satellite.device_id
    assert derive_links(hass, satellite.satellite) == DeviceLinks(
        satellite=satellite.satellite,
        alarm=satellite.alarm,
        media_player=satellite.media,
        wake_threshold=satellite.threshold,
        brightness=satellite.brightness,
        mute=satellite.mute,
        music_player=satellite.media,
        refresh=satellite.refresh,
        stt=satellite.stt,
        wake_word=satellite.wake_word,
        wake_sound=satellite.wake_sound,
    )


async def test_derive_links_without_optional_entities(hass: HomeAssistant, satellite) -> None:
    registry = er.async_get(hass)
    for entity_id in (
        satellite.alarm,
        satellite.media,
        satellite.threshold,
        satellite.brightness,
        satellite.mute,
        satellite.refresh,
        satellite.stt,
        satellite.wake_word,
        satellite.wake_sound,
    ):
        registry.async_remove(entity_id)
    links = derive_links(hass, satellite.satellite)
    assert links == DeviceLinks(satellite.satellite, None, None, None)


async def test_options_override_derived_links(hass: HomeAssistant, satellite) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_ALARM: "switch.other_alarm"},
    )
    links = links_from_entry(hass, entry)
    assert links.alarm == "switch.other_alarm"
    assert links.media_player == satellite.media


async def test_music_player_option_overrides(hass: HomeAssistant, satellite) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_MUSIC_PLAYER: "media_player.ma_echo"},
    )
    assert links_from_entry(hass, entry).music_player == "media_player.ma_echo"
