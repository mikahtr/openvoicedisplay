"""Options of the memory module."""

from typing import Any

import probatio as vol
from homeassistant.helpers import selector

from ...flow_helpers import optional
from ..modules import OptionSection
from ..option_form import SectionForm, text
from .const import (
    CONF_CONSOLIDATE_AT,
    CONF_EMBEDDINGS,
    CONF_MEMORY,
    CONF_MEMORY_NOTES,
    CONF_MEMORY_TASK,
    CONF_OLLAMA_MODEL,
    DEFAULT_CONSOLIDATE_AT,
    OLLAMA_EMBEDDING_MODELS_URL,
)
from .embeddings import DEFAULT_OLLAMA_MODEL, EMBEDDING_CHOICES


def _fields(form: SectionForm) -> dict[vol.Optional, Any]:
    return {
        **form.switch(CONF_MEMORY),
        optional(CONF_MEMORY_NOTES, form.options.get(CONF_MEMORY_NOTES)): text(multiline=True),
        **form.only_expert(
            {
                **form.field(CONF_CONSOLIDATE_AT, selector.TimeSelector()),
            }
        ),
    }


def _related(form: SectionForm) -> dict[vol.Optional, Any]:
    """On the assistant page while the memory is on: which AI finds related memories."""
    if not form.get(CONF_MEMORY):
        return {}
    return {
        **form.field(
            CONF_EMBEDDINGS,
            selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=list(EMBEDDING_CHOICES),
                    translation_key="memory_embeddings",
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
        ),
        **form.only_expert({**form.field(CONF_OLLAMA_MODEL, text())}),
    }


OPTIONS = OptionSection(
    "memory",
    _fields,
    defaults={
        CONF_MEMORY: False,
        CONF_MEMORY_NOTES: "",
        CONF_MEMORY_TASK: None,
        CONF_CONSOLIDATE_AT: DEFAULT_CONSOLIDATE_AT,
        CONF_EMBEDDINGS: "auto",
        CONF_OLLAMA_MODEL: DEFAULT_OLLAMA_MODEL,
    },
    assistant_fields=_related,
    placeholders=lambda _form: {"ollama_models_url": OLLAMA_EMBEDDING_MODELS_URL},
    ai_tasks=(CONF_MEMORY_TASK,),
    editable_prompts={
        "memory_extract": True,
        "memory_consolidate": True,
        "memory_not_remember": True,
        "memory_sensitive": True,
    },
)
