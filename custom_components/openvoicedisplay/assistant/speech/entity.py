"""STT entities of the assistant entry: wrappers around any speech-to-text entity of Home Assistant
(or OpenAI's transcription, uploaded while the user speaks).

Both end a command early when Smart Turn says it is complete (end_of_turn.py). The "long commands"
one also decides the end of a command itself, so HA's 15 s limit does not apply (up to 60 s)."""

import logging
from collections.abc import AsyncIterable

from homeassistant.components import stt
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from ... import settings, texts
from ...ai.openai_client import openai_client
from ...const import (
    BACKEND_OPENAI,
    CONF_SPEECH_BACKEND,
    CONF_SPEECH_KEYWORDS,
    CONF_SPEECH_MAX_SECONDS,
    CONF_SPEECH_MODEL,
    CONF_SPEECH_PROMPT,
    DOMAIN,
    EVENT_USAGE,
    NAME,
)
from ...data import OpenVoiceDisplayConfigEntry, assistant_data
from ...end_of_turn import Endpointer, NoSpeech, endpointed
from ...entity import MAIN_DEVICE
from .backend import resolve
from .client import SAMPLE_RATE, transcribe

_LOGGER = logging.getLogger(__name__)
# languages of OpenAI's transcription models (ISO 639-1)
LANGUAGES = [
    "af",
    "ar",
    "bg",
    "ca",
    "cs",
    "da",
    "de",
    "el",
    "en",
    "es",
    "et",
    "fa",
    "fi",
    "fr",
    "he",
    "hi",
    "hr",
    "hu",
    "id",
    "it",
    "ja",
    "ko",
    "lt",
    "lv",
    "ms",
    "nl",
    "no",
    "pl",
    "pt",
    "ro",
    "ru",
    "sk",
    "sl",
    "sr",
    "sv",
    "th",
    "tr",
    "uk",
    "vi",
    "zh",
]


ISSUE_BACKEND_MISSING = "speech_backend_missing"


class SpeechEntity(stt.SpeechToTextEntity):
    _attr_name = f"{NAME} Speech"
    _attr_device_info = MAIN_DEVICE
    own_segmenter = False

    def __init__(self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
        self.hass = hass
        o = entry.options
        self._backend_id: str = settings.get(hass, o, CONF_SPEECH_BACKEND)
        self._max_seconds = float(settings.get(hass, o, CONF_SPEECH_MAX_SECONDS))
        self._model = settings.get(hass, o, CONF_SPEECH_MODEL)
        self._prompt = o.get(CONF_SPEECH_PROMPT) or ""
        self._keywords = [k for k in o.get(CONF_SPEECH_KEYWORDS) or [] if k]
        self._attr_unique_id = f"{entry.entry_id}_speech"

    @property
    def _openai(self) -> bool:
        return self._backend_id == BACKEND_OPENAI

    @property
    def _backend(self) -> stt.SpeechToTextEntity | None:
        return None if self._openai else resolve(self.hass, self._backend_id)

    @property
    def audio_processing(self) -> stt.SpeechAudioProcessing:
        backend = self._backend
        prefs = backend.audio_processing if backend else None
        return stt.SpeechAudioProcessing(
            requires_external_vad=not self.own_segmenter,
            prefers_auto_gain_enabled=prefs.prefers_auto_gain_enabled if prefs else True,
            prefers_noise_reduction_enabled=(
                prefs.prefers_noise_reduction_enabled if prefs else True
            ),
        )

    @property
    def supported_languages(self) -> list[str]:
        if self._openai:
            return LANGUAGES
        backend = self._backend
        return backend.supported_languages if backend else []

    # Smart Turn needs 16 kHz mono 16-bit PCM: that is all the wrapper takes (a backend that
    # cannot read it is not offered)
    @property
    def supported_formats(self) -> list[stt.AudioFormats]:
        return [stt.AudioFormats.WAV]

    @property
    def supported_codecs(self) -> list[stt.AudioCodecs]:
        return [stt.AudioCodecs.PCM]

    @property
    def supported_bit_rates(self) -> list[stt.AudioBitRates]:
        return [stt.AudioBitRates.BITRATE_16]

    @property
    def supported_sample_rates(self) -> list[stt.AudioSampleRates]:
        return [stt.AudioSampleRates.SAMPLERATE_16000]

    @property
    def supported_channels(self) -> list[stt.AudioChannels]:
        return [stt.AudioChannels.CHANNEL_MONO]

    async def async_process_audio_stream(
        self, metadata: stt.SpeechMetadata, stream: AsyncIterable[bytes]
    ) -> stt.SpeechResult:
        error = stt.SpeechResult(None, stt.SpeechResultState.ERROR)
        if metadata.sample_rate != SAMPLE_RATE:
            return error
        backend = self._backend
        if not self._openai:
            self._backend_issue(backend)
            if backend is None:
                return error
        stream, endpointer = await endpointed(
            self.hass, stream, own_segmenter=self.own_segmenter, max_seconds=self._max_seconds
        )
        timing: dict[str, int] = {}
        try:
            if backend is None:
                text = await self._transcribe_openai(metadata, stream, timing)
            else:
                result = await backend.internal_async_process_audio_stream(metadata, stream)
                text = result.text or ""
        except NoSpeech:
            self._report(endpointer, timing, "")
            return error
        except Exception as err:  # a failed transcription is a failed command, never a crash
            _LOGGER.warning("Speech to text failed: %s", err)
            return error
        self._report(endpointer, timing, text)
        if endpointer.no_speech:
            # nobody spoke (e.g. a false wake word): no transcript, models invent text for silence
            return error
        if backend is None:
            return stt.SpeechResult(text, stt.SpeechResultState.SUCCESS)
        return result

    async def _transcribe_openai(
        self, metadata: stt.SpeechMetadata, stream: AsyncIterable[bytes], timing: dict[str, int]
    ) -> str:
        language = (metadata.language or "").split("-")[0].lower() or None
        prompt = self._prompt
        if self._keywords:
            # keywords alone made the model drop quiet, distant speech (measured)
            hint = texts.text(language, "speech.keywords_hint")
            prompt = f"{prompt} {hint}" if prompt else hint
        from homeassistant.components.ffmpeg import get_ffmpeg_manager  # not a hard dependency

        text, seconds = await transcribe(
            async_get_clientsession(self.hass),
            openai_client(self.hass).api_key,
            stream,
            ffmpeg=get_ffmpeg_manager(self.hass).binary,
            model=self._model,
            language=language,
            prompt=prompt,
            keywords=self._keywords,
            timing=timing,
        )
        self.hass.bus.async_fire(
            EVENT_USAGE, {"source": "speech", "model": self._model, "seconds": round(seconds, 1)}
        )
        return text

    def _backend_issue(self, backend: stt.SpeechToTextEntity | None) -> None:
        """A repair issue while the chosen backend is missing, removed once it is back."""
        if backend is not None:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_BACKEND_MISSING)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_BACKEND_MISSING,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_BACKEND_MISSING,
            translation_placeholders={"backend": self._backend_id or "-"},
        )

    def _report(self, endpointer: Endpointer, timing: dict[str, int], text: str) -> None:
        """Hand the command's timing to the turn log; never breaks the command."""
        try:
            data = assistant_data(self.hass)
            if data is None or data.turn_log is None or endpointer.device_id is None:
                return
            report = endpointer.report() | timing
            if endpointer.no_speech:
                report["discarded"] = text  # shows whether a real command was thrown away
            data.turn_log.speech(endpointer.device_id, report)
        except Exception:
            _LOGGER.exception("Speech report failed")


class LongSpeechEntity(SpeechEntity):
    """Ends commands itself: up to the configured maximum (60 s), no VAD events from HA. For
    satellites that do not wait for voice-started."""

    _attr_name = f"{NAME} Speech (long commands)"
    own_segmenter = True

    def __init__(self, hass: HomeAssistant, entry: OpenVoiceDisplayConfigEntry) -> None:
        super().__init__(hass, entry)
        self._attr_unique_id = f"{entry.entry_id}_speech_long"
