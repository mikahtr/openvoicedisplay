"""One loader for the language resources of every registered root.

A root is a directory with ``texts/<lang>.json``, ``lang/<lang>.json`` and
``prompts/<lang>/<name>.txt`` (plus ``prompts/<lang>/keys.json``).
The core package is the first root; another integration adds its own with ``register_root``.
Keys are namespaced, so the roots merge:
a key defined by two roots raises ``ValueError`` on the first read (``preload`` at startup).
Fallback rule for every kind: requested language, then ``en``.
Reads are cached and blocking: ``preload`` reads everything once, in an executor.
"""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant

FALLBACKS = ("en",)
_TABLES = {  # kind -> file below a root; keys.json is the answer-key map of the prompts
    "texts": "texts/{lang}.json",
    "lang": "lang/{lang}.json",
    "keys": "prompts/{lang}/keys.json",
}
_roots: list[Path] = [Path(__file__).parent]
_loaded = False


def register_root(path: Path) -> None:
    """Add a root and read it, with the others, into the caches. Blocking: call it where file
    reads are allowed (an integration's module import runs in HA's import executor)."""
    if path not in _roots:
        _roots.append(path)
        _clear_caches()
        preload()


def roots() -> tuple[Path, ...]:
    return tuple(_roots)


def _clear_caches() -> None:
    table.cache_clear()
    _prompt.cache_clear()
    languages.cache_clear()
    languages_with.cache_clear()


def normalize(language: str | None) -> str:
    """``de-DE`` -> ``de``; ``""`` for anything else, because the code becomes a file name."""
    match = re.match(r"([a-z]{2,3})(?![^-_])", (language or "").lower())
    return match[1] if match else ""


def chain(language: str | None) -> tuple[str, ...]:
    return tuple(dict.fromkeys((normalize(language), *FALLBACKS)))


@cache
def languages(kind: str) -> frozenset[str]:
    """Languages that have a file of ``kind`` in any root."""
    pattern = _TABLES[kind].format(lang="*")
    return frozenset(
        path.parent.name if kind == "keys" else path.stem
        for root in _roots
        for path in root.glob(pattern)
        if not _hidden(path)
    )


def _hidden(path: Path) -> bool:
    """A dot file or folder, e.g. the `._<name>` resource forks macOS leaves on network shares."""
    return path.name.startswith(".") or path.parent.name.startswith(".")


@cache
def table(kind: str, language: str) -> dict[str, Any]:
    """Merged ``kind`` file of ``language`` over all roots; ``{}`` without one (no fallback)."""
    merged: dict[str, Any] = {}
    for root in _roots:
        path = root / _TABLES[kind].format(lang=language)
        if not path.is_file():
            continue
        for key, value in json.loads(path.read_text(encoding="utf-8")).items():
            if key in merged:
                raise ValueError(f"{kind}/{language}: key {key!r} of {root} is already defined")
            merged[key] = value
    return merged


@cache
def _prompt(language: str, name: str) -> str | None:
    for root in _roots:
        path = root / "prompts" / language / f"{name}.txt"
        if path.is_file():
            return path.read_text(encoding="utf-8")
    return None


def find(kind: str, language: str | None, key: str) -> tuple[str, Any] | None:
    """(language, value) of ``key`` in the first language of the fallback chain that has it.
    ``kind`` is ``texts``, ``lang`` (key = section), ``keys`` (key = section) or ``prompts``
    (key = file name)."""
    for candidate in chain(language):
        value = _prompt(candidate, key) if kind == "prompts" else table(kind, candidate).get(key)
        if value is not None:
            return candidate, value
    return None


def lang_data(language: str | None, section: str) -> dict:
    """Section ``section`` of ``lang/<language>.json`` (parsing data: words, patterns)."""
    found = find("lang", language, section)
    if found is None:
        raise KeyError(section)
    return found[1]


@cache
def languages_with(section: str) -> tuple[str, ...]:
    """Languages whose ``lang/<language>.json`` has ``section``, sorted."""
    return tuple(sorted(lang for lang in languages("lang") if section in table("lang", lang)))


async def async_ensure_loaded(hass: HomeAssistant) -> None:
    """Preload once in an executor. The first step of every flow calls it: a flow can run before
    the integration's `async_setup`, and the first lazy read would block the event loop."""
    if not _loaded:
        await hass.async_add_executor_job(preload)


def preload() -> None:
    """Read every file of every root into the caches. Blocking: run in an executor."""
    global _loaded
    _loaded = True
    for kind in _TABLES:
        for language in languages(kind):
            table(kind, language)
    for root in _roots:
        for path in (root / "prompts").glob("*/*.txt"):
            if _hidden(path):
                continue
            _prompt(path.parent.name, path.stem)
