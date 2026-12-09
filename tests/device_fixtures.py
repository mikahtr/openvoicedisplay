"""Fake satellite devices of other apps, built like their integrations register entities."""

import json
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

VACA_REGISTRY = Path(__file__).parent / "fixtures" / "vaca_registry.json"


def add_device(
    hass: HomeAssistant, platform: str, name: str, entities: list[dict[str, Any]]
) -> tuple[str, dict[str, str]]:
    """Register a device with entities (dicts with entity_id, translation_key, original_name,
    original_device_class). Returns the device id and the entity ids by the fixture's entity id."""
    source = MockConfigEntry(domain=platform)
    source.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=source.entry_id, identifiers={(platform, name)}, name=name
    )
    registry = er.async_get(hass)
    ids: dict[str, str] = {}
    for spec in entities:
        domain, object_id = spec["entity_id"].split(".", 1)
        entry = registry.async_get_or_create(
            domain,
            platform,
            spec["unique_id"] if "unique_id" in spec else spec["entity_id"],
            config_entry=source,
            device_id=device.id,
            suggested_object_id=object_id,
            translation_key=spec.get("translation_key"),
            original_name=spec.get("original_name"),
            original_device_class=spec.get("original_device_class"),
        )
        ids[spec["entity_id"]] = entry.entity_id
    return device.id, ids


def vaca_live(hass: HomeAssistant) -> tuple[str, dict[str, str]]:
    """The entities of a real VACA device (copied from the entity registry)."""
    return add_device(hass, "vaca", "VACA a1b2c3d4e", json.loads(VACA_REGISTRY.read_text()))


def entity(entity_id: str, name: str | None, key: str | None = None, **extra: Any) -> dict:
    return {"entity_id": entity_id, "original_name": name, "translation_key": key, **extra}


def voice_pe_entities(device: str = "home_assistant_voice_0a1b2c") -> list[dict[str, Any]]:
    """Home Assistant Voice PE: home-assistant-voice.yaml names plus the esphome integration's own
    assist entities (wake word select with translation key `wake_word`)."""
    d = device
    return [
        entity(f"assist_satellite.{d}_assistant", None, "assist_satellite"),
        entity(f"select.{d}_wake_word", "Wake word", "wake_word"),
        entity(f"select.{d}_wake_word_sensitivity", "Wake word sensitivity"),
        entity(f"select.{d}_assistant", "Assistant", "pipeline"),
        entity(f"switch.{d}_mute", "Mute"),
        entity(f"switch.{d}_wake_sound", "Wake sound"),
        entity(f"switch.{d}_disable_physical_controls", "Disable physical controls"),
        entity(f"light.{d}_led_ring", "LED Ring"),
        entity(f"button.{d}_restart", "Restart"),
        entity(f"event.{d}_button_press", "Button press", original_device_class="button"),
        entity(f"media_player.{d}_media_player", "Media Player"),
        entity(f"media_player.{d}_sendspin", None),
        entity(f"sensor.{d}_dial", None),
    ]


def linux_voice_assistant_entities(device: str = "lva_desk") -> list[dict[str, Any]]:
    """linux-voice-assistant (docs/configuration.md): ESPHome entities named by the app."""
    d = device
    return [
        entity(f"assist_satellite.{d}_assistant", None, "assist_satellite"),
        entity(f"select.{d}_wake_word_1", "Wake Word 1"),
        entity(f"number.{d}_wake_word_1_sensitivity", "Wake Word 1 Sensitivity"),
        entity(f"switch.{d}_mute", "Mute"),
        entity(f"switch.{d}_thinking_sound", "Thinking Sound"),
        entity(f"media_player.{d}_media_player", "Media Player"),
        entity(f"number.{d}_mic_volume", "Volume"),
    ]
