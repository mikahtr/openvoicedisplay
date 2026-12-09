"""Text, prompt and language files are read once, off the event loop (HA flags reads inside it)."""

from pathlib import Path

import pytest

from custom_components.openvoicedisplay import prompts, resources, texts


def test_no_file_read_after_preload(monkeypatch: pytest.MonkeyPatch) -> None:
    resources.preload()

    def fail(*args: object, **kwargs: object) -> str:
        raise AssertionError("file read after preload")

    monkeypatch.setattr(Path, "read_text", fail)
    texts.text("de", "music.not_found", query="x")
    texts.text("en", "music.not_found", query="x")
    prompts.prompt("de", "memory_extract")
    resources.lang_data("de", "calendar")
