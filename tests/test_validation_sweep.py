"""Odd values on every field of every options step: each is either rejected
(a form error or a schema error naming the field) or stored as a value that is valid and loads.
Never an exception and never a stored value the integration cannot use."""

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData, section
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay import settings
from custom_components.openvoicedisplay.assistant.bundled import BUNDLED
from custom_components.openvoicedisplay.assistant.options_flow import main_menu, modules_menu
from custom_components.openvoicedisplay.assistant.tools import tools_from_entry
from custom_components.openvoicedisplay.const import CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.data_sources.calendar import CALENDAR_ROW, calendar_rows
from custom_components.openvoicedisplay.display.views import views_from_entry
from custom_components.openvoicedisplay.features import FeatureOptions
from tests.rows import tool_rows
from tests.settings_nav import open_page

TRANSLATED_ERRORS = {
    lang: json.loads(
        (Path(settings.__file__).parent / "translations" / f"{lang}.json").read_text("utf-8")
    )["options"]["error"]
    for lang in ("de", "en")
}

GENERIC = [
    None,
    "",
    "   ",
    0,
    -1,
    10**12,
    1.5,
    "abc",
    True,
    [],
    [""],
    ["x"],
    [None],
    {},
    {"a": 1},
    "x" * 3000,
    "<script>alert(1)</script>",
]
OBJECTS = [
    [{}],
    [{"name": 1}],
    [{"name": "a", "username": "", "password": ""}],
    {"type": "array"},
    {"type": 1},
    {"type": "object", "properties": 5},
    {"x": {"y": [1, 2]}},
    "text",
    5,
]
URLS = ["not a url", "ftp://host", "javascript:alert(1)", "http://", "https://[::1"]
ENTITIES = ["nonsense", "switch.gone", "x.y", "light.", ".x", "SWITCH.A", "a b.c"]
TIMES = ["25:99:00", "24:00:00", "12", "ab:cd:ef"]
COLORS = [[999, 0, 0], [1, 2], [-1, 0, 0], ["a", "b", "c"], [1.5, 2, 3]]


def odd_values(sel: Any) -> list[Any]:
    """Generic odd values plus the ones that target the kind of selector."""
    values = list(GENERIC)
    if isinstance(sel, selector.NumberSelector):
        cfg = sel.config
        values += [cfg["min"] - 1, cfg["max"] + 1, math.nan, math.inf, "5"]
    elif isinstance(sel, selector.EntitySelector):
        values += ENTITIES + ([[e] for e in ENTITIES] if sel.config.get("multiple") else [])
    elif isinstance(sel, selector.TextSelector) and sel.config.get("type") == "url":
        values += URLS
    elif isinstance(sel, selector.TimeSelector):
        values += TIMES
    elif isinstance(sel, selector.ColorRGBSelector):
        values += COLORS
    elif isinstance(sel, selector.ObjectSelector):
        values += OBJECTS
    elif isinstance(sel, selector.SelectSelector):
        values += ["unknown_option", ["unknown_option"]]
    elif isinstance(sel, selector.LanguageSelector):
        values += ["xx", "de-DE-x"]
    return values


def fields(schema: vol.Schema, prefix: str = "") -> list[tuple[str, tuple[str, ...], Any]]:
    """(dotted name, path, selector) of every field, sections flattened."""
    out = []
    for marker, sel in schema.schema.items():
        key = str(marker)
        if isinstance(sel, section):
            out += fields(sel.schema, f"{prefix}{key}.")
        else:
            out.append(
                (f"{prefix}{key}", (*prefix.rstrip(".").split("."), key) if prefix else (key,), sel)
            )
    return out


def with_value(base: dict[str, Any], path: tuple[str, ...], value: Any) -> dict[str, Any]:
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in base.items()}
    target = out
    for part in path[:-1]:
        target = target.setdefault(part, {})
    target[path[-1]] = value
    return out


def defaults(schema: vol.Schema) -> dict[str, Any]:
    """The form as the frontend would first send it: every default filled in."""
    try:
        return dict(schema({}))
    except vol.Invalid:
        return {}


Opener = Callable[[], Any]


async def sweep(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    open_form: Callable[[], Any],
    configure: Callable[[str, dict[str, Any]], Any],
    base: dict[str, Any],
    check_stored: Callable[[HomeAssistant, ConfigEntry], None],
    restore: Callable[[], None],
) -> None:
    """Submit every odd value of every field; every problem found is reported at once."""
    form = await open_form()
    assert form["type"] is FlowResultType.FORM
    schema = form["data_schema"]
    start = {**base, **defaults(schema)}
    problems: list[str] = []
    for name, path, sel in fields(schema):
        for value in odd_values(sel):
            form = await open_form()
            data = with_value(start, path, value)
            where = f"{form['step_id']}.{name} = {value!r:.60}"
            try:
                result = await configure(form["flow_id"], data)
            except InvalidData as err:
                if path[-1] not in str(err.schema_errors) and path[-1] not in str(err):
                    problems.append(f"schema error without the field: {where}: {err}")
                continue
            except Exception as err:
                problems.append(f"exception: {where}: {err!r}")
                continue
            if (
                result["type"] is FlowResultType.FORM
                and not result["errors"]
                and result["step_id"] != form["step_id"]
            ):  # the input is valid and continues with the next step: finish it with its defaults
                result = await configure(result["flow_id"], defaults(result["data_schema"]))
            if result["type"] is FlowResultType.FORM:
                if not result["errors"]:
                    problems.append(f"form again without an error: {where}")
                for lang, translated in TRANSLATED_ERRORS.items():
                    problems += [
                        f"error {key!r} has no {lang} translation: {where}"
                        for key in set(result["errors"].values())
                        if key not in translated
                    ]
                continue
            await hass.async_block_till_done()
            if entry.state is not ConfigEntryState.LOADED:
                problems.append(f"entry does not load: {where}")
            try:
                check_stored(hass, entry)
            except Exception as err:
                problems.append(f"stored invalid value: {where}: {err!r:.150}")
            restore()
            await hass.async_block_till_done()
            if entry.state is not ConfigEntryState.LOADED:
                problems.append(f"entry does not load after restore: {where}")
    assert not problems, "\n".join(problems)


def usable_main(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """What the integration does with the main entry's options must work."""
    for key in settings.defaults(hass):
        settings.get(hass, entry.options, key)
    get = lambda key: settings.get(hass, entry.options, key)  # noqa: E731
    for key in ("hours", "days", "calendar_days", "max_events"):
        assert int(get(key)) >= 1, key
    for key in ("turn_pause", "turn_threshold"):
        float(get(key))
    assert dt_util.parse_time(get("consolidate_at")) is not None
    for key in ("geocoder_url",):
        value = entry.options.get(key)
        assert not value or str(value).startswith(("http://", "https://")), key
    tools_from_entry(hass, entry)
    for row in calendar_rows(entry.options):
        CALENDAR_ROW(row)
    assert isinstance(get("prompts"), dict)
    assert all(isinstance(text, str) and text for text in get("prompts").values())
    assert isinstance(get("display_views"), dict)
    assert get("home_view") in {v.name for v in views_from_entry(entry)}
    assert get("time_format") in ("auto", "12", "24")
    for task in ("memory_task", "display_task"):
        assert get(task) is None or str(get(task)).startswith("ai_task."), task


def usable_device(hass: HomeAssistant, entry: ConfigEntry) -> None:
    options = FeatureOptions.from_entry(entry)
    for value in vars(options).values():
        assert not isinstance(value, float) or math.isfinite(value)


async def main_entry(hass: HomeAssistant) -> MockConfigEntry:
    hass.states.async_set("weather.home", "sunny")
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        version=2,
        options={
            "expert_mode": True,  # the sweep needs every field of every form
            "assistant_tools": tool_rows(
                [{"name": "lamp", "description": "d", "script": "script.lamp"}]
            ),
        },
    )
    entry.add_to_hass(hass)
    hass.states.async_set("script.lamp", "off")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def restorer(hass: HomeAssistant, entry: ConfigEntry) -> Callable[[], None]:
    original = dict(entry.options)

    def restore() -> None:
        hass.config_entries.async_update_entry(entry, options=original)

    return restore


async def options_step(hass, entry, step: str, sub: str | None = None):
    """A settings page (old call shape: `"modules", page`)."""
    return await open_page(hass, entry, sub if step == "modules" else step)


MODULES_MENU = modules_menu(BUNDLED)
MAIN_STEPS = [(step, None) for step in main_menu() if step not in ("modules", "search")] + [
    ("modules", sub) for sub in MODULES_MENU
]


@pytest.mark.parametrize(("step", "sub"), MAIN_STEPS)
async def test_main_options_steps_reject_or_store_valid(hass: HomeAssistant, step, sub) -> None:
    entry = await main_entry(hass)

    async def open_form():
        return await options_step(hass, entry, step, sub)

    async def configure(flow_id, data):
        return await hass.config_entries.options.async_configure(flow_id, data)

    await sweep(hass, entry, open_form, configure, {}, usable_main, restorer(hass, entry))


async def test_device_options_step_rejects_or_stores_valid(hass: HomeAssistant, satellite) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        version=2,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    async def open_form():
        return await hass.config_entries.options.async_init(entry.entry_id)

    async def configure(flow_id, data):
        return await hass.config_entries.options.async_configure(flow_id, data)

    await sweep(hass, entry, open_form, configure, {}, usable_device, restorer(hass, entry))


async def test_device_step_names_a_non_finite_number(hass: HomeAssistant, satellite) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        version=2,
    )
    entry.add_to_hass(hass)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"auto_brightness": {"brightness_max": math.nan}}
    )
    assert result["type"] is FlowResultType.FORM and result["errors"]
    assert entry.options.get("brightness_max") is None


async def test_main_step_names_a_bad_url(hass: HomeAssistant) -> None:
    entry = await main_entry(hass)
    form = await options_step(hass, entry, "modules", "calendars")
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"display_card": {"geocoder_url": "ftp://host"}}
    )
    assert result["errors"] == {"geocoder_url": "invalid_url"}
    assert "geocoder_url" not in entry.options


def suggested(result) -> dict[str, Any]:
    return {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description and "suggested_value" in key.description
    }


async def test_bad_url_shows_the_same_step_with_the_input_kept(hass: HomeAssistant) -> None:
    entry = await main_entry(hass)
    hass.config_entries.async_update_entry(
        entry, options={"weather_entity": "weather.home", "expert_mode": True}
    )
    form = await options_step(hass, entry, "modules", "calendars")
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {
            "display_card": {
                "geocoder_url": "ftp://host",
                "calendar_days": 7,
                "max_events": 3,
                "geocoding": False,
            }
        },
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "calendars"
    assert result["errors"] == {"geocoder_url": "invalid_url"}
    assert "geocoder_url" not in entry.options and "calendar_days" not in entry.options
