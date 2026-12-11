"""Options of the display-agent module."""

from typing import Any

import probatio as vol
from homeassistant.helpers import selector

from ...display.views import views_from_entry
from ...flow_helpers import optional
from ..modules import OptionSection
from ..option_form import SectionForm, text
from ..option_rows import view_rules_error, view_rules_selector
from .const import (
    CONF_DISPLAY_AGENT,
    CONF_DISPLAY_CATALOG,
    CONF_DISPLAY_NOTES,
    CONF_DISPLAY_TASK,
    CONF_TOOL_VIEWS,
)


def _fields(form: SectionForm) -> dict[vol.Optional, Any]:
    options = form.options
    return {
        **form.switch(CONF_DISPLAY_AGENT),
        optional(CONF_DISPLAY_NOTES, options.get(CONF_DISPLAY_NOTES)): text(multiline=True),
        **form.only_expert(
            {
                optional(CONF_DISPLAY_CATALOG, options.get(CONF_DISPLAY_CATALOG)): (
                    selector.TextSelector()
                ),
                vol.Optional(
                    CONF_TOOL_VIEWS, default=list(options.get(CONF_TOOL_VIEWS) or [])
                ): view_rules_selector([v.name for v in views_from_entry(form.entry)]),
            }
        ),
    }


async def _validate(form: SectionForm, user_input: dict[str, Any]) -> dict[str, str]:
    if form.expert and (error := view_rules_error(user_input.get(CONF_TOOL_VIEWS) or [])):
        return {CONF_TOOL_VIEWS: error}
    return {}


OPTIONS = OptionSection(
    "display_agent",
    _fields,
    defaults={
        CONF_DISPLAY_AGENT: False,
        CONF_DISPLAY_NOTES: "",
        CONF_DISPLAY_TASK: None,
        CONF_DISPLAY_CATALOG: None,
        CONF_TOOL_VIEWS: [],
    },
    validate=_validate,
    ai_tasks=(CONF_DISPLAY_TASK,),
    editable_prompts={
        "display_agent_intro": False,
        "display_agent_pattern": False,
        "display_agent_outro": False,
    },
)
