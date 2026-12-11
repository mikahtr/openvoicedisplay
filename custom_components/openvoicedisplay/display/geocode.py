"""Geocoding for the visual card (map pattern): one client for all displays.

Nominatim usage policy: at most one request per second for the whole application, a real
User-Agent, results cached, switchable off / to an own instance without an update (options of
the main entry)."""

import asyncio
import time
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util.hass_dict import HassKey

from .. import settings
from ..const import CONF_GEOCODER_URL, CONF_GEOCODING, DOMAIN, USER_AGENT
from ..store import PersistentLru
from .in_flight import InFlight

INTERVAL = 1.1  # seconds between two requests (policy: max. 1/s)
MISS_RETRY = 7 * 86400  # a name that was not found is asked again after a week
SAVE_DELAY = 10
MAX_PENDING = 5  # different names waiting for their turn
MAX_CACHE = 1000  # entries; the least recently used ones go first

type Place = dict[str, Any]  # {lat, lon, bb: [south, north, west, east] | None}


class Geocoder:
    def __init__(self, hass: HomeAssistant, version: str) -> None:
        self.hass = hass
        self.user_agent = USER_AGENT.format(version=version)
        self._cache = PersistentLru(hass, f"{DOMAIN}.geocode", MAX_CACHE, SAVE_DELAY)
        self._lock = asyncio.Lock()
        self._last = 0.0
        self._inflight: InFlight[Place | None] = InFlight()

    def settings(self) -> tuple[bool, str]:
        """(enabled, base url) from the main entry; defaults without one."""
        options = settings.main_options(self.hass)
        url = settings.get(self.hass, options, CONF_GEOCODER_URL)
        return bool(settings.get(self.hass, options, CONF_GEOCODING)), url.rstrip("/")

    async def lookup(self, query: str, language: str) -> Place | None:
        """Place of `query`, None when unknown or geocoding is off. Raises on HTTP errors and
        `Busy` when MAX_PENDING different names wait already."""
        enabled, url = self.settings()
        if not enabled:
            return None
        await self._cache.load()
        key = f"{url}|{language}|{query.strip().lower()}"
        if (hit := self._cached(key)) is not None:
            return hit or None
        return await self._inflight.run(
            key, lambda: self._fetch(key, url, query, language), MAX_PENDING
        )

    async def _fetch(self, key: str, url: str, query: str, language: str) -> Place | None:
        async with self._lock:  # one request at a time, spaced by INTERVAL
            wait = self._last + INTERVAL - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                found = await self._request(url, query, language)
            finally:
                self._last = time.monotonic()
        place = _place(found[0]) if found else None
        self._cache.put(key, place or {"miss": time.time()})
        return place

    def _cached(self, key: str) -> Place | None:
        """Cached place, {} for a recent miss, None when not cached (or the miss is old); a hit
        moves to the end (least recently used first out)."""
        hit = self._cache.get(key)
        if hit is None:
            return None
        if "miss" in hit and time.time() - hit["miss"] >= MISS_RETRY:
            self._cache.pop(key)
            return None
        return {} if "miss" in hit else hit

    async def _request(self, url: str, query: str, language: str) -> list[dict[str, Any]]:
        async with async_get_clientsession(self.hass).get(
            f"{url}/search",
            params={"q": query, "format": "json", "limit": "1", "accept-language": language},
            headers={"User-Agent": self.user_agent},
            timeout=aiohttp.ClientTimeout(total=10),
        ) as response:
            response.raise_for_status()
            result = await response.json(content_type=None)
        return result if isinstance(result, list) else []


def _place(item: dict[str, Any]) -> Place:
    bb = item.get("boundingbox")
    return {
        "lat": float(item["lat"]),
        "lon": float(item["lon"]),
        "bb": [float(v) for v in bb] if isinstance(bb, list) and len(bb) == 4 else None,
    }


GEOCODER: HassKey[Geocoder] = HassKey(f"{DOMAIN}_geocoder")
