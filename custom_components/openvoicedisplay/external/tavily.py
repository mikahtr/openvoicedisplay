"""Tavily search API (used by the web search and the display agent's fresh photos)."""

from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

URL = "https://api.tavily.com/search"
# HA country code -> the name of Tavily's `country` boost (other countries: no boost)
COUNTRIES = {
    "AT": "austria", "AU": "australia", "BE": "belgium", "BG": "bulgaria", "BR": "brazil",
    "CA": "canada", "CH": "switzerland", "CZ": "czech republic", "DE": "germany",
    "DK": "denmark", "EE": "estonia", "ES": "spain", "FI": "finland", "FR": "france",
    "GB": "united kingdom", "GR": "greece", "HR": "croatia", "HU": "hungary", "IE": "ireland",
    "IN": "india", "IS": "iceland", "IT": "italy", "JP": "japan", "LI": "liechtenstein",
    "LT": "lithuania", "LU": "luxembourg", "LV": "latvia", "MT": "malta", "MX": "mexico",
    "NL": "netherlands", "NO": "norway", "NZ": "new zealand", "PL": "poland", "PT": "portugal",
    "RO": "romania", "SE": "sweden", "SI": "slovenia", "SK": "slovakia", "TR": "turkey",
    "US": "united states", "ZA": "south africa",
}  # fmt: skip


def tavily_country(hass: HomeAssistant) -> str | None:
    """Tavily's country boost for HA's country; None = leave the field out."""
    return COUNTRIES.get(hass.config.country or "")


async def tavily_search(
    hass: HomeAssistant, api_key: str, body: dict[str, Any], timeout: float
) -> dict[str, Any]:
    """One search; the country boost is added when HA's country is known. Raises on HTTP errors."""
    if country := tavily_country(hass):
        body = {**body, "country": country}
    async with async_get_clientsession(hass).post(
        URL,
        json=body,
        headers={"Authorization": "Bearer " + api_key},
        timeout=aiohttp.ClientTimeout(total=timeout),
    ) as resp:
        resp.raise_for_status()
        result: dict[str, Any] = await resp.json()
    return result
