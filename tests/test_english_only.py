"""Codebase language policy (docs/conventions.md): no German identifiers, comments or strings.

German test data carries the `german-ok` marker or lives in tests/fixtures/; user-facing German
lives in the text and translation files. `uv run python tests/english_check.py` prints the
inventory.
"""

from . import english_check


def test_no_german():
    found = english_check.scan()
    assert not found, (
        "German found outside the translation files (see docs/conventions.md):\n"
        + "\n".join(f"{path}: {details}" for path, details in found.items())
    )
