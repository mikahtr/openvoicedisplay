"""Options of the good-night module."""

from typing import Any

import probatio as vol
from homeassistant.helpers import selector

from ...flow_helpers import number
from ..modules import OptionSection
from ..option_form import SectionForm
from .const import (
    CONF_GOOD_NIGHT,
    CONF_GOOD_NIGHT_LIGHTS,
    CONF_LEAD_ONLINE,
    CONF_LEAD_PLACE,
    CONF_LEAD_UNKNOWN,
    CONF_LIGHTS_FROM,
    CONF_LIGHTS_UNTIL,
    CONF_NO_ALARM_AFTER,
    CONF_WAKE_EARLIEST,
)


def _fields(form: SectionForm) -> dict[vol.Optional, Any]:
    minutes = number(0, 600, unit="min")
    return {
        **form.switch(CONF_GOOD_NIGHT),
        **form.field(CONF_NO_ALARM_AFTER, selector.TimeSelector()),
        **form.field(CONF_WAKE_EARLIEST, selector.TimeSelector()),
        **form.field(CONF_LEAD_ONLINE, minutes),
        **form.field(CONF_LEAD_UNKNOWN, minutes),
        **form.field(CONF_LEAD_PLACE, minutes),
        **form.field(CONF_GOOD_NIGHT_LIGHTS, selector.BooleanSelector()),
        **form.field(CONF_LIGHTS_FROM, selector.TimeSelector()),
        **form.field(CONF_LIGHTS_UNTIL, selector.TimeSelector()),
    }


OPTIONS = OptionSection(
    "good_night",
    _fields,
    defaults={
        CONF_GOOD_NIGHT: False,
        CONF_NO_ALARM_AFTER: "13:00:00",  # from this time on a first appointment gets no alarm
        CONF_WAKE_EARLIEST: "05:00:00",  # no alarm is suggested before this time
        CONF_LEAD_ONLINE: 60,  # minutes before an online appointment
        CONF_LEAD_UNKNOWN: 120,
        CONF_LEAD_PLACE: 150,
        CONF_GOOD_NIGHT_LIGHTS: True,
        CONF_LIGHTS_FROM: "21:00:00",
        CONF_LIGHTS_UNTIL: "03:00:00",
    },
)
