"""The speech module of the assistant entry: wrapper STT entities around any speech-to-text."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from ... import settings
from ...const import (
    BACKEND_OPENAI,
    CONF_SPEECH,
    CONF_SPEECH_BACKEND,
    CONF_SPEECH_START_TIMEOUT,
    DOMAIN,
)
from ...end_of_turn import StartTimeout
from ..modules import AssistantModule, ModuleContext, Started
from .entity import ISSUE_BACKEND_MISSING, LongSpeechEntity, SpeechEntity
from .options import OPTIONS


async def _start(ctx: ModuleContext) -> Started:
    hass, entry = ctx.hass, ctx.entry
    seconds = float(settings.get(hass, entry.options, CONF_SPEECH_START_TIMEOUT))
    entry.runtime_data.start_timeout = StartTimeout(seconds)
    ir.async_delete_issue(hass, DOMAIN, ISSUE_BACKEND_MISSING)  # checked again at the next command
    if settings.get(hass, entry.options, CONF_SPEECH_BACKEND) == BACKEND_OPENAI:
        await async_setup_component(hass, "ffmpeg", {})  # the transcription converts with it
    return Started(stt_entities=lambda: [SpeechEntity(hass, entry), LongSpeechEntity(hass, entry)])


async def _off(hass: HomeAssistant) -> None:
    ir.async_delete_issue(hass, DOMAIN, ISSUE_BACKEND_MISSING)


MODULE = AssistantModule("speech", CONF_SPEECH, _start, on_disabled=_off, options=OPTIONS)
