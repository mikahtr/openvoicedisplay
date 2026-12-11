"""Timer data and time resolution. Structured input only, no language parsing."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from homeassistant.util import dt as dt_util


class Kind(StrEnum):
    TIMER = "timer"
    ALARM = "alarm"
    REMINDER = "reminder"


class Status(StrEnum):
    RUNNING = "running"
    RINGING = "ringing"
    SNOOZED = "snoozed"
    PENDING = "pending"  # reminder fired, not confirmed yet; dropped a day after firing


_DATES = ("created", "expires", "original_expires")


@dataclass
class Timer:
    """One timer, alarm or reminder of one device."""

    id: str
    device_id: str
    kind: Kind
    name: str
    created: datetime
    expires: datetime
    original_expires: datetime
    status: Status = Status.RUNNING
    announced: datetime | None = None  # pending reminder: last spoken announcement
    mentioned: bool = False  # pending reminder: already mentioned by the assistant
    drop_at: datetime | None = None  # pending reminder: dropped then instead of a day after firing
    origin: str = ""  # "ha": a finished Home Assistant timer that OpenVoiceDisplay rings

    def remaining(self, now: datetime) -> int:
        return max(0, round((self.expires - now).total_seconds()))

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "device_id": self.device_id,
            "kind": self.kind.value,
            "name": self.name,
            "status": self.status.value,
            **{key: getattr(self, key).isoformat() for key in _DATES},
        }
        if self.announced is not None:
            data["announced"] = self.announced.isoformat()
        if self.mentioned:
            data["mentioned"] = True
        if self.drop_at is not None:
            data["drop_at"] = self.drop_at.isoformat()
        if self.origin:
            data["origin"] = self.origin
        if now is not None:
            data["remaining"] = self.remaining(now)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Timer:
        dates = {key: dt_util.parse_datetime(data[key]) for key in _DATES}
        if None in dates.values():
            raise ValueError("invalid date")
        announced = data.get("announced")
        drop_at = data.get("drop_at")
        return cls(
            id=data["id"],
            device_id=data["device_id"],
            kind=Kind(data["kind"]),
            name=data["name"],
            status=Status(data["status"]),
            announced=dt_util.parse_datetime(announced) if announced else None,
            mentioned=bool(data.get("mentioned")),
            drop_at=dt_util.parse_datetime(drop_at) if drop_at else None,
            origin=str(data.get("origin") or ""),
            **dates,  # type: ignore[arg-type]
        )


def resolve_at(value: str, now: datetime) -> datetime:
    """Absolute ISO datetime, or "HH:MM[:SS]" = its next occurrence in local time. Returns UTC."""
    if (clock := dt_util.parse_time(value)) is not None:
        local = dt_util.as_local(now)
        target = local.replace(
            hour=clock.hour, minute=clock.minute, second=clock.second, microsecond=0
        )
        if target <= local:
            # add a day on the wall clock so 07:00 stays 07:00 across DST changes
            target = (target.replace(tzinfo=None) + timedelta(days=1)).replace(tzinfo=local.tzinfo)
        return dt_util.as_utc(target)
    if (moment := dt_util.parse_datetime(value)) is not None:
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=dt_util.get_default_time_zone())
        if moment <= now:
            raise ValueError(f"Time is in the past: {value!r}")
        return dt_util.as_utc(moment)
    raise ValueError(f"Not a time or datetime: {value!r}")
