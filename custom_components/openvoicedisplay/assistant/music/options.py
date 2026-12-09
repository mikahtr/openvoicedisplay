"""Options of the music module."""

from typing import Any

import probatio as vol

from ..modules import OptionSection
from ..option_form import SectionForm
from .const import CONF_MUSIC


def _fields(form: SectionForm) -> dict[vol.Optional, Any]:
    return form.switch(CONF_MUSIC)


OPTIONS = OptionSection("music", _fields, defaults={CONF_MUSIC: False})
