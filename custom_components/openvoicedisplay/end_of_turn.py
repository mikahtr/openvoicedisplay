"""End a voice command as soon as the speaker is done, inside openvoicedisplay's STT entities (they
wrap
any speech-to-text backend).

The Smart Turn model (smart_turn/) judges from the audio whether an utterance is complete. The STT
entity runs a voice activity detector of its own (pymicro-vad, the one HA uses) on the audio it
receives; whenever the speaker pauses inside a command it asks the model and, on "complete", stops
reading the stream and transcribes. That is plain STT behaviour: HA waits for the entity's result.

Both modes give up after a few seconds without speech (StartTimeout, a false wake word).

Two modes (Endpointer.own_segmenter):
- HA ends the command (default): HA's segmenter keeps its rules, events and 15 s limit; Smart Turn
  can only end it earlier.
- The entity ends the command (requires_external_vad=False): HA runs no segmenter, so there is no
  15 s limit and no VAD events. The entity applies HA's segmenter class itself with a longer limit.
  Only for satellites that do not wait for voice-started."""

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterable, Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.assist_pipeline.vad import VoiceCommandSegmenter
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import SIGNAL_STT_STREAM
from .data import assistant_data
from .smart_turn import SmartTurn

_LOGGER = logging.getLogger(__name__)

WINDOW_SECONDS = 8.0  # Smart Turn looks at the last 8 s
ASK_AHEAD_SECONDS = 0.25  # the model takes ~0.17 s on an i5-8500: ask before the pause is reached
DEFAULT_PAUSE = 0.7  # calibrated on 43 recorded commands
DEFAULT_THRESHOLD = 0.8
SAMPLE_RATE = 16000
SAMPLE_WIDTH = 2
FRAME_BYTES = 320  # pymicro-vad works on 10 ms
FRAME_SECONDS = 0.01
PAUSE_SECONDS = 1.25  # HA's "relaxed" end of speech
MAX_COMMAND_SECONDS = 60.0  # own segmenter only: room for longer explanations (the default)
# Seconds of audio after the wake word without speech before the command is given up (0: never).
# HA has no such limit (only the 15 s total, 60 s with the long-commands entity), so a false wake
# word listened that long. 4 s: well past a pause after the wake word (speech may start at 3.7 s,
# the check waits for speech that is under way) and below the companion app's own 5 s watchdog.
DEFAULT_START_TIMEOUT = 4.0


class NoSpeech(Exception):
    """Raised into the stream when the start timeout gave up: there is nothing to transcribe."""


@dataclass(frozen=True)
class TurnSettings:
    model: SmartTurn
    pause: float = DEFAULT_PAUSE
    threshold: float = DEFAULT_THRESHOLD


@dataclass(frozen=True)
class StartTimeout:
    seconds: float


class TurnDetector:
    """Per command: keeps the recent audio and asks once per pause whether the turn is complete."""

    def __init__(
        self,
        ask: Callable[[bytes], Awaitable[float | None]],
        settings: TurnSettings,
        bytes_per_second: int,
    ) -> None:
        self._ask = ask
        self._settings = settings
        self._audio = bytearray()
        self._limit = int(WINDOW_SECONDS * bytes_per_second)
        self._silence = 0.0
        self._asked = False
        self._pending: asyncio.Task[float | None] | None = None
        self._running: asyncio.Future | None = None
        self.probability: float | None = None  # the model's last answer (turn log)

    def update(self, audio: bytes, seconds: float, in_command: bool, speech: bool) -> bool:
        """Feed one chunk; True when the turn is complete."""
        self._audio += audio
        del self._audio[: -self._limit]
        if not in_command or speech:
            self._silence = 0.0
            self._asked = False
            self._pending = None  # its answer is stale; the thread finishes on its own
            return False
        self._silence += seconds
        ask_at = max(self._settings.pause - ASK_AHEAD_SECONDS, 0.0)
        if not self._asked and self._silence >= ask_at and not self._busy():
            self._asked = True
            self._pending = asyncio.ensure_future(self._ask(bytes(self._audio)))
            self._running = self._pending
        if (
            self._pending is None
            or not self._pending.done()
            or self._silence < self._settings.pause
        ):
            return False
        task, self._pending = self._pending, None
        probability = None if task.cancelled() or task.exception() else task.result()
        self.probability = probability
        if probability is None or probability < self._settings.threshold:
            return False
        _LOGGER.debug("Turn complete (%.2f) after %.2f s pause", probability, self._silence)
        return True

    def _busy(self) -> bool:
        """The model runs in a thread that cannot be stopped: one question at a time."""
        return self._running is not None and not self._running.done()

    def cancel(self) -> None:
        """End of the command: drop any question still running."""
        if self._running is not None:
            if self._running.done() and not self._running.cancelled():
                self._running.exception()  # retrieved, so asyncio does not log it
            self._running.cancel()
        self._pending = self._running = None


def model_asker(
    hass: HomeAssistant, model: SmartTurn
) -> Callable[[bytes], Awaitable[float | None]]:
    async def ask(audio: bytes) -> float | None:
        try:
            return await hass.async_add_executor_job(model.predict, audio)
        except Exception:  # never let the model break a voice command
            _LOGGER.exception("Smart Turn failed")
            return None

    return ask


def make_vad() -> Callable[[bytes], float]:
    """10 ms of audio -> speech probability (pymicro-vad, as in HA's audio enhancer)."""
    from pymicro_vad import MicroVad

    vad = MicroVad()

    def probability(frame: bytes) -> float:
        p = vad.Process10ms(frame)
        return p if p >= 0 else 0.0  # -1: still filling its window

    return probability


class Endpointer:
    """Reads the audio HA passes to the STT entity and decides when the command is over."""

    def __init__(
        self,
        *,
        own_segmenter: bool,
        turn: TurnDetector | None,
        vad: Callable[[bytes], float],
        start_timeout: float = 0.0,
        max_seconds: float = MAX_COMMAND_SECONDS,
    ) -> None:
        self._own = own_segmenter
        self._max_seconds = max_seconds
        self._turn = turn
        self._vad = vad
        self._start_timeout = start_timeout
        # HA's segmenter rules: tells when a command runs; ends the command only in own mode
        timeout: dict[str, Any] = {"timeout_seconds": max_seconds} if own_segmenter else {}
        self._segmenter = VoiceCommandSegmenter(silence_seconds=PAUSE_SECONDS, **timeout)
        self._pending = b""
        self._seconds = 0.0
        self.heard_speech = False
        self.gave_up = False  # ended by the start timeout
        self.device_id: str | None = None  # the listening satellite (turn log)
        # for the turn log: seconds into the stream when HA's segmenter accepted speech (it
        # needs ~0.3 s of it) and when the last speech frame ended; why the stream ended
        self._speech_from: float | None = None
        self._speech_to: float | None = None
        self._end: str | None = None

    def _frame(self, frame: bytes) -> bool:
        """One 10 ms frame; True when the command is over."""
        p = self._vad(frame)
        seg = self._segmenter
        if not seg.process(FRAME_SECONDS, p):
            if self._own:
                over = self._seconds + FRAME_SECONDS >= self._max_seconds
                self._end = "max" if over else "pause"
            return self._own  # HA's own segmenter ends it in the other mode
        self.heard_speech = self.heard_speech or seg.in_command
        self._seconds += FRAME_SECONDS
        if seg.in_command:
            if self._speech_from is None:
                self._speech_from = self._seconds
            if p > seg.in_command_speech_threshold:
                self._speech_to = self._seconds
        if (
            not self.heard_speech
            and self._start_timeout
            and self._seconds >= self._start_timeout
            and p <= seg.before_command_speech_threshold  # speech under way may start the command
        ):
            _LOGGER.debug("No speech within %.1f s, ending the command", self._seconds)
            self.gave_up = True
            self._end = "no_speech"
            return True
        if self._turn is None:
            return False
        # HA's minimum command length (command_seconds) still applies
        ready = seg.in_command and getattr(seg, "_command_seconds_left", 0.0) <= 0
        speech = p > seg.in_command_speech_threshold
        if self._turn.update(frame, FRAME_SECONDS, ready, speech):
            self._end = "turn"
            return True
        return False

    def feed(self, chunk: bytes) -> bool:
        """Feed audio as it arrives (any size); True when the command is over."""
        data = self._pending + chunk
        usable = len(data) - len(data) % FRAME_BYTES
        self._pending = data[usable:]
        return any(self._frame(data[i : i + FRAME_BYTES]) for i in range(0, usable, FRAME_BYTES))

    def report(self) -> dict[str, Any]:
        """Where the command's time went, for the turn log (seconds into the stream).
        end: turn (Smart Turn), pause (own segmenter), max (60 s), no_speech (start timeout),
        stream (HA's segmenter or the satellite ended it)."""
        return {
            "audio_s": round(self._seconds, 2),
            "speech_from": None if self._speech_from is None else round(self._speech_from, 2),
            "speech_to": None if self._speech_to is None else round(self._speech_to, 2),
            "end": self._end or "stream",
            "turn_p": None
            if self._turn is None or self._turn.probability is None
            else round(self._turn.probability, 2),
        }

    @property
    def no_speech(self) -> bool:
        """Nobody spoke: given up, or (own mode) the whole command went by without speech.
        With HA's segmenter, HA's own VAD decided; the mirror is not second-guessed then."""
        return self.gave_up or (self._own and not self.heard_speech)

    async def wrap(self, stream: AsyncIterable[bytes]) -> AsyncGenerator[bytes]:
        """The stream, ending as soon as the command is over. Without speech it raises NoSpeech
        instead of ending: a backend must not transcribe silence (whisper took 19 s for 4 s)."""
        try:
            async for chunk in stream:
                done = self.feed(chunk)
                if self.gave_up:
                    raise NoSpeech
                yield chunk
                if done:
                    return
        finally:
            if self._turn is not None:
                self._turn.cancel()


def listening_satellite(hass: HomeAssistant) -> str | None:
    """Device id of the one satellite that is listening now (the STT entity is not told)."""
    listening = [
        s.entity_id for s in hass.states.async_all("assist_satellite") if s.state == "listening"
    ]
    if len(listening) != 1:
        return None
    entry = er.async_get(hass).async_get(listening[0])
    return entry.device_id if entry else None


async def endpointed(
    hass: HomeAssistant,
    stream: AsyncIterable[bytes],
    *,
    own_segmenter: bool,
    max_seconds: float = MAX_COMMAND_SECONDS,
) -> tuple[AsyncGenerator[bytes], Endpointer]:
    """Wrap an STT stream: Smart Turn (when loaded), own segmenter, display signal."""
    data = assistant_data(hass)
    settings: Any = data.turn if data else None
    turn = (
        TurnDetector(model_asker(hass, settings.model), settings, SAMPLE_RATE * SAMPLE_WIDTH)
        if settings is not None
        else None
    )
    vad = await hass.async_add_executor_job(make_vad)
    start = data.start_timeout if data else None
    endpointer = Endpointer(
        own_segmenter=own_segmenter,
        turn=turn,
        vad=vad,
        start_timeout=start.seconds if start else DEFAULT_START_TIMEOUT,
        max_seconds=max_seconds,
    )
    device_id = endpointer.device_id = listening_satellite(hass)

    async def signalled() -> AsyncGenerator[bytes]:
        # Wyoming reports a follow-up as idle while it still listens: the stream is the sign
        async_dispatcher_send(hass, SIGNAL_STT_STREAM, device_id, True)
        try:
            async for chunk in endpointer.wrap(stream):
                yield chunk
        finally:
            async_dispatcher_send(hass, SIGNAL_STT_STREAM, device_id, False)

    return signalled(), endpointer
