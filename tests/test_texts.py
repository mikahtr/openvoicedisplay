"""texts/<lang>.json: key and placeholder parity, loader behaviour."""

import datetime as dt
import json
import string
from pathlib import Path

import pytest

from custom_components.openvoicedisplay import resources, texts

DIR = Path(texts.__file__).parent / "texts"


def _fields(template: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(template) if f}


def _load(lang):
    return json.loads((DIR / f"{lang}.json").read_text(encoding="utf-8"))


def _root_file(root, kind, lang):
    path = root / kind / f"{lang}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


@pytest.mark.parametrize("root", resources.roots(), ids=lambda root: root.name)
def test_key_parity(root):
    assert set(_root_file(root, "texts", "de")) == set(_root_file(root, "texts", "en"))
    # lang/en.json translates only some sections of lang/de.json
    assert set(_root_file(root, "lang", "en")) <= set(_root_file(root, "lang", "de"))


def test_placeholder_parity():
    de, en = _load("de"), _load("en")
    assert {k: _fields(v) for k, v in de.items()} == {k: _fields(en[k]) for k in de}


def test_keys_are_dotted_and_lowercase():
    assert all(key.count(".") >= 1 and key == key.lower() for key in _load("en"))


def test_normalize_and_fallback():
    assert texts.normalize("de-DE") == "de"
    assert texts.normalize("fr") == "en"
    assert texts.normalize(None) == "en"


def test_values_are_filled_in():
    assert texts.text("en", "reminders.prompt_tool", tool="reminder_done") == (
        "If the user confirms one as done, call reminder_done."
    )


def test_clock():
    assert texts.clock("de", dt.time(8, 0), short=True) == "8 Uhr"  # german-ok
    assert texts.clock("de", dt.time(8, 30), short=True) == "8:30"
    assert texts.clock("de", dt.time(8, 30)) == "8:30 Uhr"  # german-ok
    assert texts.clock("en", dt.datetime(2026, 10, 18, 9, 5)) == "9:05"
    assert texts.clock("en", dt.time(9, 0)) == "9:00"


def test_join_and():
    assert texts.join_and("de", []) == ""
    assert texts.join_and("de", ["a"]) == "a"
    assert texts.join_and("de", ["a", "b"]) == "a und b"  # german-ok
    assert texts.join_and("en", ["a", "b", "c"]) == "a, b and c"
