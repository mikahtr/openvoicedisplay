"""Display agent prompt files: the shipped catalogs build prompts and schemas that agree."""

import asyncio
import json
from pathlib import Path

import pytest

from custom_components.openvoicedisplay.ai.provider import structure
from custom_components.openvoicedisplay.assistant.display_agent.logic import build, decide, flat

PROMPTS = Path(__file__).parent.parent / "custom_components/openvoicedisplay/prompts"
CATALOG = json.loads((Path(__file__).parent / "fixtures" / "display_catalog.json").read_text())


def shipped(language: str) -> dict:
    return json.loads((PROMPTS / language / "display_catalog.json").read_text())


@pytest.mark.parametrize("language", ["de", "en"])
def test_shipped_prompt_is_filled(language) -> None:
    system, _ = build(shipped(language), "Anna", language)
    assert "{" not in system and "Anna" in system


def test_default_name_is_localised() -> None:
    assert "was die Person tun" in build(shipped("de"), None, "de")[0]  # german-ok
    assert "what the user could do" in build(shipped("en"), None, "en")[0]


def test_schema_is_the_same_in_every_language() -> None:
    assert build(shipped("de"), "Anna", "de")[1] == build(shipped("en"), "Anna", "en")[1]


def test_wikipedia_language_is_the_display_language() -> None:
    assert "(fr-language Wikipedia)" in build(shipped("en"), None, "fr-CH")[0]
    assert "(de-Wikipedia)" in build(shipped("de"), None, "de-DE")[0]


def test_user_prompt_follows_the_language() -> None:
    sent = []

    class Client:
        async def choose(self, system, schema, user, model):
            sent.append(user)
            return {"view": "none"}

    for language in ("de", "en"):
        asyncio.run(
            decide(Client(), CATALOG, "q", "a", "2026-10-15", language=language)  # german-ok
        )
    assert sent == [
        "Heute: 2026-10-15\nFrage: q\nAntwort: a",  # german-ok
        "Today: 2026-10-15\nQuestion: q\nAnswer: a",
    ]


def _accepts(language: str, answer: dict) -> bool:
    """Validated by the structure ai_task receives (what the provider layer sends)."""
    try:
        structure(build(shipped(language), "Anna", language)[1])(answer)
    except Exception:
        return False
    return True


@pytest.mark.parametrize("language", ["de", "en"])
def test_schema_forbids_pattern_view_without_pattern(language) -> None:
    fig = {"type": "figure", "value": "1", "unit": "", "context": []}
    base = {"title": "", "subtitle": "", "photo": "", "current_photo": False}
    assert _accepts(language, {**base, "answer": {"view": "pattern", "pattern": fig}})
    assert _accepts(language, {**base, "answer": {"view": "weather"}})
    assert not _accepts(language, {**base, "answer": {"view": "pattern"}})
    assert not _accepts(language, {**base, "answer": {"view": "pattern", "pattern": None}})
    assert not _accepts(language, {**base, "answer": {"view": "weather", "pattern": fig}})


def test_flat_merges_answer_and_tolerates_old_shape() -> None:
    new = {"answer": {"view": "pattern", "pattern": {"type": "figure"}}, "title": "t"}
    assert flat(new) == {"view": "pattern", "pattern": {"type": "figure"}, "title": "t"}
    old = {"view": "none", "title": "", "pattern": None}
    assert flat(old) is old


def test_decide_flattens_the_nested_answer() -> None:
    class Client:
        async def choose(self, system, schema, user, model):
            return {"answer": {"view": "weather"}, "title": "", "subtitle": ""}

    a = asyncio.run(decide(Client(), CATALOG, "q", "a", "2026-10-15"))
    assert a["view"] == "weather"
