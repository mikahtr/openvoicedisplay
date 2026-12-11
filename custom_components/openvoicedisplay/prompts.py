"""LLM prompt files: ``prompts/<lang>/<name>.txt``, loaded verbatim.

Placeholders are the caller's job.

Fallback language: ``en`` (see resources.py). Every prompt exists in ``de`` and ``en`` with the same
placeholders.
Prompts change only together with a paid eval run (docs/conventions.md).
"""

from __future__ import annotations

import string
from collections.abc import Mapping

from . import resources


def prompt(language: str | None, name: str, overrides: Mapping[str, str] | None = None) -> str:
    """Raw prompt text for ``name``: the user's replacement if there is one, else the file of the
    requested language, else ``en``."""
    if overrides and (own := overrides.get(name)):
        return own
    return _found(language, name)[1]


def prompt_language(language: str | None, name: str) -> str:
    """Language of the prompt file that ``prompt`` picks."""
    return _found(language, name)[0]


def _found(language: str | None, name: str) -> tuple[str, str]:
    found = resources.find("prompts", language, name)
    if found is None:
        raise KeyError(name)
    return found


def with_notes(text: str, notes: str | None) -> str:
    """The user's own instructions after the built-in prompt (the stable part comes first, so the
    model's prompt cache keeps working)."""
    return f"{text}\n\n{notes}" if notes else text


def _fields(text: str) -> set[str]:
    return {
        name.split(".")[0].split("[")[0] for _, name, _, _ in string.Formatter().parse(text) if name
    }


def is_valid_replacement(language: str | None, name: str, text: str, filled: bool) -> bool:
    """A replacement of a prompt that is filled with str.format (`filled`) must parse and use
    only the built-in placeholders."""
    if not filled:
        return True
    try:
        return _fields(text) <= _fields(prompt(language, name))
    except ValueError:  # a single brace
        return False


def keys(language: str | None, section: str) -> dict[str, str]:
    """Wire names of the model answer schema for ``section``: internal (English) name -> name the
    prompt of that language uses. Same language fallback as ``prompt``; names not listed are used
    as they are."""
    found = resources.find("keys", language, section)
    return found[1] if found else {}
