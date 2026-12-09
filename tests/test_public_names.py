# ruff: noqa: E501  (German test data lines carry a german-ok marker)
"""The public interface is English; services.yaml and the translations agree."""

import json
from pathlib import Path

import yaml

PKG = Path(__file__).parent.parent / "custom_components" / "openvoicedisplay"
SERVICES = yaml.safe_load((PKG / "services.yaml").read_text())
OLD_FIELDS = {
    "aktion", "tag", "bis", "neu_tag", "suche", "titel", "uhrzeit", "ende", "ort", "notiz",  # german-ok
    "kalender", "liste", "bis_stunden", "aufraeumen", "neu", "teilmenge", "satz",  # german-ok
}  # fmt: skip


def _fields(service: dict | None) -> set[str]:
    return set((service or {}).get("fields") or {})


def test_no_old_field_names_in_services_yaml() -> None:
    assert {f for s in SERVICES.values() for f in _fields(s)} & OLD_FIELDS == set()
    assert _fields(SERVICES["calendar"]) == {
        "action", "day", "until", "new_day", "query", "title", "time", "end", "location",
        "notes", "calendar", "id",
    }  # fmt: skip
    assert _fields(SERVICES["memory_consolidate"]) == {"cleanup"}


def test_translations_match_services_yaml() -> None:
    for lang in ("de", "en"):
        services = json.loads((PKG / "translations" / f"{lang}.json").read_text())["services"]
        assert set(services) == set(SERVICES), lang
        for name, s in services.items():
            if "fields" in s:
                assert set(s["fields"]) == _fields(SERVICES[name]), (lang, name)
            assert (
                " als r." not in s["description"] and "(sagen)" not in s["description"]  # german-ok
            )  # german-ok
