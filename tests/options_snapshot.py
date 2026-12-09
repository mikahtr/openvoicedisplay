"""Every page of the options flow as plain data: step ids, menu entries, field keys in order,
defaults, suggested values and selector configs. Compared against a golden file so that
restructuring the flow cannot change what the user sees."""

from typing import Any

import voluptuous as vol
from homeassistant.data_entry_flow import FlowResultType, section
from homeassistant.helpers import selector


def _plain(value: Any) -> Any:
    """JSON-safe copy (tuples become lists, enums their value)."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        items = [_plain(v) for v in value]
        return sorted(items, key=str) if isinstance(value, set | frozenset) else items
    if isinstance(value, selector.Selector):  # inside the config of a rows selector
        return {"type": type(value).__name__, "config": _plain(value.config)}
    if isinstance(value, str | int | float | bool) or value is None:
        return getattr(value, "value", value)
    return repr(value)


def _fields(schema: vol.Schema) -> list[dict[str, Any]]:
    out = []
    for key, value in schema.schema.items():
        field: dict[str, Any] = {"key": str(key), "marker": type(key).__name__}
        default = getattr(key, "default", vol.UNDEFINED)
        if default is not vol.UNDEFINED:
            field["default"] = _plain(default() if callable(default) else default)
        if getattr(key, "description", None):
            field["description"] = _plain(key.description)
        if isinstance(value, section):
            field["section"] = {
                "options": _plain(value.options),
                "fields": _fields(value.schema),
            }
        elif isinstance(value, selector.Selector):
            field["selector"] = {"type": type(value).__name__, "config": _plain(value.config)}
        else:
            field["validator"] = repr(value)
        out.append(field)
    return out


def render(result: dict[str, Any]) -> dict[str, Any]:
    """One page (form or menu) of a flow."""
    page: dict[str, Any] = {"type": str(result["type"]), "step_id": result.get("step_id")}
    if result["type"] is FlowResultType.MENU:
        page["menu_options"] = _plain(result["menu_options"])
    if result.get("data_schema") is not None:
        page["fields"] = _fields(result["data_schema"])
    if result.get("description_placeholders"):
        page["placeholders"] = _plain(result["description_placeholders"])
    if result.get("errors"):
        page["errors"] = _plain(result["errors"])
    return page


async def main_pages(hass, entry) -> dict[str, Any]:
    """The menus and every page reachable from them, opened like a user does (one flow per page)."""
    flows = hass.config_entries.options
    init = await flows.async_init(entry.entry_id)
    pages = {"init": render(init)}
    for option in init["menu_options"]:
        result = await flows.async_configure(init["flow_id"], {"next_step_id": option})
        pages[option] = render(result)
        if result["type"] is FlowResultType.MENU and option != "init":
            for sub in result["menu_options"]:
                opened = await flows.async_init(entry.entry_id)
                menu = await flows.async_configure(opened["flow_id"], {"next_step_id": option})
                page = await flows.async_configure(menu["flow_id"], {"next_step_id": sub})
                pages[f"{option}/{sub}"] = render(page)
        init = await flows.async_init(entry.entry_id)
    return pages
