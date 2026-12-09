"""Persistent dicts: one with a lock that saves a mutation only if it changed the data, one cache
with a size limit."""

import asyncio
import copy
import json
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import STORAGE_DIR, Store

from .const import DOMAIN

type Migrations = dict[int, Callable[[dict[str, Any]], dict[str, Any]]]


class VersionedStore(Store[dict[str, Any]]):
    """A `Store` that upgrades old files. `migrations[n]` turns the data of version n into the
    data of version n + 1; add one entry whenever a store's `version` is raised."""

    def __init__(
        self,
        hass: HomeAssistant,
        version: int,
        key: str,
        migrations: Migrations | None = None,
    ) -> None:
        super().__init__(hass, version, key)
        self._migrations = migrations or {}

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: dict[str, Any]
    ) -> dict[str, Any]:
        data = old_data
        for step in range(old_major_version, self.version):
            data = self._migrations[step](data)
        return data


class PersistentLru:
    """A cache that is loaded from storage once and saved with a delay; the least recently used
    entries go first when it is full."""

    def __init__(self, hass: HomeAssistant, key: str, max_items: int, delay: float) -> None:
        self._store = VersionedStore(hass, 1, key)
        self._max = max_items
        self._delay = delay
        self._items: dict[str, Any] | None = None

    async def load(self) -> None:
        if self._items is None:
            self._items = await self._store.async_load() or {}

    def get(self, key: str) -> Any | None:
        """The entry, which then counts as most recently used; call `load` first."""
        assert self._items is not None
        hit = self._items.pop(key, None)
        if hit is not None:
            self._items[key] = hit
        return hit

    def pop(self, key: str) -> None:
        assert self._items is not None
        self._items.pop(key, None)

    def put(self, key: str, value: Any) -> None:
        assert self._items is not None
        self._items.pop(key, None)
        self._items[key] = value
        while len(self._items) > self._max:
            del self._items[next(iter(self._items))]
        self._store.async_delay_save(lambda: self._items or {}, self._delay)


class LockedStore:
    def __init__(
        self,
        hass: HomeAssistant,
        version: int,
        key: str,
        default: dict[str, Any],
        migrations: Migrations | None = None,
    ) -> None:
        self._store = VersionedStore(hass, version, key, migrations)
        self._default = default
        self.data: dict[str, Any] = copy.deepcopy(default)
        self.lock = asyncio.Lock()

    async def load(self) -> None:
        """Stored data over the defaults (keys added later get their default)."""
        stored = await self._store.async_load() or {}
        self.data = {**copy.deepcopy(self._default), **stored}

    @asynccontextmanager
    async def locked(self) -> AsyncIterator[dict[str, Any]]:
        """The data for a mutation; saved at once if it changed."""
        async with self.lock:
            before = json.dumps(self.data, sort_keys=True)
            yield self.data
            if json.dumps(self.data, sort_keys=True) != before:
                await self._store.async_save(self.data)


def stored_keys(hass: HomeAssistant) -> list[str]:
    """Keys of all stores on disk (blocking)."""
    folder = hass.config.path(STORAGE_DIR)
    return os.listdir(folder) if os.path.isdir(folder) else []


async def async_remove_stores(hass: HomeAssistant, keep: Callable[[str], bool]) -> None:
    """Delete this integration's stores except those `keep` claims."""
    for key in await hass.async_add_executor_job(stored_keys, hass):
        if key.startswith(f"{DOMAIN}.") and not keep(key):
            await VersionedStore(hass, 1, key).async_remove()
