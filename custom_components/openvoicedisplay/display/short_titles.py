"""Short chip titles for the clock card (setting `chip_titles` = ai): a title that does not fit its
chip is shortened once by a small model into a main part (`title`) and side information (`side`).
One call for all new titles of a request, results cached per language (least recently used out)."""

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util.hass_dict import HassKey

from .. import settings
from ..ai.json_request import json_request
from ..ai.provider import chosen_task
from ..assistant.util import paused
from ..const import CHIP_TITLES_AI, CONF_CHIP_TASK, CONF_CHIP_TITLES, DOMAIN
from ..prompts import prompt
from ..store import PersistentLru
from .in_flight import InFlight

SAVE_DELAY = 10
MAX_CACHE = 500  # entries
TIMEOUT = 15  # seconds

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "n": {"type": "integer"},
                    "title": {"type": "string"},
                    "side": {"type": "string"},
                },
                "required": ["n", "title", "side"],
            },
        }
    },
    "required": ["items"],
}

type Short = dict[str, str]  # {title, side}


class ShortTitles:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._cache = PersistentLru(hass, f"{DOMAIN}.short_titles", MAX_CACHE, SAVE_DELAY)
        self._inflight: InFlight[dict[str, Short]] = InFlight()

    def settings(self) -> tuple[bool, str | None]:
        """(on, AI task entity) from the main entry."""
        options = settings.main_options(self.hass)
        on = settings.get(self.hass, options, CONF_CHIP_TITLES) == CHIP_TITLES_AI
        return on, chosen_task(options, CONF_CHIP_TASK)

    async def lookup(self, titles: list[str], language: str) -> dict[str, Short]:
        """Short form of each title (missing when the setting is off or the answer is unusable).
        Raises on model errors."""
        if not self.settings()[0]:
            return {}
        return await self._inflight.run(
            (tuple(titles), language), lambda: self._shorten(titles, language)
        )

    async def _shorten(self, titles: list[str], language: str) -> dict[str, Short]:
        task = self.settings()[1]
        await self._cache.load()
        out = {t: hit for t in titles if (hit := self._cache.get(f"{language}|{t}"))}
        new = [t for t in dict.fromkeys(titles) if t not in out]
        main = settings.main_entry(self.hass)
        if new and main and not paused(self.hass, main):  # an optional AI call
            user = "\n".join(f"{n}. {t}" for n, t in enumerate(new, 1))
            answer = await json_request(
                self.hass, "chips", task, prompt(language, "chip_titles"), user, SCHEMA, TIMEOUT
            )
            for item in answer.get("items") or []:
                n, title, side = (
                    item.get("n"),
                    str(item.get("title") or "").strip(),
                    item.get("side"),
                )
                if not isinstance(n, int) or not 1 <= n <= len(new) or not title:
                    continue
                original = new[n - 1]
                if len(title) >= len(original):  # no shortening
                    continue
                out[original] = {"title": title, "side": str(side or "").strip()}
                self._cache.put(f"{language}|{original}", out[original])
        return out


SHORT_TITLES: HassKey[ShortTitles] = HassKey(f"{DOMAIN}_short_titles")
