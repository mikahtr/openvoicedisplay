"""Per-device view list: name → card config (+ optional JS module).

Card types: `builtin:<name>` = a card shipped in `frontend/cards/`, `custom:<tag>` + `module` = a
user card, anything else = a Lovelace card ({{key}} is filled from the view's data)."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from .. import settings
from ..const import (
    BUILTIN_CARDS,
    BUILTIN_PREFIX,
    CONF_HOME_VIEW,
    CONF_VIEWS,
    DOMAIN,
)


def _card_type(value: Any) -> str:
    value = vol.Coerce(str)(value)
    if value.startswith(BUILTIN_PREFIX) and value[len(BUILTIN_PREFIX) :] not in BUILTIN_CARDS:
        raise vol.Invalid(f"unknown built-in card {value}")
    return value


_VIEW = vol.Schema(
    {
        vol.Required("name"): vol.All(str, vol.Length(min=1)),
        vol.Required("card"): vol.Schema({vol.Required("type"): _card_type}, extra=vol.ALLOW_EXTRA),
        vol.Optional("module"): str,
    }
)


@dataclass(frozen=True)
class ViewConfig:
    name: str
    card: dict[str, Any]
    module: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "card": self.card, "module": self.module}


# the views of a fresh install; the option `views` overrides them by name or adds to them.
# View names = card names
DEFAULT_VIEWS: list[dict[str, Any]] = [
    *({"name": name, "card": {"type": f"{BUILTIN_PREFIX}{name}"}} for name in BUILTIN_CARDS),
    {"name": "list", "card": {"type": "todo-list", "entity": "{{entity}}"}},
    {"name": "webpage", "card": {"type": "iframe", "url": "{{url}}", "aspect_ratio": "62.5%"}},
]


def view_from_data(data: Any) -> ViewConfig:
    view = _VIEW(dict(data))
    return ViewConfig(view["name"], view["card"], view.get("module"))


def parse_views(raw: Any) -> list[ViewConfig]:
    """Validate a list of views. Empty = the default views."""
    if not raw:
        raw = DEFAULT_VIEWS
    if not isinstance(raw, list):
        raise vol.Invalid("views must be a list")
    views = [view_from_data(item) for item in raw]
    names = [v.name for v in views]
    if len(names) != len(set(names)):
        raise vol.Invalid("view names must be unique")
    return views


def view_rows(options: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [row for row in options.get(CONF_VIEWS) or [] if isinstance(row, dict)]


def views_from_entry(main: ConfigEntry | None) -> list[ViewConfig]:
    """DEFAULT_VIEWS with the same-name view rows applied in place, then the added ones in row
    order. The rows hold only what differs from the shipped views."""
    views = {v.name: v for v in parse_views(None)}
    if main is not None:
        for row in view_rows(main.options):
            view = view_from_data(row)
            views[view.name] = view
    return list(views.values())


def view_overrides(views: list[ViewConfig]) -> list[dict[str, Any]]:
    """The rows to store for these views: only those that differ from the shipped ones."""
    shipped = {v.name: v for v in parse_views(None)}
    return [
        {"name": v.name, "card": v.card, **({"module": v.module} if v.module else {})}
        for v in views
        if shipped.get(v.name) != v
    ]


def stored_views(hass: HomeAssistant) -> tuple[str, list[ViewConfig]]:
    """(home view, views) of the displays: from the main entry."""
    main = settings.main_entry(hass)
    options = main.options if main else {}
    return settings.get(hass, options, CONF_HOME_VIEW), views_from_entry(main)


_PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def _url_keys(value: Any, found: set[str], in_url: bool = False) -> None:
    """The data keys a card config fills into a URL field (`url` or `*_url`)."""
    if isinstance(value, str):
        if in_url:
            found.update(_PLACEHOLDER.findall(value))
    elif isinstance(value, list):
        for item in value:
            _url_keys(item, found, in_url)
    elif isinstance(value, dict):
        for key, item in value.items():
            _url_keys(item, found, in_url or key == "url" or str(key).endswith("_url"))


def check_urls(view: ViewConfig, data: Mapping[str, Any]) -> None:
    """Data that fills a URL field of the view's card must be an absolute http(s) URL (a
    `javascript:` URL in the iframe card would run with the origin of Home Assistant)."""
    keys: set[str] = set()
    _url_keys(view.card, keys)
    for key in keys:
        value = data.get(key)
        if value in (None, ""):
            continue
        parts = urlsplit(value) if isinstance(value, str) else None
        if parts is None or parts.scheme not in ("http", "https") or not parts.netloc:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_url",
                translation_placeholders={"field": key},
            )


def fills_url(view: ViewConfig, data: Mapping[str, Any]) -> bool:
    """True if the data fills a URL field of the view's card with a non-empty value."""
    keys: set[str] = set()
    _url_keys(view.card, keys)
    return any(data.get(key) not in (None, "") for key in keys)
