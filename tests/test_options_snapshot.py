"""Golden snapshot of every options-flow page (main entry and a device entry, normal and expert).
Refresh only on purpose: `UPDATE_OPTIONS_SNAPSHOT=1 pytest tests/test_options_snapshot.py`."""

import json
import os
from pathlib import Path

from homeassistant.core import HomeAssistant

from tests.options_snapshot import main_pages, render
from tests.settings_nav import add_agent
from tests.test_config_flow import _create, add_main_entry

GOLDEN = Path(__file__).parent / "fixtures" / "options_snapshot.json"
# a typical household: some modules on, some values changed from their defaults
OPTIONS = {
    "user_name": "Alex",
    "speech": True,
    "speech_keywords": ["OpenVoiceDisplay"],
    "smart_turn": True,
    "turn_pause": 0.6,
    "memory": True,
    "display_agent": True,
    "calendar": True,
    "costs": True,
    "hours": 24,
    "display_views": {"weather": "info"},
}
DEVICE_OPTIONS = {"night_lux": 2.5, "presence": "person.alex", "browser_id": "dev-1"}


async def _snapshot(hass: HomeAssistant, satellite) -> dict:
    agent = add_agent(hass, ["assist", "openvoicedisplay"])
    main = add_main_entry(hass, options={**OPTIONS, "main_agent": agent})
    device = (await _create(hass, satellite.satellite))["result"]
    hass.config_entries.async_update_entry(device, options=DEVICE_OPTIONS)
    out = {}
    for mode, expert in (("normal", False), ("expert", True)):
        options = {**main.options, "expert_mode": expert}
        hass.config_entries.async_update_entry(main, options=options)
        out[f"main/{mode}"] = await main_pages(hass, main)
        device_page = await hass.config_entries.options.async_init(device.entry_id)
        out[f"device/{mode}"] = render(device_page)
    return out


async def test_options_flow_pages_match_the_golden_snapshot(hass: HomeAssistant, satellite) -> None:
    current = json.loads(json.dumps(await _snapshot(hass, satellite)))
    if os.environ.get("UPDATE_OPTIONS_SNAPSHOT"):
        text = json.dumps(current, indent=1, ensure_ascii=False) + "\n"
        GOLDEN.write_text(text, encoding="utf-8")
    assert current == json.loads(GOLDEN.read_text(encoding="utf-8"))
