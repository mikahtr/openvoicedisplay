"""Home Assistant adapter of the calendar port: writes to the calendar entities of Home Assistant.

Which calendar a new event goes to comes from the rows of `calendar_list` (flags `default`,
`read_only`); a calendar that cannot create, change or delete events is read-only for that action.
Undo remembers the last write only."""

import datetime as dt
from collections.abc import Awaitable, Callable
from dataclasses import replace
from functools import partial
from typing import Any

from homeassistant.components.calendar import (
    DATA_COMPONENT,
    CalendarEntity,
    CalendarEntityFeature,
)
from homeassistant.components.calendar import CalendarEvent as HaEvent
from homeassistant.components.calendar.helper import get_datetime_local
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from ..texts import text
from ..timeutil import CalendarError, tz
from .calendar import calendar_rows, calendars_from_entry
from .calendar_port import CalendarEvent, EventFields

Revert = Callable[[], Awaitable[None]]


def _fields(event: HaEvent) -> dict[str, Any]:
    """The event as the entity methods take it."""
    fields: dict[str, Any] = {"summary": event.summary, "dtstart": event.start, "dtend": event.end}
    if event.description is not None:
        fields["description"] = event.description
    if event.location is not None:
        fields["location"] = event.location
    return fields


def _create_fields(f: EventFields) -> dict[str, Any]:
    fields: dict[str, Any] = {"summary": f.title, "dtstart": f.start, "dtend": f.end}
    if f.notes:
        fields["description"] = f.notes
    if f.location:
        fields["location"] = f.location
    return fields


class HaCalendar:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._last: tuple[str, Revert] | None = None

    # ---------- calendars ----------
    def _calendars(self) -> list[tuple[str, CalendarEntity]]:
        """(name, entity) of the shown calendars."""
        component = self._hass.data.get(DATA_COMPONENT)
        found = []
        for calendar in calendars_from_entry(self._hass, self._entry):
            entity = component.get_entity(calendar["entity"]) if component else None
            if entity is not None and (state := self._hass.states.get(calendar["entity"])):
                found.append((state.name, entity))
        return found

    def _flagged(self, flag: str) -> list[str]:
        return [
            r["entity"]
            for r in calendar_rows(self._entry.options)
            if r.get(flag) and r.get("entity")
        ]

    def _target(self, name: str | None) -> tuple[str, CalendarEntity]:
        """Where a new event goes: the calendar called `name`, else the default one, else the
        first one that is not read-only."""
        read_only = self._flagged("read_only")
        writable = [
            (n, e)
            for n, e in self._calendars()
            if e.entity_id not in read_only and _can(e, CalendarEntityFeature.CREATE_EVENT)
        ]
        default = next((c for c in writable if c[1].entity_id in self._flagged("default")), None)
        wanted = next((c for c in writable if c[0].lower() == (name or "").lower()), None)
        if target := wanted or default or next(iter(writable), None):
            return target
        raise CalendarError(text(self._hass.config.language, "calendar.no_writable"))

    def _handle(
        self, event: CalendarEvent, feature: CalendarEntityFeature
    ) -> tuple[CalendarEntity, HaEvent, str]:
        """Entity, Home Assistant's event and its uid, if the calendar allows the action."""
        entity_id, ha_event = event.ref
        entity = self._hass.data[DATA_COMPONENT].get_entity(entity_id)
        if entity is None or not _can(entity, feature) or ha_event.uid is None:
            raise CalendarError(
                text(self._hass.config.language, "calendar.read_only", calendar=event.calendar)
            )
        return entity, ha_event, ha_event.uid

    # ---------- port ----------
    async def events(
        self, first: dt.date, last: dt.date, writable_only: bool = False
    ) -> list[CalendarEvent]:
        start = dt.datetime.combine(first, dt.time(0), tz())
        end = dt.datetime.combine(last + dt.timedelta(days=1), dt.time(0), tz())
        read_only = self._flagged("read_only") if writable_only else []
        found = [
            _event(name, entity.entity_id, e)
            for name, entity in self._calendars()
            if entity.entity_id not in read_only
            for e in await entity.async_get_events(self._hass, start, end)
        ]
        return sorted(found, key=lambda e: (e.start, not e.all_day))

    async def add(
        self, calendar: str | None, fields: EventFields, description: str
    ) -> CalendarEvent:
        name, entity = self._target(calendar)
        created = _create_fields(fields)
        await entity.async_create_event(**created)
        self._last = None
        if uid := await self._uid_of(entity, created):
            self._last = (description, partial(entity.async_delete_event, uid))
        return CalendarEvent(
            title=fields.title or "",
            start=_local(created["dtstart"]),
            end=_local(created["dtend"]),
            all_day=not isinstance(created["dtstart"], dt.datetime),
            calendar=name,
            location=fields.location or "",
        )

    async def _uid_of(self, entity: CalendarEntity, created: dict[str, Any]) -> str | None:
        """The entity does not say which event it created: look for it."""
        start = _local(created["dtstart"])
        end = _local(created["dtend"])
        events = await entity.async_get_events(self._hass, start, end)
        return next(
            (
                e.uid
                for e in events
                if e.uid and e.summary == created["summary"] and e.start_datetime_local == start
            ),
            None,
        )

    async def change(
        self, event: CalendarEvent, fields: EventFields, description: str
    ) -> CalendarEvent:
        entity, old, uid = self._handle(event, CalendarEntityFeature.UPDATE_EVENT)
        changes: dict[str, Any] = {
            key: value
            for key, value in (
                ("summary", fields.title),
                ("description", fields.notes),
                ("location", fields.location),
            )
            if value
        }
        if fields.start and fields.end:
            changes |= {"start": fields.start, "end": fields.end}
        new = replace(old, **changes)
        await entity.async_update_event(uid, _fields(new), old.recurrence_id)
        self._last = (
            description,
            partial(entity.async_update_event, uid, _fields(old), old.recurrence_id),
        )
        return _event(event.calendar, entity.entity_id, new)

    async def delete(self, event: CalendarEvent, description: str) -> None:
        entity, old, uid = self._handle(event, CalendarEntityFeature.DELETE_EVENT)
        await entity.async_delete_event(uid, old.recurrence_id)
        self._last = (description, partial(entity.async_create_event, **_fields(old)))

    async def undo(self, backup_id: str | None, language: str | None) -> str:
        language = language or self._hass.config.language
        if backup_id:  # only the last write is remembered, it has no id
            raise CalendarError(text(language, "calendar.nothing_to_undo_id", id=backup_id))
        if self._last is None:
            raise CalendarError(text(language, "calendar.nothing_to_undo"))
        description, revert = self._last
        await revert()
        self._last = None
        return text(language, "calendar.undone", description=description)


def _can(entity: CalendarEntity, feature: CalendarEntityFeature) -> bool:
    return bool((entity.supported_features or 0) & feature)


def _local(value: dt.date | dt.datetime) -> dt.datetime:
    return get_datetime_local(value)


def _event(calendar: str, entity_id: str, event: HaEvent) -> CalendarEvent:
    return CalendarEvent(
        title=event.summary,
        start=event.start_datetime_local,
        end=event.end_datetime_local,
        all_day=event.all_day,
        calendar=calendar,
        location=(event.location or "").split("\n")[0].strip(),
        series=bool(event.rrule or event.recurrence_id),
        ref=(entity_id, event),
    )
