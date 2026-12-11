"""Options of the local-commands module."""

from typing import Any

import probatio as vol

from ..modules import OptionSection
from ..option_form import SectionForm
from .const import CONF_LOCAL_COMMANDS


def _fields(form: SectionForm) -> dict[vol.Optional, Any]:
    return form.switch(CONF_LOCAL_COMMANDS)


OPTIONS = OptionSection("local_commands", _fields, defaults={CONF_LOCAL_COMMANDS: False})
