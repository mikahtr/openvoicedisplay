"""Every prompt exists in de and en with the same placeholders; the English ones hold no German
and no prompt hard-codes a language, currency, unit system or example place."""

import json
import re
import string
from pathlib import Path

import pytest

from custom_components.openvoicedisplay import prompts, resources
from tests.english_check import german_words

ROOT = Path(prompts.__file__).parent / "prompts"
NAMES = sorted(
    {p.stem for lang in ("de", "en") for p in (ROOT / lang).glob("*.txt")}
    - {
        p.stem for p in (ROOT / "en").glob("tool_*.txt")
    }  # tool texts are English for every language
)
FORBIDDEN = re.compile(
    r"\b(euro|dollar|metrisch\w*|metric|imperial|deutsch\w*|german|schalke|lustenau)\b",
    re.I,
)


def fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text.replace("{{", "")) if name}


def text(language: str, name: str) -> str:
    return (ROOT / language / f"{name}.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", NAMES)
def test_prompt_exists_in_both_languages_with_the_same_placeholders(name) -> None:
    assert fields(text("de", name)) == fields(text("en", name))


@pytest.mark.parametrize("name", NAMES)
def test_english_prompt_has_no_german(name) -> None:
    assert german_words(text("en", name)) == []


@pytest.mark.parametrize("name", NAMES)
def test_no_prompt_hard_codes_locale_data(name) -> None:
    for language in ("de", "en"):
        assert FORBIDDEN.findall(text(language, name)) == []


def test_english_catalog_matches_the_german_one() -> None:
    de = json.loads((ROOT / "de" / "display_catalog.json").read_text(encoding="utf-8"))
    en = json.loads((ROOT / "en" / "display_catalog.json").read_text(encoding="utf-8"))

    def shape(node):
        if isinstance(node, dict):
            return {k: shape(v) for k, v in node.items() if k != "_info"}
        if isinstance(node, list):  # [type, description]
            return [node[0], sorted(fields(node[1]))]
        return sorted(fields(node))

    assert shape(de) == shape(en)
    assert german_words(json.dumps(en)) == []
    for catalog in (de, en):
        body = {k: v for k, v in catalog.items() if k != "_info"}
        assert FORBIDDEN.findall(json.dumps(body)) == []


def test_a_language_without_prompts_gets_english() -> None:
    for name in NAMES:
        assert resources.find("prompts", "fr", name)[0] == "en"
    assert resources.find("prompts", "fr", "tool_music")[0] == "en"
