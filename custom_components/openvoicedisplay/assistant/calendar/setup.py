"""Calendar in the assistant entry: service ``calendar`` (the tool's fields) -> ``{result: text}``,
event ``openvoicedisplay_calendar_changed`` and calendar refresh after changes. It talks to the
calendar port only: a richer source an extension registered, else the calendar entities of
Home Assistant."""

import asyncio
import logging
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from ...data_sources.calendar_ha import HaCalendar
from ...data_sources.calendar_port import CalendarPort, announce_change, calendar_actions
from ...data_sources.calendar_port import calendar_port as registered_port
from ...services_helpers import register_service
from ...texts import text, user_name
from ..modules import running_instance
from .const import SERVICE_CALENDAR, TIMEOUT, WRITING_ACTIONS
from .tool import call, is_error

_LOGGER = logging.getLogger(__name__)
ACTIONS = ("read", "search", "add", "change", "delete", "undo")
FIELDS = ("day", "until", "new_day", "query", "title", "time", "end", "location", "notes")


def action_schema(hass: HomeAssistant) -> vol.Schema:
    """The service fields; the actions are the own ones and those other modules registered."""

    def known_action(value: Any) -> str:
        if value in (*ACTIONS, *calendar_actions(hass)):
            return str(value)
        raise vol.Invalid(f"unknown action {value}")

    return vol.Schema(
        {
            **{vol.Optional(f): vol.Any(None, cv.string) for f in (*FIELDS, "calendar", "id")},
            vol.Optional("action"): vol.Any(None, known_action),
        }
    )


def async_register_services(hass: HomeAssistant) -> None:
    async def calendar(call: ServiceCall) -> ServiceResponse:
        module: CalendarModule = running_instance(hass, "calendar")
        return {"result": await module.async_execute(dict(call.data))}

    register_service(
        hass, SERVICE_CALENDAR, calendar, action_schema(hass), SupportsResponse.OPTIONAL
    )


class CalendarModule:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._fallback = HaCalendar(hass, entry)

    @property
    def port(self) -> CalendarPort:
        return registered_port(self.hass, self._fallback)

    async def async_execute(self, data: dict[str, Any], language: str | None = None) -> str:
        """One tool call: answer text; after a change (answer
        not an error) the event and the calendar refresh."""
        language = language or self.hass.config.language
        today = dt_util.now().date()
        try:
            async with asyncio.timeout(TIMEOUT):
                answer = str(
                    await call(
                        self.port,
                        data,
                        today,
                        user_name(self.hass, self.entry, language),
                        language,
                    )
                )
        except Exception as err:  # the script's fallback (crash, 60 s limit)
            _LOGGER.warning("Calendar: %s", repr(err))
            answer = text(language, "calendar.unreachable")
        if data.get("action") in WRITING_ACTIONS and not is_error(answer):
            await announce_change(self.hass)
        return answer
