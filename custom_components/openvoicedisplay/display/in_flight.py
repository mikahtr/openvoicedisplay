"""Identical requests that run at the same time share one run."""

import asyncio
from collections.abc import Awaitable, Callable, Hashable
from typing import Any

from homeassistant.exceptions import HomeAssistantError


class Busy(HomeAssistantError):
    """Too many different requests are waiting."""


class InFlight[T]:
    def __init__(self) -> None:
        self._runs: dict[Hashable, asyncio.Task[T]] = {}

    async def run(
        self, key: Hashable, start: Callable[[], Awaitable[T]], limit: int | None = None
    ) -> T:
        """Result of `start()`; a caller with the key of a run that is under way waits for that run.
        A new key beyond `limit` runs raises `Busy`."""
        if (task := self._runs.get(key)) is None:
            if limit is not None and len(self._runs) >= limit:
                raise Busy("Too many requests are waiting")
            task = asyncio.ensure_future(start())
            self._runs[key] = task
            task.add_done_callback(lambda done: self._finished(key, done))
        return await asyncio.shield(task)

    def _finished(self, key: Hashable, task: asyncio.Task[Any]) -> None:
        self._runs.pop(key, None)
        if not task.cancelled():
            task.exception()  # fetched, so a run nobody waits for any more is not reported
