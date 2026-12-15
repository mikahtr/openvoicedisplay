"""timer_* services."""

from datetime import UTC, datetime

import probatio as vol
import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import CONF_SATELLITE, DOMAIN

T0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)


@pytest.fixture
async def entry(hass: HomeAssistant, satellite) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=satellite.device_id, data={CONF_SATELLITE: satellite.satellite}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def call(hass: HomeAssistant, service: str, **data):
    return await hass.services.async_call(
        DOMAIN, service, data, blocking=True, return_response=True
    )


async def test_start_list_cancel(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, satellite, entry
) -> None:
    freezer.move_to(T0)
    started = await call(hass, "timer_start", device_id=satellite.device_id, seconds=90, name="Tee")
    assert started["remaining"] == 90
    listed = await call(hass, "timer_list", device_id=satellite.device_id)
    assert [(t["id"], t["name"], t["kind"], t["status"]) for t in listed["timers"]] == [
        (started["id"], "Tee", "timer", "running")
    ]
    assert await call(hass, "timer_cancel", timer_id=[started["id"], "unknown"]) == {"cancelled": 1}
    assert (await call(hass, "timer_list"))["timers"] == []


@pytest.mark.parametrize("extra", [{"name": "x" * 101}, {"seconds": 367 * 86400}])
async def test_start_schema_limits(hass: HomeAssistant, satellite, entry, extra) -> None:
    data = {"device_id": satellite.device_id, "seconds": 60, **extra}
    with pytest.raises(vol.Invalid):
        await call(hass, "timer_start", **data)


async def test_alarm_at(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, satellite, entry
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(T0)  # 07:00 Berlin
    started = await call(
        hass, "timer_start", device_id=satellite.device_id, kind="alarm", at="06:45"
    )
    assert started["expires"] == "2026-10-16T04:45:00+00:00"
    await call(hass, "timer_cancel", timer_id=started["id"])


async def test_unknown_device_is_rejected(hass: HomeAssistant, entry) -> None:
    with pytest.raises(ServiceValidationError):
        await call(hass, "timer_start", device_id="nope", seconds=5)


async def test_the_openvoicedisplay_device_means_its_satellite(
    hass: HomeAssistant, satellite, entry
) -> None:
    """Both devices have the same name in a device picker."""
    own = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, satellite.device_id), entry.entry_id
    )
    assert own is not None and own.id != satellite.device_id
    started = await call(hass, "timer_start", device_id=own.id, seconds=90)
    listed = await call(hass, "timer_list", device_id=own.id)
    assert [t["id"] for t in listed["timers"]] == [started["id"]]
    assert listed["timers"][0]["device_id"] == satellite.device_id


async def test_invalid_time_is_rejected(hass: HomeAssistant, satellite, entry) -> None:
    with pytest.raises(ServiceValidationError):
        await call(hass, "timer_start", device_id=satellite.device_id, kind="alarm", at="tomorrow")


async def test_unload_keeps_services_for_other_entries(
    hass: HomeAssistant, satellite, entry
) -> None:
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass.services.has_service(DOMAIN, "timer_list")


async def test_removing_device_removes_its_timers(hass: HomeAssistant, satellite, entry) -> None:
    await call(hass, "timer_start", device_id=satellite.device_id, seconds=600)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    from custom_components.openvoicedisplay.timers.engine import ENGINE

    assert hass.data[ENGINE].list(satellite.device_id) == []
