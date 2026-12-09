"""View configuration parsing."""

import pytest
import voluptuous as vol

from custom_components.openvoicedisplay.display.views import ViewConfig, parse_views


def test_parse_views() -> None:
    views = parse_views(
        [
            {
                "name": "clock",
                "card": {"type": "custom:my-clock-card"},
                "module": "/local/my/clock.js",
            },
            {"name": "webpage", "card": {"type": "iframe", "url": "{{url}}"}},
        ]
    )
    assert views == [
        ViewConfig("clock", {"type": "custom:my-clock-card"}, "/local/my/clock.js"),
        ViewConfig("webpage", {"type": "iframe", "url": "{{url}}"}, None),
    ]


@pytest.mark.parametrize(
    "raw",
    [
        "clock",
        [{"name": "clock"}],
        [{"name": "", "card": {"type": "x"}}],
        [{"name": "a", "card": {"type": "x"}}, {"name": "a", "card": {"type": "y"}}],
    ],
)
def test_parse_views_rejects(raw) -> None:
    with pytest.raises(vol.Invalid):
        parse_views(raw)


def test_empty_is_the_default_views() -> None:
    """Shipped cards, view names = card names, plus list and webpage."""
    views = parse_views(None)
    assert parse_views([]) == views
    assert [v.name for v in views] == [
        "clock", "alarm", "info", "weather", "calendar", "music", "visual", "list", "webpage",
    ]  # fmt: skip
    assert views[0] == ViewConfig("clock", {"type": "builtin:clock"})
    assert views[6].card == {"type": "builtin:visual"}
    assert views[7].card == {"type": "todo-list", "entity": "{{entity}}"}
    assert views[8].card == {"type": "iframe", "url": "{{url}}", "aspect_ratio": "62.5%"}


def test_explicit_views_replace_the_defaults() -> None:
    views = parse_views([{"name": "clock", "card": {"type": "builtin:clock", "ui_scale": 1.2}}])
    assert views == [ViewConfig("clock", {"type": "builtin:clock", "ui_scale": 1.2})]


def test_unknown_builtin_card_is_invalid() -> None:
    with pytest.raises(vol.Invalid):
        parse_views([{"name": "clock", "card": {"type": "builtin:uhr"}}])  # german-ok


def test_default_option_views_exist() -> None:
    """alarm_view, local_answer_view, list_view, answer_view defaults name default views."""
    from custom_components.openvoicedisplay.const import DEFAULT_ANSWER_VIEW, DEFAULT_HOME_VIEW
    from custom_components.openvoicedisplay.features import DEFAULTS

    names = {v.name for v in parse_views(None)}
    assert {DEFAULT_HOME_VIEW, DEFAULT_ANSWER_VIEW} <= names
    assert {DEFAULTS["alarm_view"], DEFAULTS["local_answer_view"], DEFAULTS["list_view"]} <= names


def test_answer_views_by_card_type() -> None:
    from custom_components.openvoicedisplay.display.controller import answer_kind
    from custom_components.openvoicedisplay.display.views import parse_views

    views = parse_views(
        [
            {"name": "text", "card": {"type": "builtin:info"}},
            {"name": "picture", "card": {"type": "builtin:visual"}},
            {"name": "info", "card": {"type": "custom:my-info-card"}},
            {"name": "display", "card": {"type": "custom:my-display-card"}},
            {"name": "clock", "card": {"type": "builtin:clock"}},
        ]
    )
    assert [answer_kind(views, v) for v in ("text", "picture", "info", "display", "clock")] == [
        "text",
        "visual",
        None,
        None,
        None,
    ]


def _main_with_views(hass, *views):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain="openvoicedisplay",
        unique_id="assistant",
        options={"views": list(views)} if views else {},
    )
    entry.add_to_hass(hass)
    return entry


def test_views_from_entry_without_rows_are_the_defaults(hass) -> None:
    from custom_components.openvoicedisplay.display.views import views_from_entry

    assert views_from_entry(None) == parse_views(None)
    assert views_from_entry(_main_with_views(hass)) == parse_views(None)


def test_view_rows_override_in_place_and_append(hass) -> None:
    from custom_components.openvoicedisplay.display.views import views_from_entry

    entry = _main_with_views(
        hass,
        {"name": "board", "card": {"type": "custom:board-card"}, "module": "/local/board.js"},
        {"name": "clock", "card": {"type": "builtin:clock", "ui_scale": 1.2}},
        {"name": "board2", "card": {"type": "iframe", "url": "x"}},
    )
    views = views_from_entry(entry)
    assert [v.name for v in views] == [
        "clock", "alarm", "info", "weather", "calendar", "music", "visual", "list", "webpage",
        "board", "board2",
    ]  # fmt: skip
    assert views[0] == ViewConfig("clock", {"type": "builtin:clock", "ui_scale": 1.2})
    assert views[9] == ViewConfig("board", {"type": "custom:board-card"}, "/local/board.js")


def test_view_overrides_keep_only_what_differs_from_the_shipped_views() -> None:
    from custom_components.openvoicedisplay.display.views import DEFAULT_VIEWS, view_overrides

    views = parse_views(
        [
            DEFAULT_VIEWS[0],
            {"name": "alarm", "card": {"type": "builtin:alarm", "x": 1}},
            {"name": "board", "card": {"type": "custom:b"}, "module": "/local/b.js"},
        ]
    )
    assert view_overrides(views) == [
        {"name": "alarm", "card": {"type": "builtin:alarm", "x": 1}},
        {"name": "board", "card": {"type": "custom:b"}, "module": "/local/b.js"},
    ]
    assert view_overrides(parse_views(None)) == []
