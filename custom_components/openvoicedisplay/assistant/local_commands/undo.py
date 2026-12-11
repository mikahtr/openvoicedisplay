"""Undo the last voice command of a satellite ("turn it back on", "undo"): intent
OpenVoiceDisplayUndo
restores what that command changed (command_history), only where the direction fits; anything
else goes on to the LLM."""

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import intent
from homeassistant.helpers.state import async_reproduce_state

from ... import texts
from ...const import NAME
from ..command_history import Command, CommandHistory

INTENT_UNDO = f"{NAME}Undo"
# direction slot of the sentences -> states that count as "on" / "off"
DIRECTIONS = {"on": {"on", "open"}, "off": {"off", "closed"}}


def _to_restore(
    hass: HomeAssistant, command: Command, direction: str, domain: str | None
) -> list[State]:
    """Old states to bring back: all of them, or those the direction turns back on / off
    (only lights when the sentence named them)."""
    wanted = DIRECTIONS.get(direction)
    states = []
    for entity_id, before in command.before.items():
        now = hass.states.get(entity_id)
        if now is None or (domain and before.domain != domain):
            continue
        if wanted is not None and (before.state not in wanted or now.state in wanted):
            continue
        states.append(before)
    return states


class UndoIntentHandler(intent.IntentHandler):
    intent_type = INTENT_UNDO
    description = "Restores what the last voice command of this satellite changed"

    def __init__(self, history: CommandHistory) -> None:
        self._history = history

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        direction = intent_obj.slots.get("direction", {}).get("value", "any")
        domain = intent_obj.slots.get("domain", {}).get("value")
        command = self._history.last(intent_obj.device_id, exclude=intent_obj.context.id)
        states = _to_restore(hass, command, direction, domain) if command else []
        response = intent_obj.create_response()
        if not states:  # nothing fitting: with "prefer local intents" it goes on to the agent
            response.async_set_error(intent.IntentResponseErrorCode.NO_VALID_TARGETS, "")
            return response
        assert command is not None  # states is empty without a command
        await async_reproduce_state(hass, states, context=intent_obj.context)
        command.undone = True
        # like HA's own commands: targets all in the satellite's area -> acknowledge tone, no speech
        response.async_set_states([hass.states.get(s.entity_id) or s for s in states])
        response.async_set_speech(texts.text(intent_obj.language, f"undo.{direction}"))
        return response
