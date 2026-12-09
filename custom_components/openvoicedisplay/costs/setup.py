"""Books openvoicedisplay_usage events per day and applies the level: from "save" the optional AI
calls
pause (assistant/util.paused), at "stop" the assistant brake switches to the fallback agent."""

import asyncio
import datetime as dt
import logging
from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .. import settings
from ..ai.pricing import event_usd, warm_up
from ..const import DOMAIN, EVENT_USAGE
from ..listeners import Listeners
from ..store import VersionedStore
from .const import (
    CONF_COST_LIMIT,
    CONF_COST_NOTICE,
    CONF_COST_SAVE,
    CONF_COST_STOP,
    CONF_PRICE_MINUTE,
    CONF_PRICES,
)
from .ledger import Ledger, level_for

_LOGGER = logging.getLogger(__name__)
SAVE_DELAY = 10  # seconds


class Costs:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, brake: Any) -> None:
        self.hass = hass
        self._entry = entry
        self._brake = brake  # assistant.brake.Brake
        self._store = VersionedStore(hass, 1, f"{DOMAIN}.costs")
        self._ledger = Ledger()
        self._lock = asyncio.Lock()
        self._listeners: Listeners[[]] = Listeners()

    def _get(self, key: str) -> Any:
        return settings.get(self.hass, self._entry.options, key)

    async def async_setup(self) -> None:
        self._ledger = Ledger(await self._store.async_load())
        await self.hass.async_add_executor_job(warm_up)
        self._roll()
        self._entry.async_on_unload(self.hass.bus.async_listen(EVENT_USAGE, self._on_usage))
        self._entry.async_on_unload(
            async_track_time_change(self.hass, self._on_midnight, hour=0, minute=0, second=0)
        )
        self._entry.async_on_unload(self._flush)
        self._schedule_brake()

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        return self._listeners.add(listener)

    @property
    def usd(self) -> float:
        return self._ledger.usd

    @property
    def level(self) -> str:
        return self._level_of(self._ledger.usd)

    @property
    def saving(self) -> bool:
        """Level save or stop: optional AI calls pause."""
        return self.level in ("save", "stop")

    def _level_of(self, usd: float) -> str:
        return level_for(
            usd,
            float(self._get(CONF_COST_LIMIT)),
            (
                float(self._get(CONF_COST_NOTICE)),
                float(self._get(CONF_COST_SAVE)),
                float(self._get(CONF_COST_STOP)),
            ),
        )

    def state(self) -> dict[str, Any]:
        """Today's books for the sensor, in US dollars."""
        return {
            "level": self.level,
            "limit": float(self._get(CONF_COST_LIMIT)),
            "sources": {
                name: {
                    "calls": s["calls"],
                    "input_tokens": s["input"],
                    "cached_tokens": s["cached"],
                    "output_tokens": s["output"],
                    "seconds": s["seconds"],
                    "usd": round(s["usd"], 5),
                }
                for name, s in self._ledger.sources.items()
            },
            "unpriced_models": dict(self._ledger.unpriced),
            "history": [
                {"day": h["day"], "usd": round(h["usd"], 4), "level": h["level"]}
                for h in self._ledger.history
            ],
        }

    def _today(self) -> str:
        return dt_util.now().date().isoformat()

    def _roll(self) -> bool:
        return self._ledger.roll(self._today(), self._level_of)

    @callback
    def _on_usage(self, event: Event) -> None:
        data = event.data
        self._roll()
        usd = event_usd(data, self._get(CONF_PRICES), float(self._get(CONF_PRICE_MINUTE)))
        self._ledger.book(
            str(data.get("source") or "agent"), str(data.get("model") or "unknown"), usd, data
        )
        self._changed()

    @callback
    def _on_midnight(self, _now: dt.datetime) -> None:
        if self._roll():
            self._changed()

    def _changed(self) -> None:
        self._store.async_delay_save(self._ledger.as_dict, SAVE_DELAY)
        self._listeners.notify()
        self._schedule_brake()

    @callback
    def _flush(self) -> None:
        self.hass.async_create_task(self._store.async_save(self._ledger.as_dict()))

    def _schedule_brake(self) -> None:
        self._entry.async_create_background_task(
            self.hass, self._sync_brake(), f"{DOMAIN} cost brake"
        )

    async def _sync_brake(self) -> None:
        """Brake on at level stop, off again when it is left; a brake set by hand stays."""
        async with self._lock:
            stop = self.level == "stop"
            ledger = self._ledger
            try:
                if stop and not ledger.braked and not self._brake.active:
                    await self._brake.async_set(True)
                    ledger.braked = True
                elif not stop and ledger.braked:
                    await self._brake.async_set(False)
                    ledger.braked = False
                else:
                    return
            except Exception:
                _LOGGER.exception("Cost brake could not be switched")
                return
            self._store.async_delay_save(ledger.as_dict, SAVE_DELAY)
