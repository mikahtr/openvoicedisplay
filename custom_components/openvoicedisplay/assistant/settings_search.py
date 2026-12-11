"""Search of the settings: an index of every visible field of the options pages (label, page
path, help text in the settings language) and the ranking of the pages for a query."""

import json
import re
import unicodedata
from collections.abc import Awaitable, Callable, Mapping
from functools import cache
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import section

from ..texts import normalize


@cache
def settings_texts(language: str | None) -> dict[str, Any]:
    """Texts of the settings (translations/<lang>.json: options.step and selector); English
    fallback."""
    folder = Path(__file__).parent.parent / "translations"
    path = folder / f"{normalize(language)}.json"
    if not path.is_file():
        path = folder / "en.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"step": data["options"]["step"], "selector": data.get("selector", {})}


def _words(value: str) -> list[str]:
    """Lower-case words without accents (and the sharp s as "ss"), split at anything but letters
    and digits."""
    plain = unicodedata.normalize("NFKD", value.casefold().replace("\u00df", "ss"))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return [w for w in re.split(r"[^0-9a-z]+", plain) if w]


SEARCH_HITS = 6  # pages listed at most
PATH_SEP = " \u203a "  # between menu and page in a search hit
# weight of a matching word by where it is; a page is kept from KEEP_SHARE of the best score on
WEIGHTS = {"label": 3.0, "title": 2.5, "menu": 1.5, "help": 1.0}
KEEP_SHARE = 0.75
EXACT = 1.0  # bonus when the word stands on its own (clock: "Clock & chips" before "clock time")


def _hit(word: str, other: str) -> bool:
    """A query word matches a word: short ones (up to 3 letters) only at its start; longer ones
    anywhere in it (compound words) or with the same stem (account/accounts, colour/colours)."""
    if len(word) <= 3:
        return other.startswith(word)
    stem = max(4, len(word) - 2)
    return word in other or (len(other) >= stem and other[:stem] == word[:stem])


def _best(labels: dict[str, float]) -> list[str]:
    """The field labels of a page with its best score (at most three), in page order."""
    top = max(labels.values())
    return [label for label, score in labels.items() if score == top][:3]


def find_hits(index: list[dict[str, str]], query: str) -> list[dict[str, Any]]:
    """Pages whose fields match every word of the query (also inside compound words), best first:
    a hit in a field label counts more than one in the page path or the help text. Each hit is
    {page, label ("path: labels"), menu (the menu the page is in), fields ([section, key] of the
    best fields)}: the last two let a client label the hit in its own language."""
    wanted = _words(query)
    if not wanted:
        return []
    pages: dict[str, dict[str, Any]] = {}
    for item in index:
        menu, _, title = item["path"].rpartition(PATH_SEP)
        parts = {
            "label": _words(item["label"]),
            "title": _words(title),
            "menu": _words(menu),
            "help": _words(item["help"]),
        }
        score = 0.0
        for word in wanted:
            found = [
                weight + (EXACT if word in parts[part] else 0.0)
                for part, weight in WEIGHTS.items()
                if any(_hit(word, w) for w in parts[part])
            ]
            if not found:
                break
            score += max(found)
        else:
            page = pages.setdefault(
                item["page"],
                {
                    "path": item["path"],
                    "menu": item.get("menu", "init"),
                    "score": 0,
                    "labels": {},
                    "keys": {},
                },
            )
            page["score"] = max(page["score"], score)
            if item["label"]:
                page["labels"][item["label"]] = max(page["labels"].get(item["label"], 0), score)
                page["keys"][item["label"]] = [item.get("section", ""), item.get("key", "")]
    if not pages:
        return []
    # clear hits (a field or page name) push out pages that only mention the words in a help text
    best = max(p["score"] for p in pages.values())
    kept = {k: v for k, v in pages.items() if v["score"] >= best * KEEP_SHARE}
    ranked = sorted(kept.items(), key=lambda kv: -kv[1]["score"])[:SEARCH_HITS]
    return [
        {
            "page": page,
            "label": info["path"]
            + (": " + ", ".join(_best(info["labels"])) if info["labels"] else ""),
            "menu": info["menu"],
            "fields": [info["keys"][label] for label in _best(info["labels"])]
            if info["labels"]
            else [],
        }
        for page, info in ranked
    ]


async def search_index(
    hass: HomeAssistant,
    language: str | None,
    menus: Mapping[str, list[str]],
    form_of: Callable[[str], Awaitable[ConfigFlowResult]],
) -> list[dict[str, str]]:
    """One entry per visible field of every page: page, path, label, help (in the language
    of the settings). Built from the forms themselves (`form_of(page)`), so hidden expert fields
    stay hidden."""
    all_texts = await hass.async_add_executor_job(settings_texts, language)
    steps, choices = all_texts["step"], all_texts["selector"]

    def options_of(value: Any) -> str:
        """Labels of the choices of a select field (e.g. "Fewer chips", "AI shortens")."""
        key = getattr(getattr(value, "config", None), "get", lambda _k: None)("translation_key")
        return " ".join((choices.get(key) or {}).get("options", {}).values()) if key else ""

    out: list[dict[str, str]] = []
    for menu, pages in menus.items():
        prefix = "" if menu == "init" else steps[menu]["title"] + PATH_SEP
        for page in pages:
            if page in menus or page == "search":
                continue
            form = await form_of(page)
            texts = steps.get(page, {})
            path = prefix + texts.get("title", page)
            # the forms of the options flow always carry a schema
            for key, value in form["data_schema"].schema.items():  # type: ignore[union-attr]
                group = texts.get("sections", {}).get(str(key))
                inner = value.schema.schema if isinstance(value, section) else {key: value}
                for field, kind in inner.items():
                    where = group or texts
                    help_text = where.get("data_description", {}).get(str(field), "")
                    out.append(
                        {
                            "page": page,
                            "menu": menu,
                            "section": str(key) if group else "",
                            "key": str(field),
                            "path": path,
                            "label": where.get("data", {}).get(str(field), ""),
                            "help": f"{help_text} {options_of(kind)}",
                        }
                    )
            out.append(
                {
                    "page": page,
                    "menu": menu,
                    "path": path,
                    "label": "",
                    "help": texts.get("description", ""),
                }
            )
    return out
