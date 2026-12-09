"""Options of the web-search module."""

from typing import Any

import probatio as vol
from homeassistant.helpers import selector

from ...const import CONF_SEARCH_AGENT, CONF_SEARCH_TOOL, CONF_TAVILY_KEY
from ...flow_helpers import entity, number, optional
from ..modules import Need, OptionSection
from ..option_form import SectionForm, text
from .const import (
    CONF_SEARCH_FALLBACK_AGENT,
    CONF_SEARCH_LIMIT,
    CONF_SEARCH_NOTES,
    CONF_WEB_SEARCH,
    TAVILY_SIGNUP_URL,
)


def _fields(form: SectionForm) -> dict[vol.Optional, Any]:
    options = form.options
    return {
        **form.switch(CONF_WEB_SEARCH),
        # never sent to the browser; left empty it keeps the stored one
        vol.Optional(CONF_TAVILY_KEY): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        ),
        optional(CONF_SEARCH_NOTES, options.get(CONF_SEARCH_NOTES)): text(multiline=True),
        **form.only_expert(
            {
                **form.field(CONF_SEARCH_LIMIT, number(1, 1000)),
                optional(CONF_SEARCH_FALLBACK_AGENT, options.get(CONF_SEARCH_FALLBACK_AGENT)): (
                    entity("conversation")
                ),
                optional(CONF_SEARCH_TOOL, options.get(CONF_SEARCH_TOOL)): selector.TextSelector(),
            }
        ),
    }


async def _validate(form: SectionForm, user_input: dict[str, Any]) -> dict[str, str]:
    form.keep(user_input, CONF_TAVILY_KEY)
    return {}


def _needs(form: SectionForm, user_input: dict[str, Any]) -> Need | None:
    """No source (agent, Tavily key, fallback agent): the search agent is chosen on the
    assistant page."""
    fallback = (
        user_input.get(CONF_SEARCH_FALLBACK_AGENT)
        if form.expert
        else form.options.get(CONF_SEARCH_FALLBACK_AGENT)
    )
    if not (user_input.get(CONF_TAVILY_KEY) or fallback or form.options.get(CONF_SEARCH_AGENT)):
        return Need("needs_search_source", "assistant")
    return None


OPTIONS = OptionSection(
    "web_search",
    _fields,
    defaults={
        CONF_WEB_SEARCH: False,
        CONF_SEARCH_NOTES: "",
        CONF_SEARCH_AGENT: None,
        CONF_SEARCH_FALLBACK_AGENT: None,
        CONF_SEARCH_LIMIT: 25,
        CONF_SEARCH_TOOL: None,
        CONF_TAVILY_KEY: None,
    },
    validate=_validate,
    needs=_needs,
    agents=(CONF_SEARCH_AGENT,),
    secret_keys=frozenset({CONF_TAVILY_KEY}),
    placeholders=lambda _form: {"tavily_signup_url": TAVILY_SIGNUP_URL},
    editable_prompts={"web_search_instruction": False},
)
