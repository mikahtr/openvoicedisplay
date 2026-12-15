"""OpenVoiceDisplay's own stop sentences ("stop", "timer off", "alarm off", "reminder off"),
registered
as sentence triggers through Home Assistant's public trigger helper (the same `conversation`
trigger an automation uses), so no sentence file is needed.

HA runs sentence triggers before the pipeline's conversation agent unless that agent is
the built-in one, which checks them itself first. So an LLM agent never sees these sentences.
The triggers also come before HA's own sentence for "cancel timer" and before the user's custom
sentences. The sentences of every language of OpenVoiceDisplay's texts are registered together
(HA matches triggers in any language); the callback answers in the language of the turn.

The triggers exist only while something rings or a reminder awaits its "ok" (`TriggerWindow`), so
the rest of the time HA behaves as without OpenVoiceDisplay. They hear every satellite: for a
device that
is not an OpenVoiceDisplay device, or when nothing of OpenVoiceDisplay's acts, the callback gives
the sentence to
the turn's agent and speaks its answer. A trigger cannot hand the sentence back to the pipeline,
so the callback asks that agent itself (`conversation.async_converse`, a new conversation).
"""

import inspect
import logging
from datetime import timedelta
from functools import partial
from typing import Any

from homeassistant.components import conversation
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, Context, Event, HomeAssistant, callback
from homeassistant.helpers import chat_session
from homeassistant.helpers.script import ScriptRunResult
from homeassistant.helpers.trigger import (
    async_initialize_triggers,
    async_validate_trigger_config,
)
from homeassistant.util import dt as dt_util

from .. import resources, texts
from ..const import DOMAIN
from ..data import entry_for_device
from .engine import ENGINE
from .ha_handler import has_ringer
from .models import Status
from .reminders import ACK_WINDOW
from .stop import async_stop_spoken
from .trigger_window import TriggerWindow

_LOGGER = logging.getLogger(__name__)
TARGETS = ("plain", "timer", "alarm", "reminder")  # "plain": no target, the stop of music too
CONFIRM = ("confirm",)  # "ok" after a reminder: its own window, only while a reminder awaits it
# Some satellites (upstream VACA) end the ringing at the wake word, so the "stop" said after it
# arrives only once speech recognition is done, which can take several seconds. Inside the window
# a "stop" with nothing left to stop stays silent instead of reaching the agent.
STOP_LINGER = timedelta(seconds=15)
# from HA 2026.12 a chat session is opened for a user or, like a satellite does, for none (None)
NO_USER: dict[str, Any] = (
    {"context": None}
    if "context" in inspect.signature(chat_session.async_get_chat_session).parameters
    else {}
)


def sentences(target: str) -> list[str]:
    """The sentences of a target in all languages, without duplicates."""
    found: dict[str, None] = {}
    for language in sorted(resources.languages("texts")):
        for line in texts.text(language, f"stop.sentences.{target}").splitlines():
            found[line] = None
    return list(found)


def _log(level: int, message: str, **kwargs: Any) -> None:
    _LOGGER.log(level, message)


async def _heard(hass: HomeAssistant, target: str, variables: dict[str, Any]) -> ScriptRunResult:
    trigger = variables["trigger"]
    language = trigger["user_input"].get("language") or hass.config.language
    device_id = trigger["device_id"]
    speech = None
    # typed input has no device: the last used OpenVoiceDisplay device answers
    if not device_id or entry_for_device(hass, device_id):
        speech = await async_stop_spoken(
            hass, device_id, language, "" if target == "plain" else target
        )
    if not speech:  # not ours, or nothing of ours acted: as if OpenVoiceDisplay were not here
        speech = await _hand_over(hass, trigger, language)
    return ScriptRunResult(speech, None, {})


async def _hand_over(hass: HomeAssistant, trigger: dict[str, Any], language: str) -> str:
    """What the turn's own conversation agent says to the sentence. The conversation is new
    (`conversation_id=None`): the turn's chat log is not touched. The built-in agent would find
    our trigger again, so it answers through its intents only (no sentence triggers)."""
    agent_id = trigger["user_input"].get("agent_id") or conversation.HOME_ASSISTANT_AGENT
    if agent_id != conversation.HOME_ASSISTANT_AGENT:
        result = await conversation.async_converse(
            hass,
            trigger["sentence"],
            None,
            Context(),
            language,
            agent_id,
            trigger["device_id"],
            trigger["satellite_id"],
        )
        return result.response.speech.get("plain", {}).get("speech", "")
    user_input = conversation.ConversationInput(
        text=trigger["sentence"],
        context=Context(),
        conversation_id=None,
        device_id=trigger["device_id"],
        satellite_id=trigger["satellite_id"],
        language=language,
        agent_id=agent_id,
    )
    with (
        chat_session.async_get_chat_session(hass, None, **NO_USER) as session,
        conversation.async_get_chat_log(hass, session, user_input) as chat_log,
    ):
        response = await conversation.async_handle_intents(hass, user_input, chat_log)
    return response.speech.get("plain", {}).get("speech", "") if response else ""


async def _register(
    hass: HomeAssistant, targets: tuple[str, ...], configs: list[dict[str, Any]]
) -> CALLBACK_TYPE | None:
    validated = await async_validate_trigger_config(hass, configs)
    unsubs: list[CALLBACK_TYPE] = []
    for config, target in zip(validated, targets, strict=True):
        action = partial(_heard, hass, target)
        unsub = await async_initialize_triggers(
            hass, [config], action, DOMAIN, f"{DOMAIN} stop sentences", _log
        )
        if unsub:
            unsubs.append(unsub)

    @callback
    def unregister() -> None:
        for unsub in unsubs:
            unsub()

    return unregister


def _awaits_ok(hass: HomeAssistant) -> bool:
    now = dt_util.utcnow()
    return any(
        has_ringer(hass, t.device_id)
        and t.announced is not None
        and now - t.announced <= ACK_WINDOW
        for t in hass.data[ENGINE].list()
    )


def _wanted(hass: HomeAssistant) -> bool:
    """Something of OpenVoiceDisplay rings, or a reminder was just announced and awaits its "ok"."""
    return _awaits_ok(hass) or any(
        t.status is Status.RINGING and has_ringer(hass, t.device_id)
        for t in hass.data[ENGINE].list()
    )


@callback
def async_setup(hass: HomeAssistant) -> None:
    """Register the stop triggers while something rings (needs Assist: `conversation`)."""
    if "conversation" not in hass.config.components:  # no Assist: nothing to hear a sentence
        return

    # the sentences are read once, here: a window opens at the moment something rings
    def configs(targets: tuple[str, ...]) -> list[dict[str, Any]]:
        return [{"platform": "conversation", "command": sentences(t)} for t in targets]

    windows = [
        TriggerWindow(
            hass,
            partial(_register, hass, TARGETS, configs(TARGETS)),
            partial(_wanted, hass),
            STOP_LINGER,
        ),
        TriggerWindow(
            hass, partial(_register, hass, CONFIRM, configs(CONFIRM)), partial(_awaits_ok, hass)
        ),
    ]
    engine = hass.data[ENGINE]

    @callback
    def check(_device_id: str | None) -> None:
        for window in windows:
            window.check()

    unsub = engine.add_listener(check)

    @callback
    def stop(_event: Event) -> None:
        unsub()
        for window in windows:
            window.close()

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop)
    check(None)
