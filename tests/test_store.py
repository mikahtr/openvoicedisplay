"""LockedStore: defaults, save only on change, one writer at a time."""

import asyncio

import pytest

from custom_components.openvoicedisplay.store import LockedStore, VersionedStore

KEY = "openvoicedisplay.test_store"


async def test_defaults_and_stored_values_are_merged(hass, hass_storage) -> None:
    hass_storage[KEY] = {"version": 1, "data": {"a": 5}}
    store = LockedStore(hass, 1, KEY, {"a": 0, "b": []})
    await store.load()
    assert store.data == {"a": 5, "b": []}


async def test_saves_only_when_changed(hass, hass_storage) -> None:
    store = LockedStore(hass, 1, KEY, {"a": 0})
    await store.load()
    async with store.locked() as d:
        assert d["a"] == 0
    assert KEY not in hass_storage
    async with store.locked() as d:
        d["a"] = 1
    assert hass_storage[KEY]["data"] == {"a": 1}


async def test_mutations_are_serialised(hass) -> None:
    store = LockedStore(hass, 1, KEY, {"n": 0})
    await store.load()

    async def bump() -> None:
        async with store.locked() as d:
            n = d["n"]
            await asyncio.sleep(0)
            d["n"] = n + 1

    await asyncio.gather(bump(), bump(), bump())
    assert store.data["n"] == 3


async def test_default_is_not_shared_between_stores(hass) -> None:
    default = {"items": []}
    one, two = LockedStore(hass, 1, KEY, default), LockedStore(hass, 1, KEY + "2", default)
    await one.load()
    one.data["items"].append(1)
    assert two.data["items"] == [] and default["items"] == []


async def test_old_version_is_migrated_step_by_step(hass, hass_storage) -> None:
    hass_storage[KEY] = {"version": 1, "data": {"n": 1}}
    migrations = {1: lambda d: {"n": d["n"] + 1}, 2: lambda d: {"n": d["n"] * 10}}
    store = VersionedStore(hass, 3, KEY, migrations)
    assert await store.async_load() == {"n": 20}


async def test_old_version_without_migration_fails_loudly(hass, hass_storage) -> None:
    hass_storage[KEY] = {"version": 1, "data": {}}
    with pytest.raises(KeyError):
        await VersionedStore(hass, 2, KEY).async_load()
