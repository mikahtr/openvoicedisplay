"""Option rows for tests: the tools, views and calendars as the options hold them."""

from typing import Any


def rgb_color(color: str) -> list[int]:
    return [int(color[i : i + 2], 16) for i in (1, 3, 5)]


def tool_rows(
    tools: list[dict[str, Any]], tool_views: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """Tool dicts + the view rules {tool, actions, view} that belong to them -> tool rows."""
    rules = {r["tool"]: r for r in tool_views or []}
    rows = []
    for tool in tools:
        row = dict(tool)
        if rule := rules.get(tool["name"]):
            row["view"], row["view_actions"] = rule["view"], rule["actions"]
        rows.append(row)
    return rows


def calendar_rows(calendars: list[dict[str, str]]) -> list[dict[str, Any]]:
    """{entity, color (hex)} -> calendar rows (the colour is stored as RGB)."""
    return [
        {"entity": c["entity"], **({"color": rgb_color(c["color"])} if c.get("color") else {})}
        for c in calendars
    ]
