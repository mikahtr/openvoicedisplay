"""Repair issues for entity ids that the options refer to but Home Assistant does not know.

Only the feature that uses the entity is skipped (the setup code copes with a missing entity);
this module tells the user what is missing and where to fix it. Never raises."""

import logging
from collections.abc import Callable

from homeassistant.config_entries import SIGNAL_CONFIG_ENTRY_CHANGED, ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.start import async_at_started

from . import settings
from .const import (
    ASSISTANT_ID,
    CONF_ALARM,
    CONF_ASSISTANT_TOOLS,
    CONF_AUTO_BRIGHTNESS,
    CONF_BRIGHTNESS,
    CONF_CALENDAR_LIST,
    CONF_DND,
    CONF_FALLBACK_AGENT,
    CONF_LIGHT_SENSOR,
    CONF_MAIN_AGENT,
    CONF_MEDIA_PLAYER,
    CONF_MUSIC_PLAYER,
    CONF_MUTE,
    CONF_PAUSE_ENTITY,
    CONF_PIPELINE,
    CONF_REFRESH,
    CONF_SEARCH_AGENT,
    CONF_WAKE_THRESHOLD,
    CONF_WEATHER,
    DOMAIN,
)
from .device_links import links_from_entry
from .features import FeatureOptions
from .flow_helpers import pipeline_ids
from .known_entities import entity_exists

_LOGGER = logging.getLogger(__name__)
DEBOUNCE_SECONDS = 2
PREFIX = "missing_entity_"
API_PREFIX = "llm_api_missing_"

# setting → area of the options where to fix it; the issue's translation key is
# missing_entity_<area>, whose text names the place
MAIN_AREA = {
    CONF_WEATHER: "modules",
    CONF_MAIN_AGENT: "assistant",
    CONF_FALLBACK_AGENT: "assistant",
    CONF_SEARCH_AGENT: "assistant",
    CONF_PAUSE_ENTITY: "assistant",
    CONF_PIPELINE: "assistant",
}
Reference = tuple[str, str, str]  # setting, entity id (or pipeline id), area


def _main_references(hass: HomeAssistant, entry: ConfigEntry) -> list[Reference]:
    refs: list[Reference] = []
    for key in (
        CONF_WEATHER,
        CONF_MAIN_AGENT,
        CONF_FALLBACK_AGENT,
        CONF_SEARCH_AGENT,
        CONF_PAUSE_ENTITY,
    ):
        value = settings.get(hass, entry.options, key)
        if value and not entity_exists(hass, str(value)):
            refs.append((key, str(value), MAIN_AREA[key]))
    pipeline = settings.get(hass, entry.options, CONF_PIPELINE)
    if pipeline and pipeline not in pipeline_ids(hass):
        refs.append((CONF_PIPELINE, str(pipeline), MAIN_AREA[CONF_PIPELINE]))
    for row in entry.options.get(CONF_ASSISTANT_TOOLS) or []:
        if (script := row.get("script")) and not entity_exists(hass, script):
            refs.append((f"tool_{row['name']}", script, "tools"))
    for row in entry.options.get(CONF_CALENDAR_LIST) or []:
        if (entity := row.get("entity")) and not entity_exists(hass, entity):
            refs.append((f"calendar_{entity}", entity, "calendars"))
    return refs


def _device_references(hass: HomeAssistant, entry: ConfigEntry) -> list[Reference]:
    links = links_from_entry(hass, entry)
    features = FeatureOptions.from_entry(entry)
    values: list[Reference] = [
        (key, str(getattr(links, field)), "device")
        for key, field in (
            (CONF_ALARM, "alarm"),
            (CONF_MEDIA_PLAYER, "media_player"),
            (CONF_WAKE_THRESHOLD, "wake_threshold"),
            (CONF_BRIGHTNESS, "brightness"),
            (CONF_MUTE, "mute"),
            (CONF_MUSIC_PLAYER, "music_player"),
            (CONF_REFRESH, "refresh"),
            (CONF_LIGHT_SENSOR, "light_sensor"),
            (CONF_DND, "dnd"),
            (CONF_AUTO_BRIGHTNESS, "auto_brightness"),
        )
        if getattr(links, field)
    ]
    if features.presence_entity:
        values.append(("presence_entity", features.presence_entity, "device"))
    values += [(f"busy_entities_{e}", e, "device") for e in features.busy_entities]
    return [ref for ref in values if not entity_exists(hass, ref[1])]


@callback
def check(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Raise an issue for each missing reference of the entry, clear the ones that are fixed."""
    try:
        refs = (
            _main_references(hass, entry)
            if entry.unique_id == ASSISTANT_ID
            else _device_references(hass, entry)
        )
        if entry.unique_id == ASSISTANT_ID:
            _check_llm_api(hass, entry)
        current = {f"{PREFIX}{entry.entry_id}_{key}": (key, *rest) for key, *rest in refs}
        _clear(hass, entry, keep=set(current))
        for issue_id, (setting, entity, area) in current.items():
            ir.async_create_issue(
                hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=f"missing_entity_{area}",
                translation_placeholders={"setting": setting, "entity": entity},
            )
    except Exception:
        _LOGGER.exception("Checking the references of %s failed", entry.title)


def _check_llm_api(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """An issue while the main agent exists but OpenVoiceDisplay's LLM API is not ticked on it."""
    from .ai.provider import llm_api_active  # heavy import: only when needed

    issue_id = f"{API_PREFIX}{entry.entry_id}"
    agent = settings.get(hass, entry.options, CONF_MAIN_AGENT)
    if agent and entity_exists(hass, str(agent)) and llm_api_active(hass, str(agent)) is False:
        state = hass.states.get(str(agent))
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="llm_api_missing",
            translation_placeholders={"agent": state.name if state else str(agent)},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, issue_id)


def _clear(hass: HomeAssistant, entry: ConfigEntry, keep: set[str]) -> None:
    prefix = f"{PREFIX}{entry.entry_id}_"
    for domain, issue_id in list(ir.async_get(hass).issues):
        if domain == DOMAIN and issue_id.startswith(prefix) and issue_id not in keep:
            ir.async_delete_issue(hass, DOMAIN, issue_id)


@callback
def async_watch(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Check once Home Assistant has started (late integrations; at once if it already has) and,
    debounced, whenever an entity is created, removed or renamed or a config entry changes.
    Nothing is checked earlier:
    most entities do not exist yet. The issues go away with the entry."""
    timer: Callable[[], None] | None = None

    @callback
    def run(_now: object = None) -> None:
        nonlocal timer
        timer = None
        check(hass, entry)

    @callback
    def registry_changed(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        nonlocal timer
        if event.data["action"] == "update" and "old_entity_id" not in event.data:
            return
        if timer:
            timer()
        timer = async_call_later(hass, DEBOUNCE_SECONDS, run)

    @callback
    def entry_changed(*_args: object) -> None:
        nonlocal timer
        if timer:
            timer()
        timer = async_call_later(hass, DEBOUNCE_SECONDS, run)

    @callback
    def stop() -> None:
        if timer:
            timer()
        try:
            ir.async_delete_issue(hass, DOMAIN, f"{API_PREFIX}{entry.entry_id}")
            _clear(hass, entry, keep=set())
        except Exception:
            _LOGGER.exception("Clearing the issues of %s failed", entry.title)

    entry.async_on_unload(async_at_started(hass, run))
    entry.async_on_unload(hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, registry_changed))
    # the agent keeps the ticked LLM APIs in its own config entry (subentry)
    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, entry_changed)
    )
    entry.async_on_unload(stop)
