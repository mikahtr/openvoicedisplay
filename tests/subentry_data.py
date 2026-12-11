"""Subentry data for tests: the tools, views and calendars the options used to hold as YAML."""

from typing import Any

from homeassistant.config_entries import ConfigSubentryData


def tool_subentries(
    tools: list[dict[str, Any]], tool_views: list[dict[str, Any]] | None = None
) -> list[ConfigSubentryData]:
    """Tool dicts in the old option shape (+ the old tool_views rules) → tool subentries."""
    rules = {r["tool"]: r for r in tool_views or []}
    out = []
    for tool in tools:
        data = dict(tool)
        if rule := rules.get(tool["name"]):
            data["view"], data["view_actions"] = rule["view"], rule["actions"]
        out.append(
            ConfigSubentryData(
                data=data, subentry_type="tool", title=tool["name"], unique_id=tool["name"]
            )
        )
    return out


def view_subentries(views: list[dict[str, Any]]) -> list[ConfigSubentryData]:
    return [
        ConfigSubentryData(data=v, subentry_type="view", title=v["name"], unique_id=v["name"])
        for v in views
    ]


def calendar_subentries(calendars: list[dict[str, str]]) -> list[ConfigSubentryData]:
    return [
        ConfigSubentryData(
            data=c, subentry_type="calendar", title=c["entity"], unique_id=c["entity"]
        )
        for c in calendars
    ]
