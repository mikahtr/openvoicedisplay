"""openvoicedisplay: displays and voice satellites for Home Assistant."""

import logging

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .assistant import setup as assistant_setup
from .assistant import turn_log
from .assistant.brake import async_restore as async_restore_brake
from .assistant.modules import async_register_module_services, async_remove_modules
from .const import (
    ASSISTANT_ID,
    CONF_APPLY_DEFAULTS,
    CONF_BROWSER_ID,
    DOMAIN,
    VERSION,
)
from .data import OpenVoiceDisplayConfigEntry, OpenVoiceDisplayData, household
from .data_sources import setup as data_setup
from .device_links import links_from_entry
from .discovery import async_discover, async_watch_satellites
from .display import settings_page, setup_page, websocket
from .display.panel import async_register_panel, async_register_static, async_remove_panel
from .display.setup import async_setup_display
from .entity import SatelliteAvailability
from .features import async_setup_domain, async_setup_features
from .household_defaults import async_apply_defaults
from .migration import async_migrate_entry as async_migrate_entry  # HA calls it by name
from .repairs_check import async_watch
from .resources import preload
from .services import async_register_services
from .store import async_remove_stores
from .timers import ha_handler, vaca
from .timers.engine import ENGINE, TIMERS_STORE, TimerEngine
from .timers.ringer import Ringer

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS: list[str] = [
    "binary_sensor",
    "event",
    "image",
    "number",
    "select",
    "sensor",
    "switch",
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Shared engine and services, independent of individual devices."""
    await hass.async_add_executor_job(preload)

    def warning_seconds(_device_id: str) -> int:
        return household(hass).warning_seconds

    engine = TimerEngine(hass, warning_seconds)
    await engine.async_load()
    hass.data[ENGINE] = engine

    def shutdown(_event: Event) -> None:
        engine.async_shutdown()

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, shutdown)
    version = str((await async_get_integration(hass, DOMAIN)).version)
    hass.data[VERSION] = version
    websocket.async_register(hass)
    setup_page.async_register(hass)
    settings_page.async_register(hass)
    await async_register_static(hass, version)
    async_register_services(hass)
    async_register_module_services(hass)
    await async_setup_domain(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> bool:
    await async_register_panel(hass, hass.data[VERSION])
    if entry.unique_id == ASSISTANT_ID:

        @callback
        def sources_loaded() -> None:
            if entry.state is ConfigEntryState.LOADED:
                websocket.async_sources_changed(hass)

        entry.async_on_unload(entry.async_on_state_change(sources_loaded))
        data_setup.async_setup_data(hass, entry)
        await assistant_setup.async_setup_assistant(hass, entry)
        async_watch(hass, entry)
        entry.async_on_unload(async_watch_satellites(hass))
        async_discover(hass)
        return True
    links = links_from_entry(hass, entry)
    satellite = SatelliteAvailability(hass, links.satellite, entry.title)
    entry.runtime_data = OpenVoiceDisplayData(
        device_id=entry.unique_id or "", links=links, satellite=satellite
    )
    entry.async_on_unload(satellite.start())

    @callback
    def device_loaded() -> None:
        if entry.state is ConfigEntryState.LOADED:
            websocket.async_device_ready(hass)

    entry.async_on_unload(entry.async_on_state_change(device_loaded))
    if browser_id := entry.options.get(CONF_BROWSER_ID, ""):
        await async_setup_display(hass, entry, browser_id)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    ringer = Ringer(hass, entry, hass.data[ENGINE])
    entry.runtime_data.ringer = ringer
    await ringer.async_start()
    await async_setup_features(hass, entry)
    entry.async_on_unload(ha_handler.async_watch(hass, entry))
    if unsub := vaca.async_watch(hass, entry):
        entry.async_on_unload(unsub)
    if entry.data.get(CONF_APPLY_DEFAULTS):  # a new device, once
        hass.config_entries.async_update_entry(
            entry, data={k: v for k, v in entry.data.items() if k != CONF_APPLY_DEFAULTS}
        )
        await async_apply_defaults(hass, [entry.runtime_data.links])
        _start_in_area_of_satellite(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_reload_on_options))
    async_watch(hass, entry)
    return True


def _start_in_area_of_satellite(hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
    registry = dr.async_get(hass)
    device_id = entry.runtime_data.device_id
    satellite = registry.async_get(device_id)
    own = registry.async_get_device_by_identifier((DOMAIN, device_id), entry.entry_id)
    if satellite and own and own.area_id is None:
        registry.async_update_device(own.id, area_id=satellite.area_id)


async def async_unload_entry(hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> bool:
    if entry.unique_id == ASSISTANT_ID:
        unloaded = await hass.config_entries.async_unload_platforms(
            entry, assistant_setup.PLATFORMS
        )
    else:
        if entry.runtime_data.ringer:
            await entry.runtime_data.ringer.async_stop()
        unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and not any(
        e.entry_id != entry.entry_id for e in hass.config_entries.async_loaded_entries(DOMAIN)
    ):
        async_remove_panel(hass)  # the last one: the sidebar entry goes, services refuse
    return unloaded


async def _reload_on_options(hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_entry(hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
    """A removed entry takes its data along: a satellite its timers and its own stores, the
    assistant its sentences and every store the devices left do not use, the last entry all."""
    if entry.unique_id == ASSISTANT_ID:
        await async_restore_brake(hass)
        await async_remove_modules(hass)
        await turn_log.async_remove(hass)
    if entry.unique_id != ASSISTANT_ID and ENGINE in hass.data:
        hass.data[ENGINE].remove_device(entry.unique_id or "")
        ha_handler.async_remove(hass, entry.unique_id or "")
    others = [e for e in hass.config_entries.async_entries(DOMAIN) if e.entry_id != entry.entry_id]
    devices = tuple(f".{e.entry_id}" for e in others if e.unique_id != ASSISTANT_ID)
    if not others:
        if ENGINE in hass.data:
            await hass.data[ENGINE].async_remove_store()
        await async_remove_stores(hass, lambda key: False)
    elif entry.unique_id == ASSISTANT_ID:
        await async_remove_stores(hass, lambda key: key == TIMERS_STORE or key.endswith(devices))
    else:
        await async_remove_stores(hass, lambda key: not key.endswith(f".{entry.entry_id}"))
