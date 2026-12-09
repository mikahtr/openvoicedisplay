"""Options of the costs module."""

from typing import Any

import probatio as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector

from ..ai.pricing import (
    DEFAULT_PRICE_MINUTE,
    DEFAULT_PRICE_WEB_SEARCH,
    checked_prices,
)
from ..assistant.modules import OptionSection
from ..assistant.option_form import SectionForm
from ..const import CONF_PRICE_WEB_SEARCH
from ..flow_helpers import RowsSelector, number
from .const import (
    CONF_COST_LIMIT,
    CONF_COST_NOTICE,
    CONF_COST_SAVE,
    CONF_COST_STOP,
    CONF_COSTS,
    CONF_PRICE_MINUTE,
    CONF_PRICES,
    COST_CURRENCY,
)

# integrations whose LLM entities report token counts (written into the conversation trace)
USAGE_REPORTING = ("openai_conversation", "anthropic", "google_generative_ai_conversation", "cloud")


def _costs(hass: HomeAssistant) -> bool:
    """Cost accounting is on by default only where a provider reports usage."""
    return any(hass.config_entries.async_entries(domain) for domain in USAGE_REPORTING)


def _amounts(form: SectionForm) -> dict[vol.Optional, Any]:
    def field(key: str, selector_: Any) -> dict[vol.Optional, Any]:
        return {**form.field(key, selector_)}

    amount: selector.ObjectSelectorField = {
        "selector": {"number": {"min": 0, "step": "any", "mode": "box"}}
    }
    rows = RowsSelector(
        selector.ObjectSelectorConfig(
            multiple=True,
            label_field="model",
            translation_key="prices",
            fields={
                "model": {"selector": {"text": {}}, "required": True},
                "input": {**amount, "required": True},
                "cached": amount,
                "output": {**amount, "required": True},
            },
        )
    )
    return {
        **field(CONF_COST_NOTICE, number(1, 1000, 1, "%")),
        **field(CONF_COST_SAVE, number(1, 1000, 1, "%")),
        **field(CONF_COST_STOP, number(1, 1000, 1, "%")),
        **field(CONF_PRICES, rows),
        **field(CONF_PRICE_MINUTE, number(0, 10, "any", COST_CURRENCY)),
        **field(CONF_PRICE_WEB_SEARCH, number(0, 10, "any", COST_CURRENCY)),
    }


def _limit(form: SectionForm) -> dict[vol.Optional, Any]:
    """On the assistant page: the switch and the daily limit; the levels and prices are expert
    fields of the advanced page."""
    return {
        **form.switch(CONF_COSTS),
        **form.field(CONF_COST_LIMIT, number(0.1, 1000, 0.1, COST_CURRENCY)),
    }


async def _validate(form: SectionForm, user_input: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    levels: list[Any] = [
        user_input.get(k) for k in (CONF_COST_NOTICE, CONF_COST_SAVE, CONF_COST_STOP)
    ]
    if not 0 < levels[0] < levels[1] < levels[2]:
        errors["base"] = "cost_levels_order"
    if CONF_PRICES in user_input:
        if (checked := checked_prices(user_input[CONF_PRICES])) is None:
            errors[CONF_PRICES] = "invalid_prices"
        else:
            user_input[CONF_PRICES] = checked
    return errors


OPTIONS = OptionSection(
    "",  # no page of its own
    lambda form: {},
    assistant_fields=_limit,
    advanced_fields=_amounts,
    defaults={
        CONF_COSTS: _costs,
        CONF_COST_LIMIT: 1.0,  # USD per day; a typical day costs 0.03-0.25 USD
        CONF_COST_NOTICE: 50,  # percent of the limit
        CONF_COST_SAVE: 75,
        CONF_COST_STOP: 100,  # (was 3M tokens)
        CONF_PRICES: [],
        CONF_PRICE_MINUTE: DEFAULT_PRICE_MINUTE,
        CONF_PRICE_WEB_SEARCH: DEFAULT_PRICE_WEB_SEARCH,
    },
    validate=_validate,
)
