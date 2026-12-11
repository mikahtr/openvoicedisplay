"""What a module's option section sees while its form is built and checked: the stored options,
the expert mode and the field helpers every section uses."""

from collections.abc import Mapping
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from .. import settings
from ..const import CONF_EXPERT, CONF_LANGUAGE, CONF_PROMPTS
from ..flow_helpers import optional
from ..prompts import is_valid_replacement, prompt

PROMPT_FIELD = "prompt_"  # + the prompt's name: the full built-in text in the expert forms
PROMPT_SECTION = "prompt_texts"  # folded section that holds the prompt fields


def text(multiline: bool = False) -> selector.TextSelector:
    return selector.TextSelector(selector.TextSelectorConfig(multiline=multiline))


class SectionForm:
    """The main entry as the options flow sees it."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.options: Mapping[str, Any] = entry.options

    @property
    def expert(self) -> bool:
        return bool(self.get(CONF_EXPERT))

    def get(self, key: str) -> Any:
        return settings.get(self.hass, self.options, key)

    def field(self, key: str, field_selector: selector.Selector) -> dict[vol.Optional, Any]:
        """A field that shows the current value (stored or default) of the option."""
        return {vol.Optional(key, default=self.get(key)): field_selector}

    def switch(self, key: str) -> dict[vol.Optional, Any]:
        """The on/off switch of a module."""
        return self.field(key, selector.BooleanSelector())

    def only_expert(self, fields: dict[vol.Optional, Any]) -> dict[vol.Optional, Any]:
        """Fields that a normal user never needs: in the form only in expert mode."""
        return fields if self.expert else {}

    def task(self, key: str) -> dict[vol.Optional, Any]:
        """AI task entity of a module (provider, model and tier are its settings); empty = HA's
        preferred AI task entity."""
        return {
            optional(key, self.options.get(key)): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="ai_task")
            )
        }

    def keep(self, user_input: dict[str, Any], key: str) -> None:
        """A secret left empty keeps the stored one (secrets are never sent to the browser)."""
        if not user_input.get(key) and self.options.get(key):
            user_input[key] = self.options[key]

    def prompt_fields(self, names: Mapping[str, bool]) -> dict[vol.Optional, Any]:
        """Expert: the full text of each prompt, prefilled with the one in use (the built-in
        text unless it was replaced)."""
        if not self.expert:
            return {}
        language = self.get(CONF_LANGUAGE)
        own = self.options.get(CONF_PROMPTS) or {}
        fields = {
            vol.Optional(
                f"{PROMPT_FIELD}{name}", default=own.get(name) or prompt(language, name)
            ): text(multiline=True)
            for name in names
        }
        if not fields:
            return {}
        # long texts: in a section that starts folded
        return {vol.Optional(PROMPT_SECTION): section(vol.Schema(fields), {"collapsed": True})}

    def store_prompts(
        self, user_input: dict[str, Any], names: Mapping[str, bool], errors: dict[str, str]
    ) -> None:
        """Moves the prompt fields into the option `prompts`: only texts that differ from the
        built-in one are kept, an empty field means the built-in text again."""
        if not self.expert:
            return
        user_input.update(user_input.pop(PROMPT_SECTION, None) or {})
        language = self.get(CONF_LANGUAGE)
        stored = dict(self.options.get(CONF_PROMPTS) or {})
        for name, filled in names.items():
            value = str(user_input.get(f"{PROMPT_FIELD}{name}") or "").strip()
            if not value or value == prompt(language, name).strip():
                stored.pop(name, None)
            elif is_valid_replacement(language, name, value, filled):
                stored[name] = value
            else:
                errors[f"{PROMPT_FIELD}{name}"] = "invalid_prompt"
                errors["base"] = (
                    "invalid_prompt"  # also above the form: the field is in a folded section
                )
        if not errors:
            for name in names:
                user_input.pop(f"{PROMPT_FIELD}{name}", None)
            user_input[CONF_PROMPTS] = stored
