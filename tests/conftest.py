"""Shared fixtures: a fake VACA-like satellite device."""

from types import SimpleNamespace

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.config_flow import OpenVoiceDisplayConfigFlow


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Allow loading custom_components/openvoicedisplay in every test."""
    return


@pytest.fixture(autouse=True)
def current_entry_version(monkeypatch: pytest.MonkeyPatch) -> None:
    """openvoicedisplay entries default to the current config entry version (there is no
    migration)."""
    init = MockConfigEntry.__init__

    def patched(self, *args, **kwargs):
        if kwargs.get("domain") == "openvoicedisplay":
            kwargs.setdefault("version", OpenVoiceDisplayConfigFlow.VERSION)
            kwargs.setdefault("minor_version", OpenVoiceDisplayConfigFlow.MINOR_VERSION)
        init(self, *args, **kwargs)

    monkeypatch.setattr(MockConfigEntry, "__init__", patched)


@pytest.fixture(autouse=True)
async def settle_tasks(request):
    """Let the work an options update or entry setup started (a reload) finish before `hass` is
    stopped; a reload cut off midway leaves a polling timer behind ("Lingering timer")."""
    hass = request.getfixturevalue("hass") if "hass" in request.fixturenames else None
    yield
    if hass is not None:
        await hass.async_block_till_done()


@pytest.fixture
def satellite(hass: HomeAssistant) -> SimpleNamespace:
    """A satellite device with alarm switch, media player and wake-word threshold."""
    source = MockConfigEntry(domain="vaca")
    source.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=source.entry_id,
        identifiers={("vaca", "SAT1")},
        name="VACA 0a1b2c3d4",
    )
    registry = er.async_get(hass)

    def add(domain: str, key: str, state: str, attributes: dict | None = None) -> str:
        entry = registry.async_get_or_create(
            domain,
            "vaca",
            f"SAT1-{key}",
            config_entry=source,
            device_id=device.id,
            suggested_object_id=f"vaca_0a1b2c3d4_{key}",
            translation_key=key,
        )
        hass.states.async_set(entry.entity_id, state, attributes)
        return entry.entity_id

    return SimpleNamespace(
        device_id=device.id,
        satellite=add("assist_satellite", "assist_satellite", "idle"),
        alarm=add("switch", "alarm", "off"),
        media=add("media_player", "media_player", "idle"),
        threshold=add("number", "wake_word_threshold", "8.0"),
        brightness=add("number", "screen_brightness", "40"),
        mute=add("switch", "mute", "off"),
        refresh=add("button", "refresh", "unknown"),
        stt=add("sensor", "stt", ""),
        wake_word=add(
            "select",
            "wake_word",
            "Alexa",
            {"options": ["None", "Alexa", "Hey Jarvis", "Okay Nabu"]},
        ),
        wake_sound=add(
            "select", "wake_word_sound", "Ding", {"options": ["None", "Ding", "Bubble"]}
        ),
    )


@pytest.fixture
async def main_entry(hass: HomeAssistant) -> MockConfigEntry:
    """The loaded main entry: the household numbers live on its device."""
    entry = MockConfigEntry(domain="openvoicedisplay", unique_id="assistant")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
async def paired_display(hass: HomeAssistant, satellite: SimpleNamespace) -> MockConfigEntry:
    """A loaded device entry whose display is paired with the browser "dev-1"."""
    entry = MockConfigEntry(
        domain="openvoicedisplay",
        unique_id=satellite.device_id,
        data={"satellite": satellite.satellite},
        options={"browser_id": "dev-1"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
