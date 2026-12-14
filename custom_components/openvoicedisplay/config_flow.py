"""Add a satellite; options override the derived entity links."""

from typing import Any

import probatio as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import llm, selector, translation

from . import resources, settings
from .ai.provider import llm_api_active
from .assistant.options_flow import AssistantOptionsFlow
from .const import (
    ASSISTANT_ID,
    BUILT_IN_AGENT,
    CONF_APPLY_DEFAULTS,
    CONF_LANGUAGE,
    CONF_MAIN_AGENT,
    CONF_SATELLITE,
    CONF_USER_NAME,
    CONF_WEATHER,
    DEVICES_URL,
    DOMAIN,
    NAME,
)
from .device_links import (
    satellite_device_id,
)
from .device_options_flow import DeviceOptionsFlow


class OpenVoiceDisplayConfigFlow(ConfigFlow, domain=DOMAIN):
    """The first entry is the main entry (settings, assistant); every other one adds a satellite."""

    VERSION = 2
    MINOR_VERSION = 9

    def __init__(self) -> None:
        self._agent: str | None = None
        self._satellite = ""
        self._title = ""
        self._area = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """First entry: pick the conversation agent (optional), check it, show what is taken from
        Home Assistant."""
        await resources.async_ensure_loaded(self.hass)
        if any(e.unique_id == ASSISTANT_ID for e in self._async_current_entries()):
            return await self.async_step_satellite()
        await self.async_set_unique_id(ASSISTANT_ID)
        if user_input is not None:
            self._agent = user_input.get(CONF_MAIN_AGENT) or None
            return await self.async_step_api_check()
        agents = set(self.hass.states.async_entity_ids("conversation")) - {BUILT_IN_AGENT}
        schema = vol.Schema(
            {
                vol.Optional(CONF_MAIN_AGENT): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="conversation", exclude_entities=[BUILT_IN_AGENT]
                    )
                )
            }
        )
        # without an agent the form explains where to add one: its own step, so HA translates the
        # text in the user's language
        return self.async_show_form(
            step_id="user" if agents else "user_no_agent", data_schema=schema
        )

    async def async_step_user_no_agent(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The first form when no conversation agent besides the built-in one exists yet."""
        return await self.async_step_user(user_input)

    async def async_step_api_check(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """OpenVoiceDisplay's LLM API has to be ticked on the agent; unknown storage is not a
        problem. The API exists only once the main entry is set up: on a first install there is
        nothing to tick yet (the repair issue and the setup page tell the user afterwards)."""
        if (
            self._agent is None
            or all(api.id != DOMAIN for api in llm.async_get_apis(self.hass))
            or llm_api_active(self.hass, self._agent) is not False
        ):
            return await self.async_step_summary()
        state = self.hass.states.get(self._agent)
        return self.async_show_menu(
            step_id="api_check",
            menu_options=["api_check", "summary"],
            description_placeholders={"agent": state.name if state else self._agent},
        )

    async def async_step_summary(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """What OpenVoiceDisplay takes from Home Assistant (changeable under Settings > General)."""
        if user_input is not None:
            options = {CONF_MAIN_AGENT: self._agent} if self._agent else {}
            return self.async_create_entry(title=NAME, data={}, options=options)

        def shown(key: str) -> str:
            return str(settings.get(self.hass, {}, key) or "")

        names = await translation.async_get_translations(
            self.hass, self.hass.config.language, "selector", [DOMAIN]
        )
        unset = names.get(f"component.{DOMAIN}.selector.summary_value.options.unset", "-")
        code = shown(CONF_LANGUAGE)
        weather = self.hass.states.get(shown(CONF_WEATHER))

        return self.async_show_form(
            step_id="summary",
            description_placeholders={
                "user_name": shown(CONF_USER_NAME) or unset,
                "language": names.get(f"component.{DOMAIN}.selector.language.options.{code}", code)
                or unset,
                "weather": (weather.name if weather else shown(CONF_WEATHER)) or unset,
            },
        )

    async def async_step_satellite(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            satellite = user_input[CONF_SATELLITE]
            device_id = satellite_device_id(self.hass, satellite)
            if device_id is None:
                errors["base"] = "no_device"
            else:
                # a pending discovery of the same satellite must not block this
                await self.async_set_unique_id(device_id, raise_on_progress=False)
                self._abort_if_unique_id_configured()
                device = dr.async_get(self.hass).async_get(device_id)
                title = (device.name_by_user or device.name) if device else None
                return self.async_create_entry(
                    title=title or satellite, data={**user_input, CONF_APPLY_DEFAULTS: True}
                )
        taken = [
            e.data[CONF_SATELLITE]
            for e in self._async_current_entries()
            if CONF_SATELLITE in e.data
        ]
        if not set(self.hass.states.async_entity_ids("assist_satellite")) - set(taken):
            return self.async_abort(
                reason="no_satellite", description_placeholders={"devices_url": DEVICES_URL}
            )
        schema = vol.Schema(
            {
                vol.Required(CONF_SATELLITE): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="assist_satellite", exclude_entities=taken)
                )
            }
        )
        return self.async_show_form(step_id="satellite", data_schema=schema, errors=errors)

    async def async_step_integration_discovery(
        self, discovery_info: dict[str, Any]
    ) -> ConfigFlowResult:
        """A satellite without a device (discovery.py); the name and area come from its device."""
        self._satellite = discovery_info[CONF_SATELLITE]
        device = dr.async_get(self.hass).async_get(
            satellite_device_id(self.hass, self._satellite) or ""
        )
        if device is None:
            return self.async_abort(reason="no_device")
        await self.async_set_unique_id(device.id)
        self._abort_if_unique_id_configured()
        area = ar.async_get(self.hass).async_get_area(device.area_id) if device.area_id else None
        self._title = device.name_by_user or device.name or self._satellite
        self._area = area.name if area else ""
        self.context["title_placeholders"] = {"name": self._title}
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title=self._title, data={CONF_SATELLITE: self._satellite, CONF_APPLY_DEFAULTS: True}
            )
        return self.async_show_form(
            step_id="confirm" if self._area else "confirm_no_area",
            description_placeholders={"name": self._title, "area": self._area},
        )

    async def async_step_confirm_no_area(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The same question without the area text (its own step: Home Assistant translates it)."""
        return await self.async_step_confirm(user_input)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        if config_entry.unique_id == ASSISTANT_ID:
            return AssistantOptionsFlow()
        return DeviceOptionsFlow()
