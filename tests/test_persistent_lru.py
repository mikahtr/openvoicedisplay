from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.core import HomeAssistant

from custom_components.openvoicedisplay.store import PersistentLru

KEY = "openvoicedisplay_test_lru"


async def test_least_recently_used_goes_first_and_is_saved(
    hass: HomeAssistant, hass_storage
) -> None:
    cache = PersistentLru(hass, KEY, 3, 0)
    await cache.load()
    for name in ("a", "b", "c"):
        cache.put(name, {"v": name})
    assert cache.get("a") == {"v": "a"}  # a is now the newest
    cache.put("d", {"v": "d"})  # b goes
    assert cache.get("b") is None
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)  # writes the delayed save
    await hass.async_block_till_done()
    assert list(hass_storage[KEY]["data"]) == ["c", "a", "d"]


async def test_loads_what_was_saved_and_pop_forgets(hass: HomeAssistant, hass_storage) -> None:
    hass_storage[KEY] = {"version": 1, "data": {"x": {"v": 1}}}
    cache = PersistentLru(hass, KEY, 3, 0)
    await cache.load()
    assert cache.get("x") == {"v": 1}
    cache.pop("x")
    assert cache.get("x") is None
