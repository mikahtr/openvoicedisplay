"""Selector helpers shared by the option steps of the core and the assistant."""

import math
import re
from collections.abc import Mapping
from typing import Any, Literal

import probatio as vol
from homeassistant.helpers import selector

from .pipelines import async_get_pipelines


class RowsSelector(selector.ObjectSelector):
    """List of rows with fields. Home Assistant's own check raises a TypeError on a row that is
    not a dict; here it is rejected as invalid."""

    def __call__(self, data: Any) -> Any:
        if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
            raise vol.Invalid("Value should be a list of dicts")
        return super().__call__(data)


def entity(domain: str) -> selector.EntitySelector:
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domain))


def number(
    low: float, high: float, step: float | Literal["any"] | None = None, unit: str | None = None
) -> selector.NumberSelector:
    """A number box; the selector's own default step (1) applies when none is given."""
    config = selector.NumberSelectorConfig(min=low, max=high, mode=selector.NumberSelectorMode.BOX)
    if step is not None:
        config["step"] = step
    if unit:
        config["unit_of_measurement"] = unit
    return selector.NumberSelector(config)


def pipeline_ids(hass: Any) -> dict[str, str]:
    """Assist pipelines (id → name); empty if assist_pipeline is not loaded."""
    try:
        return {p.id: p.name for p in async_get_pipelines(hass)}
    except ImportError, KeyError:
        return {}


def view_select(
    names: list[str], current: str | None = None, new: bool = False
) -> selector.SelectSelector:
    """Pick one of the views that exist. The shipped views have translated names (`selector.view`);
    a stored name that is no longer a view stays selectable until it is changed. `new`: the same
    form may add views, so a name that is not listed yet is allowed too."""
    options = [*names, current] if current and current not in names else names
    return selector.SelectSelector(
        selector.SelectSelectorConfig(options=options, translation_key="view", custom_value=new)
    )


def optional(key: str, value: str | None) -> vol.Optional:
    """Pre-filled but clearable (a default would come back when the field is emptied)."""
    return vol.Optional(key, description={"suggested_value": value}) if value else vol.Optional(key)


def clean(value: Any) -> Any:
    """Surrounding blanks dropped from every text (also inside sections and lists)."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return [clean(item) for item in value]
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items()}
    return value


def number_errors(user_input: Mapping[str, Any]) -> dict[str, str]:
    """NaN and infinity pass a number selector's range check; no setting can use them."""
    errors: dict[str, str] = {}
    for key, value in user_input.items():
        if isinstance(value, float) and not math.isfinite(value):
            errors[key] = "invalid_number"
        elif isinstance(value, dict) and number_errors(value):
            errors["base"] = "invalid_number"
    return errors


def url_errors(user_input: Mapping[str, Any], keys: tuple[str, ...]) -> dict[str, str]:
    """A server address has to be a http(s) URL."""
    return {
        key: "invalid_url"
        for key in keys
        if (value := user_input.get(key)) and not re.fullmatch(r"https?://[^\s/]+\S*", str(value))
    }
