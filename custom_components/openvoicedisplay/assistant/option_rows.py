"""The list fields of the options (one row per calendar, per script or built-in function of the
assistant, per view): their selectors, the check of a submitted list and the cleaning that keeps
only what differs from the default. The rows are stored as the readers expect them."""

from collections.abc import Mapping
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector

from ..data_sources.calendar import CALENDAR_ROW, ROW_FLAGS
from ..display.views import ViewConfig, parse_views
from ..flow_helpers import RowsSelector, view_select
from .tools import builtin_keys, tool_from_data, tool_rows

TRANSLATION_CALENDARS = "calendar_rows"
TRANSLATION_TOOLS = "tool_rows"
TRANSLATION_VIEWS = "view_rows"
TRANSLATION_RULES = "tool_view_rules"


def _bool() -> selector.BooleanSelector:
    return selector.BooleanSelector()


def _object_list(
    translation_key: str, fields: dict[str, Any], label_field: str, description_field: str
) -> selector.ObjectSelector:
    return RowsSelector(
        selector.ObjectSelectorConfig(
            multiple=True,
            fields={
                name: {"selector": field, "required": required}
                for name, (field, required) in fields.items()
            },
            label_field=label_field,
            description_field=description_field,
            translation_key=translation_key,
        )
    )


def calendars_selector(with_name: bool) -> selector.ObjectSelector:
    """with_name: the field for the name in a richer calendar source (expert mode)."""
    fields: dict[str, Any] = {
        "entity": (
            selector.EntitySelector(selector.EntitySelectorConfig(domain="calendar")),
            not with_name,
        ),
        "color": (selector.ColorRGBSelector(), False),
        **{flag: (_bool(), False) for flag in ROW_FLAGS},
    }
    if with_name:
        fields["name"] = (selector.TextSelector(), False)
    return _object_list(TRANSLATION_CALENDARS, fields, "entity", "name")


def tools_selector(hass: HomeAssistant, view_names: list[str]) -> selector.ObjectSelector:
    fields: dict[str, Any] = {
        "name": (selector.TextSelector(), True),
        "description": (selector.TextSelector(selector.TextSelectorConfig(multiline=True)), True),
        "script": (selector.EntitySelector(selector.EntitySelectorConfig(domain="script")), False),
        "builtin": (
            selector.SelectSelector(
                selector.SelectSelectorConfig(options=builtin_keys(hass), translation_key="builtin")
            ),
            False,
        ),
        "trivial": (_bool(), False),
        "view": (
            view_select(view_names, new=True),
            False,
        ),
        "view_actions": (selector.TextSelector(selector.TextSelectorConfig(multiple=True)), False),
        "parameters": (selector.ObjectSelector(), False),
    }
    return _object_list(TRANSLATION_TOOLS, fields, "name", "script")


def views_selector() -> selector.ObjectSelector:
    fields: dict[str, Any] = {
        "name": (selector.TextSelector(), True),
        "card": (selector.ObjectSelector(), True),
        "module": (selector.TextSelector(), False),
    }
    return _object_list(TRANSLATION_VIEWS, fields, "name", "module")


def view_rules_selector(view_names: list[str]) -> selector.ObjectSelector:
    fields: dict[str, Any] = {
        "tool": (selector.TextSelector(), True),
        "actions": (selector.TextSelector(selector.TextSelectorConfig(multiple=True)), True),
        "view": (
            view_select(view_names, new=True),
            True,
        ),
    }
    return _object_list(TRANSLATION_RULES, fields, "tool", "view")


def _compact(row: Mapping[str, Any]) -> dict[str, Any]:
    """A row without its empty values (a switch that is off, an empty text)."""
    return {k: v for k, v in row.items() if v not in (False, "", None, [], {})}


def clean_calendar_rows(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
    """(rows to store, error). One row per calendar, at most one default calendar."""
    out: list[dict[str, Any]] = []
    try:
        out = [CALENDAR_ROW(_compact(row)) for row in rows]
    except vol.Invalid:
        return rows, "invalid_calendar_row"
    keys = [row.get("entity") or row.get("name") for row in out]
    if len(set(keys)) < len(keys):
        return out, "duplicate_calendar"
    if sum(bool(row.get("default")) for row in out) > 1:
        return out, "several_default_calendars"
    return out, None


def clean_tool_rows(
    hass: HomeAssistant, rows: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], str | None]:
    out = [_compact(row) for row in rows]
    names = [row.get("name") for row in out]
    if len(set(names)) < len(names):
        return out, "duplicate_tool_name"
    try:
        for row in out:
            if ("view" in row) != ("view_actions" in row):
                raise vol.Invalid("view and actions belong together")
            tool_from_data(hass, row)
    except vol.Invalid:
        return out, "invalid_tool"
    return out, None


def parse_view_rows(rows: list[dict[str, Any]]) -> tuple[list[ViewConfig], str | None]:
    """The views of the submitted list (error: a row does not validate or a name is used twice)."""
    try:
        return parse_views([_compact(row) for row in rows]), None
    except vol.Invalid:
        return [], "invalid_views"


def view_rules_error(rules: list[dict[str, Any]]) -> str | None:
    if any(not (r.get("tool") and r.get("actions") and r.get("view")) for r in rules):
        return "invalid_view_rule"
    return None


def apply_script_selection(
    hass: HomeAssistant,
    rows: list[Mapping[str, Any]],
    selected: list[str],
    descriptions: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """The rows after the plain choice of scripts: rows of scripts that are no longer chosen go
    (their settings with them), new scripts get a row named like the script and described by its
    own description (`descriptions`: the script services as Home Assistant describes them; the
    script's name if it has none), everything else - built-in functions, edited rows, the order -
    stays."""
    out = [dict(r) for r in rows if not r.get("script") or r["script"] in selected]
    have = {r["script"] for r in out if r.get("script")}
    taken = {r["name"] for r in out}
    for entity_id in selected:
        if entity_id in have:
            continue
        base = entity_id.split(".", 1)[1]
        name, n = base, 1
        while name in taken:
            n += 1
            name = f"{base}_{n}"
        taken.add(name)
        state = hass.states.get(entity_id)
        description = descriptions.get(base, {}).get("description") or (
            state.name if state else entity_id
        )
        out.append({"name": name, "description": str(description), "script": entity_id})
    return out


def selected_scripts(entry: ConfigEntry) -> list[str]:
    """The scripts that have a row (what the plain choice shows)."""
    return [str(r["script"]) for r in tool_rows(entry) if r.get("script")]
