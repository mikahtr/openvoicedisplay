"""The smart-turn module of the assistant entry: loads the end-of-turn model in the background."""

import asyncio
import logging
from typing import Any

import probatio as vol

from .. import settings, smart_turn
from ..const import (
    CONF_SMART_TURN,
    CONF_SPEECH,
    CONF_TURN_PAUSE,
    CONF_TURN_THRESHOLD,
    DOMAIN,
)
from ..end_of_turn import DEFAULT_PAUSE, DEFAULT_THRESHOLD, TurnSettings
from ..flow_helpers import number
from .modules import AssistantModule, ModuleContext, OptionSection, Started, guarded
from .option_form import SectionForm

_LOGGER = logging.getLogger(__name__)
SMART_TURN_RETRIES = (60, 300, 900)  # seconds before each retry of the model download


async def _start(ctx: ModuleContext) -> Started:
    hass, entry = ctx.hass, ctx.entry

    async def load_smart_turn() -> None:
        for delay in SMART_TURN_RETRIES:  # e.g. no network yet right after a power cut
            try:
                model = await smart_turn.async_load(hass)
                break
            except Exception as err:  # retried; the last try below raises
                _LOGGER.warning("Smart Turn model unavailable (%s), retry in %s s", err, delay)
                await asyncio.sleep(delay)
        else:
            model = await smart_turn.async_load(hass)
        entry.runtime_data.turn = TurnSettings(
            model,
            float(settings.get(hass, entry.options, CONF_TURN_PAUSE)),
            float(settings.get(hass, entry.options, CONF_TURN_THRESHOLD)),
        )

    # first start downloads the model: in the background, HA's fixed pause applies until then
    entry.async_create_background_task(
        hass, guarded(hass, "smart_turn", load_smart_turn), f"{DOMAIN} smart turn"
    )
    return Started()


def _voice(form: SectionForm) -> dict[vol.Optional, Any]:
    return {
        **form.switch(CONF_SMART_TURN),
        **form.only_expert(
            {
                **form.field(CONF_TURN_PAUSE, number(0.3, 2.0, 0.05, "s")),
                **form.field(CONF_TURN_THRESHOLD, number(0.5, 1.0, 0.01)),
            }
        ),
    }


async def _validate(form: SectionForm, user_input: dict[str, Any]) -> dict[str, str]:
    """Smart Turn runs inside OpenVoiceDisplay's speech entities: only with the speech module on."""
    speech = user_input.get(CONF_SPEECH, form.get(CONF_SPEECH))
    return (
        {CONF_SMART_TURN: "needs_speech"} if user_input.get(CONF_SMART_TURN) and not speech else {}
    )


OPTIONS = OptionSection(
    "",  # no page of its own
    lambda form: {},
    defaults={
        CONF_SMART_TURN: False,
        CONF_TURN_PAUSE: DEFAULT_PAUSE,
        CONF_TURN_THRESHOLD: DEFAULT_THRESHOLD,
    },
    validate=_validate,
    page_fields={"voice": _voice},
)
MODULE = AssistantModule("smart_turn", CONF_SMART_TURN, _start, options=OPTIONS)
