"""What each voice command changed, per satellite device.

Home Assistant gives every satellite run a fresh context: the satellite's own state change
("listening") carries it, and so does every state change the command causes, whether a local
intent or the LLM's tools made it. So the devices one command really changed, and their state
before, are known exactly (a turn-off of a whole room lists lights that were already off as
targets; those are not changes). Used by the undo command and as ``last_command`` in the prompt
tail. In memory only."""

from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.const import EVENT_STATE_CHANGED, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

MAX_AGE = timedelta(minutes=10)
KEEP_PER_DEVICE = 5
KEEP_RUNS = 50


@dataclass
class Command:
    context_id: str
    time: datetime
    before: dict[str, State] = field(default_factory=dict)  # first old state per entity
    undone: bool = False


class CommandHistory:
    """Per satellite device the last commands and what each of them changed."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._device_of: OrderedDict[str, str] = OrderedDict()  # run context id -> device id
        self._commands: dict[str, deque[Command]] = {}

    def start(self) -> CALLBACK_TYPE:
        return self._hass.bus.async_listen(EVENT_STATE_CHANGED, self._on_state_changed)

    @callback
    def _on_state_changed(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        old, new = event.data["old_state"], event.data["new_state"]
        context = event.context
        if entity_id.startswith("assist_satellite."):
            entry = er.async_get(self._hass).async_get(entity_id)
            if entry and entry.device_id and context.id not in self._device_of:
                self._device_of[context.id] = entry.device_id
                while len(self._device_of) > KEEP_RUNS:
                    self._device_of.popitem(last=False)
            return
        # only the run itself: automations it triggers (child contexts) are not part of the command
        device = self._device_of.get(context.id)
        if device is None or old is None or new is None:
            return
        if {old.state, new.state} & {STATE_UNAVAILABLE, STATE_UNKNOWN}:
            return
        if entity_id.startswith("media_player.") or not async_should_expose(
            self._hass, "conversation", entity_id
        ):
            return
        commands = self._commands.setdefault(device, deque(maxlen=KEEP_PER_DEVICE))
        if not commands or commands[-1].context_id != context.id:
            commands.append(Command(context.id, event.time_fired))
        commands[-1].before.setdefault(entity_id, old)

    def last(self, device_id: str | None, exclude: str | None = None) -> Command | None:
        """The newest command of the device that changed something and is not undone yet."""
        cutoff = dt_util.utcnow() - MAX_AGE
        for command in reversed(self._commands.get(device_id or "", ())):
            if command.time < cutoff:
                return None
            if command.context_id != exclude and not command.undone:
                return command
        return None

    def render(self, device_id: str | None) -> str:
        """Prompt lines for the last command: entity_id before→now HH:MM."""
        command = self.last(device_id)
        if command is None:
            return ""
        return "\n".join(
            f"{entity_id} {before.state}→{now.state} {dt_util.as_local(command.time):%H:%M}"
            for entity_id, before, now in self._differing(command)
        )

    def changed(self, device_id: str, since: datetime) -> list[str]:
        """Entities the device's newest command since `since` left in another state than before."""
        commands = self._commands.get(device_id)
        if not commands or commands[-1].time < since:
            return []
        return [entity_id for entity_id, _, _ in self._differing(commands[-1])]

    def _differing(self, command: Command) -> list[tuple[str, State, State]]:
        """(entity_id, before, now) for each entity whose state differs from before the command."""
        found = []
        for entity_id, before in command.before.items():
            now = self._hass.states.get(entity_id)
            if now is not None and now.state != before.state:
                found.append((entity_id, before, now))
        return found
