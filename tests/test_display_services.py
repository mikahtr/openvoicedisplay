"""Display services and entities."""

import pytest
from homeassistant.core import Context
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import (
    CONF_BROWSER_ID,
    CONF_SATELLITE,
    CONF_VIEWS,
    DOMAIN,
    SIGNAL_STT_STREAM,
)

VIEWS = [
    {"name": n, "card": {"type": f"custom:{n}"}} for n in ("clock", "weather", "info", "webpage")
]


@pytest.fixture
async def entry(hass, satellite):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1", CONF_VIEWS: VIEWS},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)


async def call(hass, service, **data):
    await hass.services.async_call(DOMAIN, service, data, blocking=True)
    await hass.async_block_till_done()


async def test_show_navigate_mode(hass, satellite, entry) -> None:
    await call(hass, "show", device_id=satellite.device_id, view="info", data={"message": "Hi"})
    assert entry.runtime_data.display.view == "info"
    assert entry.runtime_data.display.data["info"] == {"message": "Hi"}
    await call(hass, "set_mode", device_id=satellite.device_id, mode="hold")
    assert hass.states.get("select.vaca_0a1b2c3d4_display_mode").state == "hold"
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.vaca_0a1b2c3d4_display_mode", "option": "normal"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert entry.runtime_data.display.view == "clock"


async def test_show_url_needs_admin(hass, satellite, hass_admin_user, hass_read_only_user) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1"},  # default views: `webpage` fills an iframe url
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    async def show(view, data, user=None):
        await hass.services.async_call(
            DOMAIN,
            "show",
            {"device_id": satellite.device_id, "view": view, "data": data},
            blocking=True,
            context=Context(user_id=user.id) if user else Context(),
        )

    url = {"url": "https://example.com"}
    with pytest.raises(ServiceValidationError) as err:
        await show("webpage", url, hass_read_only_user)
    assert err.value.translation_key == "url_needs_admin"
    await show("webpage", url, hass_admin_user)
    await show("webpage", {"url": "https://example.org"})  # automation: no user
    await show("webpage", {"url": ""}, hass_read_only_user)  # empty: nothing to fill
    await show("info", {"message": "Hi"}, hass_read_only_user)  # no URL field in this view
    assert entry.runtime_data.display.data["info"] == {"message": "Hi"}
    await hass.config_entries.async_unload(entry.entry_id)


async def test_show_data_size_limit(hass, satellite, entry) -> None:
    with pytest.raises(ServiceValidationError) as err:
        await call(
            hass, "show", device_id=satellite.device_id, view="info", data={"m": "x" * 17000}
        )
    assert err.value.translation_key == "data_too_large"
    await call(hass, "show", device_id=satellite.device_id, view="info", data={"m": "x" * 1000})


async def test_unknown_view_rejected(hass, satellite, entry) -> None:
    with pytest.raises(ServiceValidationError):
        await call(hass, "navigate", device_id=satellite.device_id, view="nope")


async def test_satellite_state_drives_controller(hass, satellite, entry) -> None:
    hass.states.async_set(satellite.satellite, "listening")
    await hass.async_block_till_done()
    assert entry.runtime_data.display.overlay == "listening"


async def test_audio_stream_of_its_satellite_drives_controller(hass, satellite, entry) -> None:
    display = entry.runtime_data.display
    async_dispatcher_send(hass, SIGNAL_STT_STREAM, "other", True)
    await hass.async_block_till_done()
    assert display.overlay == "idle"
    async_dispatcher_send(hass, SIGNAL_STT_STREAM, satellite.device_id, True)
    await hass.async_block_till_done()
    assert display.overlay == "listening"


async def test_night_mode_dims(hass, satellite, entry) -> None:
    calls = []
    hass.services.async_register("number", "set_value", lambda c: calls.append(c.data["value"]))
    await call(hass, "set_mode", device_id=satellite.device_id, mode="night")
    await call(hass, "set_mode", device_id=satellite.device_id, mode="normal")
    assert calls == [3, 40.0]


async def test_device_without_display(hass, satellite) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("select.vaca_0a1b2c3d4_display_mode") is None
    with pytest.raises(ServiceValidationError):
        await call(hass, "show", device_id=satellite.device_id, view="info")


async def test_restored_night_restores_brightness_later(hass, satellite) -> None:
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import mock_restore_cache

    mock_restore_cache(hass, [State("select.vaca_0a1b2c3d4_display_mode", "night")])
    calls = []

    def record(event) -> None:  # real number.set_value is registered by the number platform
        if event.data["domain"] == "number" and event.data["service"] == "set_value":
            calls.append(event.data["service_data"]["value"])

    hass.bus.async_listen("call_service", record)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1", CONF_VIEWS: VIEWS},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.display.mode.value == "night"
    await call(hass, "set_mode", device_id=satellite.device_id, mode="normal")
    assert calls[-1] == 40.0
    await hass.config_entries.async_unload(entry.entry_id)


async def test_controller_starts_with_current_satellite_state(hass, satellite) -> None:
    hass.states.async_set(satellite.satellite, "listening")
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1", CONF_VIEWS: VIEWS},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.display.overlay == "listening"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_show_rejects_a_javascript_url(hass, satellite, entry) -> None:
    with pytest.raises(ServiceValidationError):
        await call(
            hass,
            "show",
            device_id=satellite.device_id,
            view="webpage",
            data={"url": "javascript:alert(1)"},
        )
    assert "webpage" not in entry.runtime_data.display.data
