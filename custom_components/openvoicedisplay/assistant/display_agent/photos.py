"""Fresh photo for a pattern (Tavily image search with the main agent's search
term, 1 credit, only when the pattern asks for it). The first loadable photo is fetched by Home
Assistant (many sites forbid embedding) and handed back as bytes."""

import ipaddress
import logging
import socket
import urllib.parse

import aiohttp
from aiohttp.abc import AbstractResolver, ResolveResult
from homeassistant.core import HomeAssistant

from ...const import user_agent
from ...external.tavily import tavily_search

_LOGGER = logging.getLogger(__name__)

TYPES = ("image/jpeg", "image/png", "image/webp")
PER_IMAGE = aiohttp.ClientTimeout(total=10, connect=3, sock_read=3)


async def fresh_photo(
    hass: HomeAssistant, api_key: str, query: str
) -> tuple[bytes, str, str] | None:
    """(bytes, content type, short source like ignimgs.com) of the first usable photo."""
    body = {"query": query, "search_depth": "basic", "max_results": 1, "include_images": True}
    images = (await tavily_search(hass, api_key, body, 8)).get("images", [])
    urls = [i if isinstance(i, str) else i.get("url") for i in images]
    async with photo_session() as session:
        for url in [u for u in urls if u][:4]:
            if not fetchable(url):
                continue  # search results must not make HA fetch from the home network
            try:
                async with session.get(
                    url,
                    headers={"User-Agent": user_agent(hass)},
                    timeout=PER_IMAGE,
                    allow_redirects=False,
                ) as r:
                    ok = r.status == 200 and r.content_type in TYPES
                    content_type = r.content_type
                    data = b""
                    async for chunk in r.content.iter_chunked(65536):
                        data += chunk
                        if len(data) > 4_000_000:
                            break
                if not ok or not 10_000 < len(data) <= 4_000_000:
                    continue
            except Exception:
                _LOGGER.debug("Photo download failed: %s", url, exc_info=True)
                continue
            host = urllib.parse.urlparse(url).hostname or ""
            return data, content_type, ".".join(host.split(".")[-2:])
    return None


def _is_global(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    return (getattr(ip, "ipv4_mapped", None) or ip).is_global


def fetchable(url: str) -> bool:
    """http(s) and, for a host given as an address, a public one. Names are checked when the
    connection is made (`GlobalOnlyResolver`): a name can change its answer between two lookups."""
    parts = urllib.parse.urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        return _is_global(parts.hostname)
    except ValueError:
        return True  # a name


class GlobalOnlyResolver(AbstractResolver):
    """The addresses a connection is made to come from here, so the check cannot be outrun: a
    name with any non-public address is refused."""

    def __init__(self, inner: AbstractResolver | None = None) -> None:
        self._inner = inner or aiohttp.ThreadedResolver()

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_UNSPEC
    ) -> list[ResolveResult]:
        found = await self._inner.resolve(host, port, family)
        if not all(_is_global(str(info["host"])) for info in found):
            raise OSError(f"{host} resolves to a non-public address")
        return list(found)

    async def close(self) -> None:
        await self._inner.close()


def photo_session() -> aiohttp.ClientSession:
    """A session of its own: HA's shared one resolves names without this check."""
    return aiohttp.ClientSession(connector=aiohttp.TCPConnector(resolver=GlobalOnlyResolver()))
