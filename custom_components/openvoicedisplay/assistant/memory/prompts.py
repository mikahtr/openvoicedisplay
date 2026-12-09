"""Prompts of the memory model (German texts in prompts/de/memory_*.txt, tuned on real data).
The user's name is an option."""

from collections.abc import Mapping
from dataclasses import dataclass

from ...prompts import prompt, with_notes


@dataclass(frozen=True)
class Prompts:
    not_remember: str
    sensitive: str
    extract: str  # still contains {today}
    consolidate: str  # still contains {today}


def prompts(
    name: str,
    language: str | None = None,
    overrides: Mapping[str, str] | None = None,
    notes: str = "",
) -> Prompts:
    """notes: the user's own instructions, appended to the extract and consolidate prompts."""
    not_remember = prompt(language, "memory_not_remember", overrides).format(name=name)
    sensitive = prompt(language, "memory_sensitive", overrides).format(name=name)
    fill = {"name": name, "not_remember": not_remember, "sensitive": sensitive}
    own = notes.replace("{", "{{").replace("}", "}}")  # both prompts are filled in once more
    return Prompts(
        not_remember,
        sensitive,
        with_notes(prompt(language, "memory_extract", overrides).format(**fill), own),
        with_notes(prompt(language, "memory_consolidate", overrides).format(**fill), own),
    )
