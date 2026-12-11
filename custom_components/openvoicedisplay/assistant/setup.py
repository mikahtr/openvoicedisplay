"""Set up the assistant entry: LLM API, answer events, brake, modules."""

from homeassistant.components.conversation.chat_log import async_subscribe_chat_logs
from homeassistant.components.sensor import SensorEntity
from homeassistant.components.stt import SpeechToTextEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .. import settings
from ..ai.provider import entity_model
from ..const import (
    CONF_FALLBACK_AGENT,
    CONF_LLM_WARMUP,
    CONF_MAIN_AGENT,
    CONF_PIPELINE,
    CONF_PROMPT_TAIL,
    CONF_TURN_LOG,
    EVENT_SATELLITE,
    EVENT_USAGE,
    SIGNAL_MAIN_OPTIONS,
)
from ..data import AssistantData
from .brake import Brake
from .command_history import CommandHistory
from .last_answer import LastAnswerSensor
from .last_satellite import LastSatelliteSensor
from .llm_api import OpenVoiceDisplayAPI
from .modules import async_start_modules, started_modules
from .tools import tools_from_entry
from .turn_log import async_remove as turn_log_remove
from .turn_log import async_setup_turn_log
from .warmup import Warmup
from .warmup import async_preload as async_preload_warmup
from .watcher import AnswerWatcher

PLATFORMS = ["binary_sensor", "number", "sensor", "stt"]


async def async_setup_assistant(hass: HomeAssistant, entry: ConfigEntry) -> None:
    brake = Brake(
        hass,
        settings.get(hass, entry.options, CONF_PIPELINE),
        settings.get(hass, entry.options, CONF_FALLBACK_AGENT),
    )
    await brake.async_load()
    history = CommandHistory(hass)
    entry.runtime_data = AssistantData(brake, history)
    tools = tools_from_entry(hass, entry)
    entry.async_on_unload(history.start())
    if settings.get(hass, entry.options, CONF_TURN_LOG):
        await async_setup_turn_log(hass, entry)
    else:
        await turn_log_remove(hass)  # switched off: nothing of it is kept
    await async_start_modules(hass, entry, tools)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    api = OpenVoiceDisplayAPI(hass, tools, settings.get(hass, entry.options, CONF_PROMPT_TAIL))
    entry.async_on_unload(llm.async_register_api(hass, api))
    if agent := settings.get(hass, entry.options, CONF_MAIN_AGENT):
        watcher = AnswerWatcher(hass, agent, model=lambda: entity_model(hass, agent))
        entry.async_on_unload(async_subscribe_chat_logs(hass, watcher.on_chat_log))
        entry.async_on_unload(watcher.async_stop)
        if settings.get(hass, entry.options, CONF_LLM_WARMUP):
            await async_preload_warmup(hass)
            warmup = Warmup(hass, agent)
            entry.async_on_unload(hass.bus.async_listen(EVENT_USAGE, warmup.on_usage))
            entry.async_on_unload(hass.bus.async_listen(EVENT_SATELLITE, warmup.on_satellite))
    entry.async_on_unload(entry.add_update_listener(_reload))


def assistant_stt(hass: HomeAssistant) -> list[SpeechToTextEntity]:
    """Speech-to-text entities of the running modules."""
    return [e for s in started_modules(hass) if s.stt_entities for e in s.stt_entities()]


def assistant_sensors(hass: HomeAssistant) -> list[SensorEntity]:
    """Sensors of the assistant entry: last satellite plus those of the running modules."""
    sensors: list[SensorEntity] = [LastSatelliteSensor(hass), LastAnswerSensor(hass)]
    for started in started_modules(hass):
        if started.sensors:
            sensors += started.sensors()
    return sensors


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    async_dispatcher_send(hass, SIGNAL_MAIN_OPTIONS)
    await hass.config_entries.async_reload(entry.entry_id)
