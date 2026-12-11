"""Hardening round: failure isolation (a broken module or feature, a corrupt timer) and
admin-only services."""

import logging

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.assistant.calendar.setup import CalendarModule
from custom_components.openvoicedisplay.assistant.display_agent.setup import DisplayAgent
from custom_components.openvoicedisplay.assistant.memory.setup import MemoryModule
from custom_components.openvoicedisplay.assistant.modules import running
from custom_components.openvoicedisplay.assistant.music.setup import MusicModule
from custom_components.openvoicedisplay.assistant.web_search.setup import WebSearch
from custom_components.openvoicedisplay.const import CONF_BROWSER_ID, CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.display.alarm import ALARMS
from custom_components.openvoicedisplay.timers.engine import ENGINE

ALL_MODULES = {
    "debug": True,
    "memory": True,
    "music": True,
    "web_search": True,
    "calendar": True,
    "display_agent": True,
}
# module → (its class, a service it registers)
MODULES = {
    "memory": (MemoryModule, "memory_consolidate"),
    "music": (MusicModule, None),
    "web_search": (WebSearch, None),
    "display_agent": (DisplayAgent, "display_eval"),
    "calendar": (CalendarModule, "calendar"),
}
# needs the failed one, so it is skipped too
DEPENDENT: dict[str, set[str]] = {}


async def _assistant(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options=ALL_MODULES)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.mark.parametrize("name", list(MODULES))
async def test_failing_module_does_not_take_down_the_assistant(
    hass: HomeAssistant, monkeypatch, caplog, name
) -> None:
    cls, _ = MODULES[name]

    async def boom(self) -> None:
        raise RuntimeError("broken")

    def boom_init(self, *args) -> None:
        raise RuntimeError("broken")

    if hasattr(cls, "async_setup"):
        monkeypatch.setattr(cls, "async_setup", boom)
    else:
        monkeypatch.setattr(cls, "__init__", boom_init)
    entry = await _assistant(hass)
    assert entry.state is ConfigEntryState.LOADED
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"module_failed_{name}")
    assert issue is not None and issue.translation_key == "module_failed"
    assert issue.translation_placeholders == {"module": name}
    assert f"module {name}" in caplog.text and "broken" in caplog.text
    assert running(hass, name) is None
    skipped = {name} | DEPENDENT.get(name, set())
    for other in MODULES:
        assert (running(hass, other) is None) is (other in skipped), other
    if service := MODULES[name][1]:  # it stays registered and says why it does nothing
        response = hass.services.supports_response(DOMAIN, service).value != "none"
        with pytest.raises(ServiceValidationError) as err:
            await hass.services.async_call(
                DOMAIN,
                service,
                {"catalog": "x.json"} if service == "display_eval" else {},
                blocking=True,
                return_response=response,
            )
        assert err.value.translation_key == "module_not_running"
        assert err.value.translation_placeholders == {"module": name}
    # fixed and reloaded: the repair issue goes away
    monkeypatch.undo()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"module_failed_{name}") is None


async def test_failing_memory_offers_no_tool_and_no_sensor(
    hass: HomeAssistant, monkeypatch
) -> None:
    async def boom(self) -> None:
        raise RuntimeError("broken")

    monkeypatch.setattr(MemoryModule, "async_setup", boom)
    await _assistant(hass)
    assert running(hass, "memory") is None
    assert hass.states.get("sensor.openvoicedisplay_memory") is None


async def test_issue_of_a_switched_off_module_goes_away(hass: HomeAssistant, monkeypatch) -> None:
    async def boom(self) -> None:
        raise RuntimeError("broken")

    monkeypatch.setattr(MusicModule, "async_setup", boom)
    entry = await _assistant(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "module_failed_music") is not None
    hass.config_entries.async_update_entry(entry, options={**ALL_MODULES, "music": False})
    await hass.async_block_till_done()  # the update listener reloads
    assert ir.async_get(hass).async_get_issue(DOMAIN, "module_failed_music") is None


async def test_failing_device_feature_does_not_take_down_the_device(
    hass: HomeAssistant, satellite, monkeypatch, caplog
) -> None:
    from custom_components.openvoicedisplay.display import brightness

    async def boom(hass, entry):
        raise RuntimeError("broken")

    monkeypatch.setattr(brightness, "async_setup", boom)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1"},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    issue_id = f"feature_failed_brightness_{entry.entry_id}"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert issue is not None and issue.translation_key == "feature_failed"
    assert issue.translation_placeholders == {"feature": "brightness", "device": "VACA 0a1b2c3d4"}
    assert "broken" in caplog.text
    assert hass.data[ALARMS]  # the features after it are there


async def test_corrupt_timer_is_skipped(hass: HomeAssistant, hass_storage, caplog) -> None:
    good = {
        "id": "01GOOD",
        "device_id": "dev1",
        "kind": "alarm",
        "name": "Uni",
        "status": "running",
        "created": "2026-10-15T05:00:00+00:00",
        "expires": "2099-10-15T06:00:00+00:00",
        "original_expires": "2099-10-15T06:00:00+00:00",
    }
    hass_storage[f"{DOMAIN}.timers"] = {
        "version": 1,
        "key": f"{DOMAIN}.timers",
        "data": {
            "timers": [
                {**good, "id": "01NEWKIND", "kind": "countdown"},  # newer format
                {"id": "01BROKEN"},
                {**good, "id": "01BADDATE", "expires": "tomorrow"},
                good,
            ]
        },
    }
    caplog.set_level(logging.WARNING)
    assert await async_setup_component(hass, DOMAIN, {})
    assert [t.id for t in hass.data[ENGINE].list()] == ["01GOOD"]
    # openvoicedisplay's own records only: caplog.text also holds asyncio's slow-callback warnings
    # under
    # load, which name this test
    skipped = [
        r
        for r in caplog.records
        if r.name.startswith("custom_components") and "skipped" in r.message
    ]
    assert len(skipped) == 3
    hass.data[ENGINE].async_shutdown()


def test_repair_issues_are_translated() -> None:
    import json
    from pathlib import Path

    folder = Path(__file__).parent.parent / "custom_components" / DOMAIN / "translations"
    for lang in ("en", "de"):
        issues = json.loads((folder / f"{lang}.json").read_text())["issues"]
        assert "{module}" in issues["module_failed"]["title"], lang
        assert "{feature}" in issues["feature_failed"]["title"], lang
        assert "{device}" in issues["feature_failed"]["description"], lang


ADMIN_SERVICES = {
    "display_eval": {"catalog": "x.json"},
    "memory_consolidate": {},
    "memory_clear": {},
    "assistant_brake": {"active": True},
    "turn_log": {},
    "local_commands_report": {},
}


async def test_costly_services_are_admin_only(hass: HomeAssistant, hass_read_only_user) -> None:
    await _assistant(hass)
    context = Context(user_id=hass_read_only_user.id)
    for name, data in ADMIN_SERVICES.items():
        response = hass.services.supports_response(DOMAIN, name).value != "none"
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN, name, data, blocking=True, context=context, return_response=response
            )


async def test_everyday_services_stay_open(hass: HomeAssistant, hass_read_only_user) -> None:
    await _assistant(hass)
    context = Context(user_id=hass_read_only_user.id)
    result = await hass.services.async_call(
        DOMAIN, "timer_list", {}, blocking=True, context=context, return_response=True
    )
    assert result is not None
