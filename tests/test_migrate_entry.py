"""async_migrate_entry: entries of the first release and later migrate step by step."""

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay import async_migrate_entry
from custom_components.openvoicedisplay.config_flow import OpenVoiceDisplayConfigFlow
from custom_components.openvoicedisplay.const import ASSISTANT_ID, DOMAIN
from custom_components.openvoicedisplay.migration import FIRST_MINOR, STEPS

CURRENT = OpenVoiceDisplayConfigFlow.MINOR_VERSION


def test_every_minor_version_has_a_step() -> None:
    assert FIRST_MINOR + len(STEPS) == CURRENT


@pytest.mark.parametrize(
    ("version", "minor", "ok"),
    [
        (OpenVoiceDisplayConfigFlow.VERSION, CURRENT, True),
        (OpenVoiceDisplayConfigFlow.VERSION, FIRST_MINOR, True),
        (1, 3, False),
        (2, FIRST_MINOR - 1, False),
        (2, CURRENT + 1, False),
        (3, 1, False),
    ],
)
async def test_only_known_versions_load(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture, version: int, minor: int, ok: bool
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, version=version, minor_version=minor)
    entry.add_to_hass(hass)
    assert await async_migrate_entry(hass, entry) is ok
    assert ("Cannot migrate" in caplog.text) is (not ok)


async def test_options_of_a_current_entry_stay_as_they_are(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=ASSISTANT_ID,
        version=OpenVoiceDisplayConfigFlow.VERSION,
        minor_version=CURRENT,
        options={"lead_online": 30},
    )
    entry.add_to_hass(hass)
    assert await async_migrate_entry(hass, entry)
    assert (entry.minor_version, dict(entry.options)) == (CURRENT, {"lead_online": 30})
