"""Geocoding websocket for the visual card: Nominatim policy, cache, switch."""

import asyncio
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.openvoicedisplay.const import (
    ASSISTANT_ID,
    CONF_GEOCODER_URL,
    CONF_GEOCODING,
    DEFAULT_GEOCODER_URL,
    DOMAIN,
    NAME,
    PROJECT_URL,
)
from custom_components.openvoicedisplay.display import geocode
from custom_components.openvoicedisplay.display.in_flight import Busy

SEARCH = f"{DEFAULT_GEOCODER_URL}/search"
MUNICH = {
    "lat": "48.1374",
    "lon": "11.5755",
    "boundingbox": ["48.0", "48.3", "11.3", "11.8"],
    "display_name": "München",  # german-ok
}


@pytest.fixture
async def ws(hass, hass_ws_client, paired_display):
    assert await async_setup_component(hass, DOMAIN, {})
    client = await hass_ws_client(hass)

    async def ask(query: str, browser_id: str = "dev-1", **extra):
        await client.send_json_auto_id(
            {"type": f"{DOMAIN}/geocode", "browser_id": browser_id, "query": query, **extra}
        )
        return await client.receive_json()

    return ask


@pytest.fixture
def sleeps():
    """Recorded waits of the rate limit (not really slept)."""
    waited: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waited.append(seconds)

    with patch.object(geocode.asyncio, "sleep", fake_sleep):
        yield waited


async def test_found_place_and_request(hass, ws, aioclient_mock, sleeps) -> None:
    aioclient_mock.get(SEARCH, params={"q": "München"}, json=[MUNICH])  # german-ok
    msg = await ws("München", language="de")  # german-ok
    assert msg["success"]
    assert msg["result"] == {"lat": 48.1374, "lon": 11.5755, "bb": [48.0, 48.3, 11.3, 11.8]}
    _, url, _, headers = aioclient_mock.mock_calls[0]
    assert url.query["format"] == "json"
    assert url.query["limit"] == "1"
    assert url.query["accept-language"] == "de"
    version = hass.data[f"{DOMAIN}_version"]
    assert headers["User-Agent"] == f"{NAME}/{version} (+{PROJECT_URL})"


async def test_cached(hass, ws, aioclient_mock, sleeps) -> None:
    aioclient_mock.get(SEARCH, json=[MUNICH])
    assert (await ws("München"))["result"]["lat"] == 48.1374  # german-ok
    assert (await ws(" münchen "))["result"]["lat"] == 48.1374  # german-ok
    assert aioclient_mock.call_count == 1
    assert aioclient_mock.mock_calls[0][1].query["accept-language"] == hass.config.language


async def test_cache_is_persistent(hass, ws, aioclient_mock, sleeps, hass_storage) -> None:
    aioclient_mock.get(SEARCH, json=[MUNICH])
    await ws("München")  # german-ok
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=geocode.SAVE_DELAY + 1))
    await hass.async_block_till_done()
    stored = hass_storage[f"{DOMAIN}.geocode"]["data"]
    assert next(iter(stored.values()))["lon"] == 11.5755


async def test_not_found_is_none_and_cached(hass, ws, aioclient_mock, sleeps) -> None:
    aioclient_mock.get(SEARCH, json=[])
    msg = await ws("Nirgendwo")
    assert msg["success"] and msg["result"] is None
    assert (await ws("Nirgendwo"))["result"] is None
    assert aioclient_mock.call_count == 1


async def test_not_found_is_asked_again_after_a_week(hass, ws, aioclient_mock, sleeps) -> None:
    aioclient_mock.get(SEARCH, json=[])
    await ws("Nirgendwo")
    with patch.object(geocode.time, "time", return_value=geocode.time.time() + 8 * 86400):
        await ws("Nirgendwo")
    assert aioclient_mock.call_count == 2


async def test_one_request_per_second(hass, ws, aioclient_mock, sleeps) -> None:
    aioclient_mock.get(SEARCH, json=[MUNICH])
    await ws("a")
    await ws("b")
    assert aioclient_mock.call_count == 2
    assert len(sleeps) == 1
    assert 1.0 <= sleeps[0] <= geocode.INTERVAL


async def test_http_error_is_an_error_and_not_cached(
    hass, ws, aioclient_mock, sleeps, caplog
) -> None:
    aioclient_mock.get(SEARCH, status=503)
    msg = await ws("München")  # german-ok
    assert not msg["success"]
    assert msg["error"]["code"] == "geocode_failed"
    assert "503" not in msg["error"]["message"]  # no internals back to the browser
    log = "\n".join(r.getMessage() + str(r.exc_info) for r in caplog.records)
    assert "Geocoding failed" in log and "503" in log
    assert "München" not in log and "nominatim" not in log.lower()  # german-ok
    aioclient_mock.clear_requests()
    aioclient_mock.get(SEARCH, json=[MUNICH])
    assert (await ws("München"))["result"]["lat"] == 48.1374  # german-ok


async def test_switched_off_and_own_server(hass, ws, aioclient_mock, sleeps) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=ASSISTANT_ID, options={CONF_GEOCODING: False})
    entry.add_to_hass(hass)
    assert (await ws("München"))["result"] is None  # german-ok
    assert aioclient_mock.call_count == 0
    hass.config_entries.async_update_entry(
        entry, options={CONF_GEOCODING: True, CONF_GEOCODER_URL: "http://nominatim.lan/"}
    )
    aioclient_mock.get("http://nominatim.lan/search", json=[MUNICH])
    assert (await ws("München"))["result"]["lat"] == 48.1374  # german-ok
    assert str(aioclient_mock.mock_calls[0][1]).startswith("http://nominatim.lan/search?")


@pytest.mark.parametrize("language", ["de", "en-GB", "fil", "pt-br"])
async def test_valid_languages(hass, ws, aioclient_mock, sleeps, language) -> None:
    aioclient_mock.get(SEARCH, json=[])
    assert (await ws("x", language=language))["success"]


@pytest.mark.parametrize("language", ["", "d", "deutsch", "de-", "de_DE", "de-DE-x", "../x"])
async def test_invalid_language_is_refused(hass, ws, aioclient_mock, sleeps, language) -> None:
    aioclient_mock.get(SEARCH, json=[])
    msg = await ws("x", language=language)
    assert not msg["success"]
    assert aioclient_mock.call_count == 0


async def test_concurrent_lookups_ask_once(hass) -> None:
    """The second caller waited for the lock: it finds the first one's result in the cache."""
    g = geocode.Geocoder(hass, "1")
    gate = asyncio.Event()
    calls = []

    async def request(url, query, language):
        calls.append(query)
        await gate.wait()
        return [MUNICH]

    with patch.object(g, "_request", request):
        both = asyncio.gather(g.lookup("München", "de"), g.lookup(" münchen", "de"))  # german-ok
        while not calls:
            await asyncio.sleep(0)
        for _ in range(5):  # the second caller reaches the lock
            await asyncio.sleep(0)
        gate.set()
        a, b = await both
    assert a == b and a is not None
    assert calls == ["München"]  # german-ok


async def test_cache_is_capped_least_recently_used_out(hass, aioclient_mock, sleeps) -> None:
    aioclient_mock.get(SEARCH, json=[MUNICH])
    with patch.object(geocode, "MAX_CACHE", 3):
        g = geocode.Geocoder(hass, "1")
    for name in ("a", "b", "c", "a", "d"):
        await g.lookup(name, "de")
    assert aioclient_mock.call_count == 4
    assert g._cache._items is not None
    assert [k.rsplit("|", 1)[1] for k in g._cache._items] == ["c", "a", "d"]


async def test_unpaired_browser_is_refused(hass, ws, aioclient_mock, sleeps) -> None:
    msg = await ws("x", browser_id="stranger")
    assert not msg["success"] and msg["error"]["code"] == "unknown_browser"
    assert aioclient_mock.call_count == 0


async def test_identical_lookups_share_one_request(hass) -> None:
    g = geocode.Geocoder(hass, "1")
    gate = asyncio.Event()
    calls = []

    async def request(url, query, language):
        calls.append(query)
        await gate.wait()
        return [MUNICH]

    with patch.object(g, "_request", request):
        both = asyncio.gather(*(g.lookup("Munich", "en") for _ in range(4)))
        while not calls:
            await asyncio.sleep(0)
        gate.set()
        results = await both
    assert calls == ["Munich"] and all(r == results[0] for r in results)


async def test_pending_lookups_are_capped(hass) -> None:
    g = geocode.Geocoder(hass, "1")
    gate = asyncio.Event()

    async def request(url, query, language):
        await gate.wait()
        return [MUNICH]

    with patch.object(g, "_request", request):
        waiting = [
            asyncio.ensure_future(g.lookup(f"place {n}", "en")) for n in range(geocode.MAX_PENDING)
        ]
        for _ in range(5):
            await asyncio.sleep(0)
        with pytest.raises(Busy):
            await g.lookup("one too many", "en")
        gate.set()
        await asyncio.gather(*waiting)
