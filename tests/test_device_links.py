"""Link derivation for satellites of VACA, ESPHome Voice PE and linux-voice-assistant."""

from homeassistant.core import HomeAssistant

from custom_components.openvoicedisplay.device_links import derive_links
from tests.device_fixtures import (
    add_device,
    linux_voice_assistant_entities,
    vaca_live,
    voice_pe_entities,
)


async def test_live_vaca_links_resolve_as_before(hass: HomeAssistant) -> None:
    _, ids = vaca_live(hass)
    links = derive_links(hass, ids["assist_satellite.vaca_a1b2c3d4e"])
    assert links.alarm == "switch.vaca_a1b2c3d4e_alarm"
    assert links.media_player == "media_player.vaca_a1b2c3d4e_media_player"
    assert links.music_player == links.media_player
    assert links.wake_threshold == "number.vaca_a1b2c3d4e_wake_word_threshold"
    assert links.brightness == "number.vaca_a1b2c3d4e_screen_brightness"
    assert links.mute == "switch.vaca_a1b2c3d4e_mute"
    assert links.refresh == "button.vaca_a1b2c3d4e_refresh"
    assert links.stt == "sensor.vaca_a1b2c3d4e_stt"
    assert links.light_sensor == "sensor.vaca_a1b2c3d4e_light_level"
    assert links.dnd == "switch.vaca_a1b2c3d4e_do_not_disturb"
    assert links.auto_brightness == "switch.vaca_a1b2c3d4e_auto_brightness"


async def test_live_vaca_new_links(hass: HomeAssistant) -> None:
    _, ids = vaca_live(hass)
    links = derive_links(hass, ids["assist_satellite.vaca_a1b2c3d4e"])
    assert links.wake_word == "select.vaca_a1b2c3d4e_wake_word"
    assert links.wake_sound == "select.vaca_a1b2c3d4e_wake_word_sound"
    assert links.screen == "switch.vaca_a1b2c3d4e_screen"
    assert links.alarm_sound == "select.bedroom_vaca_a1b2c3d4e_alarm_sound"


async def test_voice_pe_links(hass: HomeAssistant) -> None:
    add_device(hass, "esphome", "Voice PE", voice_pe_entities())
    links = derive_links(hass, "assist_satellite.home_assistant_voice_0a1b2c_assistant")
    assert links.media_player == "media_player.home_assistant_voice_0a1b2c_media_player"
    assert links.mute == "switch.home_assistant_voice_0a1b2c_mute"
    assert links.wake_word == "select.home_assistant_voice_0a1b2c_wake_word"
    assert links.wake_sound == "switch.home_assistant_voice_0a1b2c_wake_sound"
    for missing in (
        links.alarm,
        links.brightness,
        links.light_sensor,
        links.screen,
        links.dnd,
        links.refresh,
        links.wake_threshold,
    ):
        assert missing is None


async def test_linux_voice_assistant_links(hass: HomeAssistant) -> None:
    add_device(hass, "esphome", "LVA", linux_voice_assistant_entities())
    links = derive_links(hass, "assist_satellite.lva_desk_assistant")
    assert links.media_player == "media_player.lva_desk_media_player"
    assert links.mute == "switch.lva_desk_mute"
    assert links.wake_word == "select.lva_desk_wake_word_1"
    assert links.wake_sound is None  # "Thinking Sound" is not a wake sound
    assert links.brightness is None and links.wake_threshold is None


async def test_media_player_prefers_named_one(hass: HomeAssistant) -> None:
    entities = list(reversed(voice_pe_entities()))
    add_device(hass, "esphome", "Voice PE", entities)
    links = derive_links(hass, "assist_satellite.home_assistant_voice_0a1b2c_assistant")
    assert links.media_player.endswith("_media_player")


async def test_generic_device_class_and_names(hass: HomeAssistant) -> None:
    from tests.device_fixtures import entity

    add_device(
        hass,
        "other",
        "Tablet",
        [
            entity("assist_satellite.tab_assistant", None),
            entity("sensor.tab_lux", "Ambient light", original_device_class="illuminance"),
            entity("switch.tab_dnd", "Do Not Disturb"),
            entity("switch.tab_display", "Screen"),
            entity("number.tab_brightness", "Screen brightness"),
        ],
    )
    links = derive_links(hass, "assist_satellite.tab_assistant")
    assert links.light_sensor == "sensor.tab_lux"
    assert links.dnd == "switch.tab_dnd"
    assert links.screen == "switch.tab_display"
    assert links.brightness == "number.tab_brightness"
