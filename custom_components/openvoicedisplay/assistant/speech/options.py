"""Options of the speech module: on the voice page."""

from typing import Any

import probatio as vol
from homeassistant.helpers import selector

from ...const import (
    BACKEND_AUTO,
    BACKEND_OPENAI,
    CONF_SPEECH,
    CONF_SPEECH_BACKEND,
    CONF_SPEECH_KEYWORDS,
    CONF_SPEECH_MAX_SECONDS,
    CONF_SPEECH_MODEL,
    CONF_SPEECH_PROMPT,
    CONF_SPEECH_START_TIMEOUT,
    DEFAULT_SPEECH_MAX_SECONDS,
    DEFAULT_SPEECH_MODEL,
)
from ...end_of_turn import DEFAULT_START_TIMEOUT
from ...flow_helpers import number, optional
from ..modules import Need, OptionSection
from ..option_form import SectionForm
from .backend import candidates


def _backend_select(form: SectionForm) -> selector.SelectSelector:
    """Automatic, OpenAI streaming (translated by the selector) and every usable STT entity (the
    chosen one, even if gone)."""
    names = {e.entity_id: e.name or e.entity_id for e in candidates(form.hass)}
    chosen = form.get(CONF_SPEECH_BACKEND)
    if chosen not in (BACKEND_AUTO, BACKEND_OPENAI):
        names.setdefault(chosen, chosen)
    # the two fixed ones are named by the translation; the label is only their fallback
    options = [
        selector.SelectOptionDict(value=BACKEND_AUTO, label=BACKEND_AUTO),
        selector.SelectOptionDict(value=BACKEND_OPENAI, label=BACKEND_OPENAI),
        *(selector.SelectOptionDict(value=i, label=str(n)) for i, n in names.items()),
    ]
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=options,
            translation_key="speech_backend",
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def _voice(form: SectionForm) -> dict[vol.Optional, Any]:
    options = form.options
    openai = form.get(CONF_SPEECH_BACKEND) == BACKEND_OPENAI
    return {
        **form.switch(CONF_SPEECH),
        **form.field(CONF_SPEECH_BACKEND, _backend_select(form)),
        **form.only_expert(
            {
                **(
                    {
                        vol.Optional(
                            CONF_SPEECH_MODEL,
                            default=options.get(CONF_SPEECH_MODEL, DEFAULT_SPEECH_MODEL),
                        ): selector.TextSelector(),
                        optional(CONF_SPEECH_PROMPT, options.get(CONF_SPEECH_PROMPT)): (
                            selector.TextSelector()
                        ),
                        **form.field(
                            CONF_SPEECH_KEYWORDS,
                            selector.TextSelector(selector.TextSelectorConfig(multiple=True)),
                        ),
                    }
                    if openai
                    else {}
                ),
                **form.field(CONF_SPEECH_START_TIMEOUT, number(0, 15, 0.5, "s")),
                **form.field(CONF_SPEECH_MAX_SECONDS, number(15, 120, 5, "s")),
            }
        ),
    }


def _needs(form: SectionForm, user_input: dict[str, Any]) -> Need | None:
    """Only something outside OpenVoiceDisplay can fix these: an OpenAI integration, or any STT
    entity."""
    backend = user_input.get(CONF_SPEECH_BACKEND, BACKEND_AUTO)
    if backend == BACKEND_OPENAI and not form.hass.config_entries.async_loaded_entries(
        "openai_conversation"
    ):
        return Need("needs_openai")
    if backend == BACKEND_AUTO and not candidates(form.hass):
        return Need("no_speech_backend")
    return None


OPTIONS = OptionSection(
    "",  # no page of its own
    lambda form: {},
    defaults={
        CONF_SPEECH: False,
        CONF_SPEECH_BACKEND: BACKEND_AUTO,
        CONF_SPEECH_MAX_SECONDS: DEFAULT_SPEECH_MAX_SECONDS,
        CONF_SPEECH_MODEL: DEFAULT_SPEECH_MODEL,
        CONF_SPEECH_PROMPT: "",
        CONF_SPEECH_KEYWORDS: [],
        CONF_SPEECH_START_TIMEOUT: DEFAULT_START_TIMEOUT,
    },
    needs=_needs,
    page_fields={"voice": _voice},
)
