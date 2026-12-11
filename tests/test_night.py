"""Night brightness store/restore."""

from homeassistant.core import callback
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.openvoicedisplay.data import DeviceSettings
from custom_components.openvoicedisplay.device_links import DeviceLinks
from custom_components.openvoicedisplay.display.night import NightBrightness


def links(satellite) -> DeviceLinks:
    return DeviceLinks(satellite.satellite, None, None, None, brightness=satellite.brightness)


def mirror(hass, satellite):
    calls = async_mock_service(hass, "number", "set_value")

    @callback  # a plain function would run in the executor, where two calls race for last write
    def on_call(event):
        if event.data["domain"] == "number":
            value = event.data["service_data"]["value"]
            hass.states.async_set(satellite.brightness, str(value))

    hass.bus.async_listen("call_service", on_call)
    return calls


async def test_enter_and_leave(hass, satellite) -> None:
    mirror(hass, satellite)
    night = NightBrightness(hass, "e1", links(satellite), DeviceSettings())
    await night.async_load()
    await night.entered()
    await hass.async_block_till_done()
    assert hass.states.get(satellite.brightness).state == "3"
    await night.left()
    await hass.async_block_till_done()
    assert hass.states.get(satellite.brightness).state == "40.0"


async def test_night_brightness_survives_restart(hass, satellite) -> None:
    mirror(hass, satellite)
    first = NightBrightness(hass, "e1", links(satellite), DeviceSettings())
    await first.async_load()
    await first.entered()
    await hass.async_block_till_done()
    second = NightBrightness(hass, "e1", links(satellite), DeviceSettings())
    await second.async_load()
    await second.entered()  # restart in night: must not overwrite stored 40 with 3
    await second.left()
    await hass.async_block_till_done()
    assert hass.states.get(satellite.brightness).state == "40.0"


async def test_without_brightness_entity(hass, satellite) -> None:
    calls = mirror(hass, satellite)
    night = NightBrightness(
        hass, "e1", DeviceLinks(satellite.satellite, None, None, None), DeviceSettings()
    )
    await night.async_load()
    await night.entered()
    await night.left()
    assert calls == []


async def test_brightness_that_is_no_number_is_left_alone(hass, satellite) -> None:
    calls = mirror(hass, satellite)
    hass.states.async_set(satellite.brightness, "n/a")
    night = NightBrightness(hass, "e1", links(satellite), DeviceSettings())
    await night.async_load()
    await night.entered()
    await night.left()
    assert calls == []


async def test_a_failing_brightness_service_is_logged_and_not_raised(
    hass, satellite, caplog
) -> None:
    from homeassistant.exceptions import HomeAssistantError

    async def failing(call):
        raise HomeAssistantError("device offline")

    hass.services.async_register("number", "set_value", failing)
    night = NightBrightness(hass, "e1", links(satellite), DeviceSettings())
    await night.async_load()
    await night.entered()  # must not raise
    assert "device offline" in caplog.text
