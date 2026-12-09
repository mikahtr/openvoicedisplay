"""Options flow of a device entry (a satellite): its features in folded sections, the entity
links in expert mode."""

from collections.abc import Mapping
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigFlowResult, OptionsFlow
from homeassistant.data_entry_flow import section
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import selector

from . import resources, settings
from .const import (
    CONF_ALARM,
    CONF_ALARM_RETURN,
    CONF_ALARM_SOUND,
    CONF_ALARM_VIEW,
    CONF_AUTO_BRIGHTNESS,
    CONF_BACKGROUND,
    CONF_BRIGHTNESS,
    CONF_BRIGHTNESS_FACTOR,
    CONF_BRIGHTNESS_MAX,
    CONF_BRIGHTNESS_MIN,
    CONF_BRIGHTNESS_OFFSET,
    CONF_BRIGHTNESS_TOLERANCE,
    CONF_BROWSER_ID,
    CONF_BUSY,
    CONF_DAY_LUX,
    CONF_DAY_MINUTES,
    CONF_DND,
    CONF_EXPERT,
    CONF_LIGHT_SENSOR,
    CONF_LIST_VIEW,
    CONF_LOCAL_ANSWER_VIEW,
    CONF_LUX_STABLE,
    CONF_MEDIA_PLAYER,
    CONF_MUSIC_PLAYER,
    CONF_MUTE,
    CONF_NIGHT_END,
    CONF_NIGHT_LUX,
    CONF_NIGHT_START,
    CONF_PRESENCE,
    CONF_REFRESH,
    CONF_REMINDER_CHIME,
    CONF_SATELLITE,
    CONF_WAKE_THRESHOLD,
)
from .device_links import (
    links_from_entry,
    satellite_device_id,
    strip_derived_links,
)
from .display.views import views_from_entry
from .features import DEFAULTS
from .flow_helpers import clean, number, number_errors, view_select
from .flow_helpers import entity as _entity
from .flow_helpers import optional as _optional

FEATURE_SECTIONS: dict[str, dict[str, selector.Selector]] = {
    "alarm_display": {
        CONF_ALARM_VIEW: view_select([]),
        CONF_ALARM_RETURN: number(0, 300, unit="s"),
    },
    "local": {
        CONF_LOCAL_ANSWER_VIEW: view_select([]),
        CONF_LIST_VIEW: view_select([]),
    },
    "night": {
        CONF_NIGHT_START: selector.TimeSelector(),
        CONF_NIGHT_END: selector.TimeSelector(),
        CONF_NIGHT_LUX: number(0, 1000, 0.1, "lx"),
        CONF_DAY_LUX: number(0, 100000, 0.1, "lx"),
        CONF_DAY_MINUTES: number(0, 120, unit="min"),
    },
    "auto_brightness": {
        CONF_BRIGHTNESS_FACTOR: number(0, 100, 0.1),
        CONF_BRIGHTNESS_OFFSET: number(-100, 100, 0.1),
        CONF_BRIGHTNESS_MIN: number(0, 100, unit="%"),
        CONF_BRIGHTNESS_MAX: number(0, 100, unit="%"),
        CONF_BRIGHTNESS_TOLERANCE: number(0, 100, unit="%"),
        CONF_LUX_STABLE: number(0, 600, unit="s"),
    },
    "reminders": {
        CONF_PRESENCE: selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain=["person", "device_tracker", "binary_sensor", "input_boolean"]
            )
        ),
        CONF_REMINDER_CHIME: selector.TextSelector(),
        CONF_BUSY: selector.EntitySelector(selector.EntitySelectorConfig(multiple=True)),
    },
    "cards": {
        CONF_BACKGROUND: selector.TextSelector(),
    },
}
# options of the shipped cards; empty = card default (gradient, HA's language)
CARD_DEFAULTS: dict[str, Any] = {CONF_BACKGROUND: ""}
VIEW_KEYS = (
    CONF_ALARM_VIEW,
    CONF_LOCAL_ANSWER_VIEW,
    CONF_LIST_VIEW,
)  # filled with the views that exist
# tuning a layperson cannot choose (lux, factors, seconds): only in expert mode
EXPERT_KEYS = (
    CONF_NIGHT_LUX,
    CONF_DAY_LUX,
    CONF_DAY_MINUTES,
    CONF_BRIGHTNESS_FACTOR,
    CONF_BRIGHTNESS_OFFSET,
    CONF_BRIGHTNESS_TOLERANCE,
    CONF_LUX_STABLE,
)
CLEARABLE = (CONF_PRESENCE, CONF_REMINDER_CHIME, *CARD_DEFAULTS)


LINKS = "links"  # expert section: entity links that are found automatically
LINK_KEYS = (
    CONF_ALARM,
    CONF_MEDIA_PLAYER,
    CONF_WAKE_THRESHOLD,
    CONF_ALARM_SOUND,
    CONF_BRIGHTNESS,
    CONF_MUTE,
    CONF_MUSIC_PLAYER,
    CONF_REFRESH,
    CONF_LIGHT_SENSOR,
    CONF_DND,
    CONF_AUTO_BRIGHTNESS,
)


def _feature_sections(
    options: Mapping[str, Any], view_names: list[str], expert: bool
) -> dict[vol.Optional, Any]:
    """Collapsed sections with the device features (3g); values default to features.DEFAULTS."""
    out: dict[vol.Optional, Any] = {}
    for name, fields in FEATURE_SECTIONS.items():
        schema: dict[vol.Optional, selector.Selector] = {}
        for key, sel in fields.items():
            if key in EXPERT_KEYS and not expert:
                continue
            value = options.get(key, {**DEFAULTS, **CARD_DEFAULTS}[key])
            marker = _optional(key, value) if key in CLEARABLE else vol.Optional(key, default=value)
            schema[marker] = view_select(view_names, value) if key in VIEW_KEYS else sel
        out[vol.Optional(name)] = section(vol.Schema(schema), {"collapsed": True})
    return out


def _flatten(user_input: dict[str, Any]) -> dict[str, Any]:
    """Section values are stored as plain options (features read them flat)."""
    flat: dict[str, Any] = {}
    for key, value in user_input.items():
        if (key in FEATURE_SECTIONS or key == LINKS) and isinstance(value, dict):
            flat.update(value)
        else:
            flat[key] = value
    return flat


def _only_changed(options: Mapping[str, Any]) -> dict[str, Any]:
    """The form shows every default; only values that differ from it are stored (numbers compared
    as numbers, whole floats from the number selector stored as ints)."""
    out: dict[str, Any] = {}
    for key, value in options.items():
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if key not in DEFAULTS or value != DEFAULTS[key]:
            out[key] = value
    return out


class DeviceOptionsFlow(OptionsFlow):
    """Options of a device entry: override entity links, alarm sound and display."""

    @property
    def _expert(self) -> bool:
        """The expert mode is a setting of the main entry (the satellite asks it)."""
        return bool(settings.get(self.hass, settings.main_options(self.hass), CONF_EXPERT))

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await resources.async_ensure_loaded(self.hass)
        return await self.async_step_device()

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        links = links_from_entry(self.hass, self.config_entry)
        options = self.config_entry.options
        expert = self._expert
        view_names = [v.name for v in views_from_entry(settings.main_entry(self.hass))]
        schema_fields: dict[Any, Any] = _feature_sections(options, view_names, expert)
        if expert:
            # the panel pairs a browser by itself (picker, ?device=); this is the manual way
            schema_fields[
                vol.Optional(CONF_BROWSER_ID, default=options.get(CONF_BROWSER_ID, ""))
            ] = selector.TextSelector()
            schema_fields[vol.Optional(LINKS)] = section(
                vol.Schema(
                    {
                        _optional(CONF_ALARM, links.alarm): _entity("switch"),
                        _optional(CONF_MEDIA_PLAYER, links.media_player): _entity("media_player"),
                        _optional(CONF_WAKE_THRESHOLD, links.wake_threshold): _entity("number"),
                        vol.Optional(
                            CONF_ALARM_SOUND, default=options.get(CONF_ALARM_SOUND, "")
                        ): selector.TextSelector(),
                        _optional(CONF_BRIGHTNESS, links.brightness): _entity("number"),
                        _optional(CONF_MUTE, links.mute): _entity("switch"),
                        _optional(CONF_MUSIC_PLAYER, links.music_player): _entity("media_player"),
                        _optional(CONF_REFRESH, links.refresh): _entity("button"),
                        _optional(CONF_LIGHT_SENSOR, links.light_sensor): _entity("sensor"),
                        _optional(CONF_DND, links.dnd): _entity("switch"),
                        _optional(CONF_AUTO_BRIGHTNESS, links.auto_brightness): _entity("switch"),
                    }
                ),
                {"collapsed": True},
            )
        schema = vol.Schema(schema_fields)
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = clean(user_input)
            errors = number_errors(user_input)
            if not errors:
                # links, browser id and tuning are only in the expert form: what is stored stays
                hidden = (*LINK_KEYS, CONF_BROWSER_ID, *EXPERT_KEYS)
                kept = {} if expert else {k: v for k, v in options.items() if k in hidden}
                stored = strip_derived_links(
                    self.hass,
                    self.config_entry.data[CONF_SATELLITE],
                    {**kept, **_only_changed(_flatten(user_input))},
                )
                return self.async_create_entry(data=stored)
        return self.async_show_form(
            step_id="device",
            data_schema=schema,
            errors=errors,
            description_placeholders={"device": self._app_device_name(links.satellite)},
        )

    def _app_device_name(self, satellite: str) -> str:
        """Name of the satellite's own device: where brightness, volume and wake word are set."""
        device_id = satellite_device_id(self.hass, satellite)
        device = dr.async_get(self.hass).async_get(device_id) if device_id else None
        return (device.name_by_user or device.name or satellite) if device else satellite
