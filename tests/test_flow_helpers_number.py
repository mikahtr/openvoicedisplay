from homeassistant.helpers import selector

from custom_components.openvoicedisplay.flow_helpers import number, view_select

BOX = selector.NumberSelectorMode.BOX


def test_number_is_a_box_with_range_and_the_default_step() -> None:
    assert number(1, 200).config == {"min": 1, "max": 200, "step": 1, "mode": BOX}
    # an explicit step of 1 is the same selector
    assert (
        number(0, 300, 1, "s").config
        == selector.NumberSelector(
            selector.NumberSelectorConfig(min=0, max=300, step=1, mode=BOX, unit_of_measurement="s")
        ).config
    )


def test_number_keeps_step_and_unit() -> None:
    config = number(0.3, 2.0, 0.05, "s").config
    assert (config["step"], config["unit_of_measurement"]) == (0.05, "s")
    assert number(0, 10, "any", "USD").config["step"] == "any"
    assert "unit_of_measurement" not in number(0, 100, 0.1).config


def test_view_select_offers_the_views_with_translated_names() -> None:
    config = view_select(["clock", "info"]).config
    assert config["options"] == ["clock", "info"]
    assert config["translation_key"] == "view"
    assert config["custom_value"] is False


def test_view_select_keeps_a_stored_name_and_can_allow_new_ones() -> None:
    assert view_select(["clock"], current="gone").config["options"] == ["clock", "gone"]
    assert view_select(["clock"], current="clock").config["options"] == ["clock"]
    assert view_select(["clock"], new=True).config["custom_value"] is True
