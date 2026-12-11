"""Calendar node: upcoming events of several calendars with one colour per calendar."""

import datetime as dt
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from ..const import CONF_CALENDAR_LIST, DOMAIN
from .node import DataNode

_LOGGER = logging.getLogger(__name__)

# A richer calendar source (another integration registers itself here): (start, end) -> event dicts
# in the shape of calendar.get_events plus `calendar` (name) and an optional `url`.
CalendarSource = Callable[[dt.datetime, dt.datetime], Awaitable[list[dict[str, Any]]]]
CALENDAR_SOURCE = HassKey[CalendarSource](f"{DOMAIN}_calendar_source")


@dataclass(frozen=True)
class EveningPlan:
    """What another integration offers the evening routine (it fills EVENING_PLAN)."""

    items: Callable[[], list[str]]  # short lines for the evening overview
    # name of a calendar the extension writes to itself: its events are never an appointment
    assistant_calendar: str = ""


EVENING_PLAN = HassKey[EveningPlan](f"{DOMAIN}_evening_plan")

# colours of the calendars without a colour of their own, by position
PALETTE = (
    "#4f9dff",
    "#ff7a59",
    "#5bd38a",
    "#c58bff",
    "#ffcf4a",
    "#ff6fa8",
    "#3fd0d0",
    "#a3b18a",
)

# One row per calendar in the option `calendar_list`; a calendar without a row is shown with an
# automatic colour. The flags are negative so that a switch that was never touched means "as usual".
ROW_FLAGS = ("hidden", "skip_good_night", "read_only", "default")


def _names_a_calendar(row: dict[str, Any]) -> dict[str, Any]:
    if "entity" not in row and "name" not in row:
        raise vol.Invalid("a row needs a calendar entity or a name")
    return row


CALENDAR_ROW = vol.All(
    vol.Schema(
        {
            vol.Optional("entity"): vol.All(str, vol.Match(r"^calendar\.[a-z0-9_]+$")),
            vol.Optional("name"): vol.All(str, vol.Length(min=1)),  # in the richer calendar source
            vol.Optional("color"): vol.All(
                [vol.All(int, vol.Range(min=0, max=255))], vol.Length(3, 3)
            ),
            **{vol.Optional(flag): bool for flag in ROW_FLAGS},
        }
    ),
    _names_a_calendar,
)


def _location(raw: Any) -> str:
    text = str(raw or "").replace("\n", ", ")
    return text.strip()[:150]


def hex_color(rgb: list[int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(int(c) for c in rgb))


def calendar_rows(options: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [row for row in options.get(CONF_CALENDAR_LIST) or [] if isinstance(row, dict)]


def _source_name(hass: HomeAssistant, row: Mapping[str, Any]) -> str:
    """The calendar's name in the richer source: the row's, else Home Assistant's name for it."""
    if name := row.get("name"):
        return str(name)
    state = hass.states.get(row.get("entity", ""))
    return state.name if state else ""


def source_names(entry: ConfigEntry) -> list[str]:
    """The calendars the richer source searches, in order; no names = all of them."""
    return [str(row["name"]) for row in calendar_rows(entry.options) if row.get("name")]


def default_calendar_name(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """The calendar that new events go to ("" = none chosen)."""
    return next(
        (_source_name(hass, r) for r in calendar_rows(entry.options) if r.get("default")), ""
    )


def read_only_names(hass: HomeAssistant, entry: ConfigEntry) -> set[str]:
    """Calendars the assistant never changes."""
    names = (_source_name(hass, r) for r in calendar_rows(entry.options) if r.get("read_only"))
    return {name for name in names if name}


def good_night_ignored(entry: ConfigEntry) -> list[str]:
    """Calendar entities that the good-night routine leaves out."""
    return [
        r["entity"]
        for r in calendar_rows(entry.options)
        if r.get("skip_good_night") and r.get("entity")
    ]


def calendars_from_entry(hass: HomeAssistant, entry: ConfigEntry) -> list[dict[str, str]]:
    """Calendars to show as {entity, color}: every calendar entity of Home Assistant that is not
    hidden. Order: the listed calendars first (their order), then the rest by entity id.
    Colour: the row's, else the palette colour of the position."""
    rows = [r for r in calendar_rows(entry.options) if r.get("entity")]
    hidden = {r["entity"] for r in rows if r.get("hidden")}
    present = {s.entity_id for s in hass.states.async_all("calendar")} - hidden
    chosen = {r["entity"]: hex_color(r["color"]) if r.get("color") else None for r in rows}
    order = [e for e in chosen if e in present] + sorted(present - chosen.keys())
    return [
        {"entity": e, "color": chosen.get(e) or PALETTE[i % len(PALETTE)]}
        for i, e in enumerate(order)
    ]


async def fetch_events(
    hass: HomeAssistant, start: dt.datetime, end: dt.datetime, entity_ids: list[str]
) -> list[dict[str, Any]]:
    """Events between `start` and `end` from the registered richer source, else from the calendar
    entities `entity_ids`. Raises when the source fails."""
    source = hass.data.get(CALENDAR_SOURCE)
    if source is not None:
        return await source(start, end)
    return await ha_events(hass, entity_ids, start, end) or []


async def ha_events(
    hass: HomeAssistant, entity_ids: list[str], start: dt.datetime, end: dt.datetime
) -> list[dict[str, Any]] | None:
    """Events of the calendar entities (HA's calendar.get_events), each with its calendar entity
    as `entity` and its name as `calendar`. None when HA returns no response at all; raises
    HomeAssistantError when the call fails."""
    if not entity_ids:
        return []
    response: Any = await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": entity_ids,
            "start_date_time": start.isoformat(),
            "end_date_time": end.isoformat(),
        },
        blocking=True,
        return_response=True,
    )
    if not response:
        return None
    names = {e: (s.name if (s := hass.states.get(e)) else e) for e in entity_ids}
    return [
        {**event, "entity": entity, "calendar": names[entity]}
        for entity in entity_ids
        for event in (response.get(entity) or {}).get("events", [])
    ]


def build_events(
    events: list[dict[str, Any]], colors: dict[str, str], max_events: int
) -> list[dict[str, Any]]:
    out = [
        {
            "start": str(event.get("start")),
            "end": str(event.get("end")),
            "title": (event.get("summary") or "")[:120],
            "location": _location(event.get("location")),
            "color": colors.get(event["entity"]),
        }
        for event in events
    ]
    return sorted(out, key=lambda e: str(e["start"]))[:max_events]


class CalendarSensor(DataNode):
    every_minutes = 15
    _attr_icon = "mdi:calendar-month"
    _attr_unique_id = "data_calendar"
    _attr_translation_key = "calendar"

    def __init__(self, entry: ConfigEntry, days: int, max_events: int) -> None:
        super().__init__()
        self.entity_id = f"sensor.{DOMAIN}_calendar"
        self._entry = entry
        self._days, self._max = days, max_events
        self._events: list[dict[str, Any]] = []
        self._attr_native_value: Any = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            self.hass.bus.async_listen(
                EVENT_STATE_CHANGED, self._calendar_set_changed, self._calendar_added_or_removed
            )
        )

    @staticmethod
    @callback
    def _calendar_added_or_removed(data: EventStateChangedData) -> bool:
        return data["entity_id"].startswith("calendar.") and (
            data["old_state"] is None or data["new_state"] is None
        )

    @callback
    def _calendar_set_changed(self, _event: Event[EventStateChangedData]) -> None:
        self.hass.async_create_task(self.async_refresh())

    async def async_restore(self, last: Any) -> None:
        self._events = [e for e in last.attributes.get("events") or [] if isinstance(e, dict)]
        self._attr_native_value = dt_util.parse_datetime(last.state)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        colors = {}
        for calendar in calendars_from_entry(self.hass, self._entry):
            if state := self.hass.states.get(calendar["entity"]):
                colors[state.name] = calendar["color"]
        return {"days": self._days, "colors": colors, "events": self._events}

    async def async_update_data(self) -> None:
        start = dt_util.start_of_local_day()
        calendars = calendars_from_entry(self.hass, self._entry)
        entities = [c["entity"] for c in calendars]
        if not entities:
            self._events, self._attr_native_value = [], dt_util.now()
            self.async_write_ha_state()
            return
        try:
            events = await ha_events(
                self.hass, entities, start, start + dt.timedelta(days=self._days)
            )
        except HomeAssistantError as err:
            _LOGGER.debug("calendar.get_events failed: %s", err)
            return
        if events is None:  # no response: the old events stay
            return
        colors = {c["entity"]: c["color"] for c in calendars}
        self._events = build_events(events, colors, self._max)
        self._attr_native_value = dt_util.now()
        self.async_write_ha_state()
