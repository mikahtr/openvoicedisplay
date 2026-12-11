"""A sentence trigger that exists only while it is wanted.

Sentence triggers hear every satellite and take the sentence away from the pipeline's agent. So
OpenVoiceDisplay registers one only for the time its sentence makes sense (something rings, a
reminder
waits for "ok") and removes it a little after that, so a late answer still works. The rest of
the time Home Assistant behaves as if OpenVoiceDisplay had no such trigger.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)
LINGER = timedelta(seconds=5)  # how long the trigger stays after it is no longer wanted (default)
TICK = timedelta(seconds=5)  # how often an open window checks whether it is still wanted


class TriggerWindow:
    def __init__(
        self,
        hass: HomeAssistant,
        register: Callable[[], Awaitable[CALLBACK_TYPE | None]],
        wanted: Callable[[], bool],
        linger: timedelta = LINGER,
    ) -> None:
        self._hass = hass
        self._linger = linger
        self._register = register
        self._wanted = wanted
        self._unregister: CALLBACK_TYPE | None = None
        self._opening = False
        self._tick: CALLBACK_TYPE | None = None
        self._last_wanted = dt_util.utcnow()

    @property
    def open(self) -> bool:
        return self._unregister is not None

    @callback
    def check(self) -> None:
        """Call whenever what makes the trigger wanted may have changed."""
        if self._wanted():
            self._last_wanted = dt_util.utcnow()
            if self._unregister is None and not self._opening:
                self._opening = True
                self._hass.async_create_task(self._open(), "trigger window")

    async def _open(self) -> None:
        try:
            self._unregister = await self._register()
        except Exception:
            _LOGGER.exception("The trigger could not be registered")
        finally:
            self._opening = False
        if self._unregister is not None:
            self._tick = async_track_time_interval(self._hass, self._on_tick, TICK)

    @callback
    def _on_tick(self, now: datetime) -> None:
        if self._wanted():
            self._last_wanted = now
        elif now - self._last_wanted >= self._linger:
            self.close()

    @callback
    def close(self) -> None:
        if self._tick:
            self._tick()
            self._tick = None
        if self._unregister:
            self._unregister()
            self._unregister = None
