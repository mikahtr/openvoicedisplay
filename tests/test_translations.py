"""translations/*.json: same keys and placeholders in de and en, every service field described,
every exception raised to the user is a translation key that exists."""

import ast
import json
import re
from pathlib import Path

import pytest
import yaml

from custom_components.openvoicedisplay import const

PACKAGE = Path(const.__file__).parent
TRANSLATIONS = {
    lang: json.loads((PACKAGE / "translations" / f"{lang}.json").read_text(encoding="utf-8"))
    for lang in ("de", "en")
}
PLACEHOLDER = re.compile(r"\{(\w+)\}")
USER_ERRORS = {"HomeAssistantError", "ServiceValidationError"}


def flatten(value, prefix=""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from flatten(item, f"{prefix}{key}.")
    else:
        yield prefix.rstrip("."), value


def strings(lang):
    return dict(flatten(TRANSLATIONS[lang]))


def test_de_and_en_have_the_same_keys() -> None:
    de, en = strings("de"), strings("en")
    assert sorted(set(de) ^ set(en)) == []


def test_de_and_en_have_the_same_placeholders() -> None:
    de, en = strings("de"), strings("en")
    differing = {
        key: (PLACEHOLDER.findall(de[key]), PLACEHOLDER.findall(en[key]))
        for key in de.keys() & en.keys()
        if isinstance(de[key], str)
        and set(PLACEHOLDER.findall(de[key])) != set(PLACEHOLDER.findall(en[key]))
    }
    assert differing == {}


@pytest.mark.parametrize("lang", ["de", "en"])
def test_no_translation_contains_a_url(lang) -> None:
    """hassfest refuses URLs in translations: links come in as description placeholders."""
    url = re.compile(r"(?:https?|ftp)://[^\s/$.?#].[^\s]*")
    assert [k for k, v in strings(lang).items() if isinstance(v, str) and url.search(v)] == []


@pytest.mark.parametrize("lang", ["de", "en"])
def test_no_translation_is_empty(lang) -> None:
    assert [k for k, v in strings(lang).items() if isinstance(v, str) and not v.strip()] == []


@pytest.mark.parametrize("lang", ["de", "en"])
def test_every_service_and_field_is_translated(lang) -> None:
    services = yaml.safe_load((PACKAGE / "services.yaml").read_text(encoding="utf-8"))
    translated = TRANSLATIONS[lang]["services"]
    missing = []
    for name, spec in services.items():
        entry = translated.get(name, {})
        missing += [f"{name}.{part}" for part in ("name", "description") if part not in entry]
        for field in (spec or {}).get("fields", {}):
            text = entry.get("fields", {}).get(field, {})
            missing += [
                f"{name}.fields.{field}.{part}"
                for part in ("name", "description")
                if part not in text
            ]
    assert missing == []


def _calls():
    """(file, call) of every call in the package."""
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                yield path, node


def _name(call: ast.Call) -> str:
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def test_user_errors_are_translation_keys() -> None:
    """HomeAssistantError and ServiceValidationError carry a translation key, never a sentence."""
    raw = [
        f"{path.relative_to(PACKAGE)}:{call.lineno}"
        for path, call in _calls()
        if _name(call) in USER_ERRORS and not any(k.arg == "translation_key" for k in call.keywords)
    ]
    assert raw == []


def test_translation_keys_used_in_code_exist() -> None:
    """Keys of raised exceptions (`translation_key=`, `not_available`) exist in the translations."""
    exceptions = TRANSLATIONS["en"]["exceptions"]
    used = {}
    for path, call in _calls():
        keys = []
        if _name(call) in USER_ERRORS:
            keys = [k.value for k in call.keywords if k.arg == "translation_key"]
        elif _name(call) == "not_available" and call.args:
            keys = [call.args[0]]
        for key in keys:
            if isinstance(key, ast.Constant):
                used[key.value] = f"{path.relative_to(PACKAGE)}:{call.lineno}"
    assert {k: where for k, where in used.items() if k not in exceptions} == {}
    for key in used:
        assert set(exceptions[key]) == {"message"}, key
