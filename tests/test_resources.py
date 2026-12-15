"""Resource loader: fallback rule, several roots, conflicts."""

import json
from pathlib import Path

import pytest

from custom_components.openvoicedisplay import prompts, resources, texts


@pytest.fixture(autouse=True)
def isolated_roots(monkeypatch):
    monkeypatch.setattr(resources, "_roots", list(resources._roots))
    resources._clear_caches()
    yield
    resources._clear_caches()


def _write(path: Path, content: str | dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")


def _root(tmp_path: Path) -> Path:
    _write(tmp_path / "texts" / "de.json", {"extra.hello": "Hallo {name}"})
    _write(tmp_path / "texts" / "en.json", {"extra.hello": "Hello {name}"})
    _write(tmp_path / "lang" / "de.json", {"extra": {"words": ["eins"]}})
    _write(tmp_path / "prompts" / "de" / "extra_prompt.txt", "Extra {x}")
    _write(tmp_path / "prompts" / "de" / "keys.json", {"extra": {"a": "b"}})
    return tmp_path


def test_normalize_is_in_one_place():
    assert resources.normalize("de-DE") == "de"
    assert resources.normalize("EN_us") == "en"
    assert resources.normalize(None) == ""
    assert resources.normalize("../manifest") == ""  # becomes part of a file name


def test_fallback_is_requested_then_en(tmp_path):
    _write(tmp_path / "lang" / "fr.json", {"only_fr": 1})
    _write(tmp_path / "lang" / "en.json", {"only_fr": 2, "in_en": 3})
    _write(tmp_path / "lang" / "de.json", {"only_fr": 4, "in_en": 5, "only_de": 6})
    resources.register_root(tmp_path)
    assert resources.find("lang", "fr-FR", "only_fr") == ("fr", 1)  # german-ok
    assert resources.find("lang", "fr", "in_en") == ("en", 3)
    assert resources.find("lang", "fr", "only_de") is None  # no German fallback
    assert resources.find("lang", "xx", "in_en") == ("en", 3)
    assert resources.find("lang", "xx", "missing") is None


def test_texts_and_prompts_use_the_same_rule():
    assert texts.text("xx", "clock.hour", hour=8) == texts.text("en", "clock.hour", hour=8)
    assert prompts.prompt("xx", "memory_extract") == prompts.prompt("en", "memory_extract")
    assert prompts.prompt_language("xx", "tool_music") == "en"
    with pytest.raises(KeyError):
        prompts.prompt("de", "no_such_prompt")


def test_second_root_contributes_all_kinds(tmp_path):
    resources.register_root(_root(tmp_path))
    assert texts.text("de", "extra.hello", name="A") == "Hallo A"
    assert texts.text("en", "extra.hello", name="A") == "Hello A"
    assert texts.text("de", "music.not_found", query="x")  # core keys stay
    assert resources.find("lang", "en", "extra") is None  # only the de file has it
    assert prompts.prompt("de", "extra_prompt") == "Extra {x}"
    assert prompts.keys("de", "extra") == {"a": "b"}
    assert resources.languages_with("extra") == ("de",)
    assert resources.languages("texts") == {"de", "en"}


def test_registering_twice_is_ignored(tmp_path):
    resources.register_root(tmp_path)
    resources.register_root(tmp_path)
    assert resources.roots().count(tmp_path) == 1


def test_duplicate_key_raises(tmp_path):
    _write(tmp_path / "texts" / "en.json", {"clock.hour": "mine"})
    with pytest.raises(ValueError, match=r"clock\.hour"):
        resources.register_root(tmp_path)  # read at once


def test_register_root_preloads_every_root(tmp_path, monkeypatch):
    resources.register_root(_root(tmp_path))

    def fail(*args, **kwargs):
        raise AssertionError("file read after preload")

    monkeypatch.setattr(Path, "read_text", fail)
    assert texts.text("de", "extra.hello", name="A") == "Hallo A"
    assert prompts.prompt("de", "extra_prompt") == "Extra {x}"


def test_hidden_files_are_ignored(tmp_path):
    """macOS leaves `._<name>` files (binary resource forks) when copying to a network share."""
    root = _root(tmp_path)
    (root / "texts" / "._de.json").write_bytes(b"\x00\x05\x16\x07\xa3")
    (root / "prompts" / "._de").mkdir()
    (root / "prompts" / "de" / "._extra_prompt.txt").write_bytes(b"\xa3")
    resources.register_root(root)
    assert resources.languages("texts") == {"de", "en"}
    assert prompts.prompt("de", "extra_prompt") == "Extra {x}"
