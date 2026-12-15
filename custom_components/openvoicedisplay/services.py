"""Services of the core, registered once in async_setup (those of the assistant modules: their
`services` in the module registry). Device = the satellite's HA device id."""

import json
import logging
from datetime import timedelta
from typing import Any

import probatio as vol
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.intent import IntentError
from homeassistant.util import dt as dt_util

from .assistant import turn_log
from .const import DOMAIN, SERVICE_REFRESH_CALENDAR
from .data import AssistantData, assistant_data, entry_for_device
from .display.alarm import return_to_normal
from .display.controller import DisplayController, Mode
from .display.views import fills_url
from .services_helpers import not_available, register_service, satellite_device
from .timers.engine import ENGINE, MAX_SECONDS
from .timers.ha_timers import HA_TIMERS, async_cancel_timer, async_start_timer
from .timers.models import Kind, resolve_at

_LOGGER = logging.getLogger(__name__)
MAX_SHOW_BYTES = 16384  # JSON size of the data of `show`; it is sent to every browser and kept
START_SCHEMA = vol.Schema(
    {
        vol.Required("device_id"): satellite_device,
        vol.Optional("kind", default=Kind.TIMER.value): vol.In([k.value for k in Kind]),
        vol.Exclusive("seconds", "when"): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=MAX_SECONDS)
        ),
        vol.Exclusive("at", "when"): cv.string,
        vol.Optional("name", default=""): vol.All(cv.string, vol.Length(max=100)),
    }
)
LIST_SCHEMA = vol.Schema({vol.Optional("device_id"): satellite_device})
CANCEL_SCHEMA = vol.Schema({vol.Required("timer_id"): vol.All(cv.ensure_list, [cv.string])})
STOP_SCHEMA = vol.Schema(
    {
        vol.Required("device_id"): satellite_device,
        vol.Optional("timer_ids"): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional("snooze", default=False): cv.boolean,
        vol.Optional("return_after", default=0): vol.All(vol.Coerce(float), vol.Range(min=0)),
    }
)


NAVIGATE_SCHEMA = vol.Schema(
    {vol.Required("device_id"): satellite_device, vol.Required("view"): cv.string}
)
MODE_SCHEMA = vol.Schema(
    {
        vol.Required("device_id"): satellite_device,
        vol.Required("mode"): vol.In([m.value for m in Mode]),
    }
)
SHOW_SCHEMA = vol.Schema(
    {
        vol.Required("device_id"): satellite_device,
        vol.Required("view"): cv.string,
        vol.Optional("data", default=dict): dict,
    }
)
BRAKE_SCHEMA = vol.Schema({vol.Required("active"): cv.boolean})


def _require_device(hass: HomeAssistant, device_id: str) -> None:
    if entry_for_device(hass, device_id) is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_device",
            translation_placeholders={"device_id": device_id},
        )


def _display(hass: HomeAssistant, device_id: str, view: str | None = None) -> DisplayController:
    _require_device(hass, device_id)
    entry = entry_for_device(hass, device_id)
    display = entry.runtime_data.display if entry else None
    if display is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_display",
            translation_placeholders={"device_id": device_id},
        )
    if view is not None and display.views and view not in {v.name for v in display.views}:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_view",
            translation_placeholders={"view": view},
        )
    return display


def _assistant(hass: HomeAssistant) -> AssistantData:
    if (data := assistant_data(hass)) is None:
        raise not_available("assistant_not_loaded")
    return data


def stop_timers(
    hass: HomeAssistant,
    device_id: str,
    timer_ids: list[str] | None = None,
    snooze: bool = False,
    return_after: float = 0,
) -> dict[str, Any]:
    """Snooze or end ringing timers; if any was ringing, mode normal after `return_after` s.
    Response {count, alarm}."""
    _require_device(hass, device_id)
    entry = entry_for_device(hass, device_id)
    assert entry is not None and entry.runtime_data.ringer is not None
    result = entry.runtime_data.ringer.stop_ringing(timer_ids, snooze)
    if result["count"]:
        return_to_normal(hass, device_id, return_after)
    return result


async def _start_ha_timer(
    hass: HomeAssistant, device_id: str, data: dict[str, Any]
) -> dict[str, Any]:
    """Start a HA timer and report it as the engine does (id, expires, remaining)."""
    seconds = data.get("seconds")
    if seconds is None:
        if data.get("at") is None:
            raise ValueError("Give exactly one of seconds or at")
        seconds = round(
            (resolve_at(data["at"], dt_util.utcnow()) - dt_util.utcnow()).total_seconds()
        )
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    watcher = hass.data[HA_TIMERS]
    await watcher.async_refresh()
    before = {t.id for t in watcher.timers(device_id)}
    started = dt_util.utcnow()
    try:
        await async_start_timer(hass, device_id, seconds, data["name"])
    except IntentError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_timer_support",
            translation_placeholders={"device_id": device_id},
        ) from err
    await watcher.async_refresh()
    new = [t for t in watcher.timers(device_id) if t.id not in before]
    # started, but not readable (the watcher is off and the device has its own handler): no id
    timer_id = max(new, key=lambda t: t.ends_at).id if new else ""
    ends = (
        max(new, key=lambda t: t.ends_at).ends_at if new else started + timedelta(seconds=seconds)
    )
    now = dt_util.utcnow()
    return {
        "id": timer_id,
        "expires": ends.isoformat(),
        "remaining": max(0, round((ends - now).total_seconds())),
    }


def async_register_services(hass: HomeAssistant) -> None:
    """Register once in async_setup; services stay while entries come and go."""

    async def timer_start(call: ServiceCall) -> ServiceResponse:
        data: dict[str, Any] = dict(call.data)
        device_id = data["device_id"]
        _require_device(hass, device_id)
        kind = Kind(data["kind"])
        try:
            if kind is Kind.TIMER:
                return await _start_ha_timer(hass, device_id, data)
            timer = hass.data[ENGINE].start(
                device_id,
                kind,
                seconds=data.get("seconds"),
                at=data.get("at"),
                name=data["name"],
            )
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_time",
                translation_placeholders={"error": str(err)},
            ) from err
        now = dt_util.utcnow()
        return {
            "id": timer.id,
            "expires": timer.expires.isoformat(),
            "remaining": timer.remaining(now),
        }

    async def timer_list(call: ServiceCall) -> ServiceResponse:
        now = dt_util.utcnow()
        device_id = call.data.get("device_id")
        timers = [{**t.as_dict(now), "source": DOMAIN} for t in hass.data[ENGINE].list(device_id)]
        if watcher := hass.data.get(HA_TIMERS):
            timers += [t.as_dict(now) for t in watcher.timers(device_id)]
        timers.sort(key=lambda t: t["expires"])
        return {"timers": timers}  # type: ignore[dict-item]

    async def timer_cancel(call: ServiceCall) -> ServiceResponse:
        engine = hass.data[ENGINE]
        watcher = hass.data.get(HA_TIMERS)
        cancelled = 0
        ids = [i for i in call.data["timer_id"] if not engine.cancel(i)]
        cancelled += len(call.data["timer_id"]) - len(ids)
        if watcher and ids:
            await watcher.async_refresh()  # a stale chip may name a timer that is gone
        for timer_id in ids:
            if watcher and (ha_timer := watcher.get(timer_id)):
                if entry_for_device(hass, ha_timer.device_id) is None:
                    continue
                try:
                    await async_cancel_timer(hass, ha_timer)
                except IntentError as err:  # e.g. two identical timers on one device
                    _LOGGER.warning("Timer %s was not cancelled: %s", timer_id, err)
                    continue
                cancelled += 1
        return {"cancelled": cancelled}

    async def timer_stop(call: ServiceCall) -> ServiceResponse:
        return stop_timers(
            hass,
            call.data["device_id"],
            call.data.get("timer_ids"),
            call.data["snooze"],
            call.data["return_after"],
        )

    register_service(
        hass, "timer_stop", timer_stop, STOP_SCHEMA, SupportsResponse.OPTIONAL, needs_entry=True
    )
    register_service(
        hass, "timer_start", timer_start, START_SCHEMA, SupportsResponse.OPTIONAL, needs_entry=True
    )
    register_service(
        hass, "timer_list", timer_list, LIST_SCHEMA, SupportsResponse.ONLY, needs_entry=True
    )
    register_service(
        hass,
        "timer_cancel",
        timer_cancel,
        CANCEL_SCHEMA,
        SupportsResponse.OPTIONAL,
        needs_entry=True,
    )

    async def navigate(call: ServiceCall) -> None:
        _display(hass, call.data["device_id"], call.data["view"]).navigate(call.data["view"])

    async def set_mode(call: ServiceCall) -> None:
        _display(hass, call.data["device_id"]).set_mode(Mode(call.data["mode"]))

    async def show(call: ServiceCall) -> None:
        display = _display(hass, call.data["device_id"], call.data["view"])
        data = dict(call.data["data"])
        if len(json.dumps(data, default=str)) > MAX_SHOW_BYTES:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="data_too_large",
                translation_placeholders={"limit": str(MAX_SHOW_BYTES)},
            )
        config = next((v for v in display.views if v.name == call.data["view"]), None)
        # `show` is open to every user, but a URL on a shared display (a fake login page in the
        # iframe) is admin-only. No user = automation or the integration itself.
        if config and fills_url(config, data) and call.context.user_id:
            user = await hass.auth.async_get_user(call.context.user_id)
            if user is None or not user.is_admin:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="url_needs_admin"
                )
        display.show(call.data["view"], data)

    register_service(hass, "navigate", navigate, NAVIGATE_SCHEMA)
    register_service(hass, "set_mode", set_mode, MODE_SCHEMA)
    register_service(hass, "show", show, SHOW_SCHEMA)

    async def assistant_brake(call: ServiceCall) -> None:
        await _assistant(hass).brake.async_set(call.data["active"])

    async def turn_log_service(call: ServiceCall) -> ServiceResponse:
        if (log := _assistant(hass).turn_log) is None:
            raise not_available("turn_log_off")
        turns = log.turns(call.data["days"])
        # a list of plain dicts is JSON, the stub only knows JsonValueType
        return {"summary": turn_log.summarize(turns), "turns": turns}  # type: ignore[dict-item]

    async def refresh_calendar(call: ServiceCall) -> None:
        if sensor := _assistant(hass).calendar_sensor:
            await sensor.async_refresh()

    register_service(hass, "assistant_brake", assistant_brake, BRAKE_SCHEMA, admin=True)
    register_service(
        hass,
        turn_log.SERVICE,
        turn_log_service,
        turn_log.SCHEMA,
        SupportsResponse.ONLY,
        admin=True,
    )
    register_service(hass, SERVICE_REFRESH_CALENDAR, refresh_calendar)
