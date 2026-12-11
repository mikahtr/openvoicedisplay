from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.assistant.option_form import SectionForm
from custom_components.openvoicedisplay.const import CONF_DAYS, DOMAIN


def test_field_shows_the_stored_value_and_falls_back_to_the_default(hass: HomeAssistant) -> None:
    box = selector.BooleanSelector()
    stored = SectionForm(hass, MockConfigEntry(domain=DOMAIN, options={CONF_DAYS: 3}))
    ((key, value),) = stored.field(CONF_DAYS, box).items()
    assert (key.schema, key.default(), value) == (CONF_DAYS, 3, box)
    fresh = SectionForm(hass, MockConfigEntry(domain=DOMAIN, options={}))
    ((key, _),) = fresh.field(CONF_DAYS, box).items()
    assert key.default() == fresh.get(CONF_DAYS)
