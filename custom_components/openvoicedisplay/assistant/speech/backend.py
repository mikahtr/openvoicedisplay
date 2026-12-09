"""The speech-to-text entity that transcribes for OpenVoiceDisplay's wrapper entities.

Any `stt` entity of Home Assistant can be the backend, except OpenVoiceDisplay's own. Smart Turn
needs
16 kHz mono 16-bit PCM, so only entities that accept that are offered or picked automatically."""

from homeassistant.components import assist_pipeline, stt
from homeassistant.core import HomeAssistant

from ...const import BACKEND_AUTO, DOMAIN


def is_own(entity: stt.SpeechToTextEntity) -> bool:
    return entity.platform is not None and entity.platform.platform_name == DOMAIN


def accepts_wav_16k(entity: stt.SpeechToTextEntity) -> bool:
    return (
        stt.AudioFormats.WAV in entity.supported_formats
        and stt.AudioCodecs.PCM in entity.supported_codecs
        and stt.AudioBitRates.BITRATE_16 in entity.supported_bit_rates
        and stt.AudioSampleRates.SAMPLERATE_16000 in entity.supported_sample_rates
        and stt.AudioChannels.CHANNEL_MONO in entity.supported_channels
    )


def candidates(hass: HomeAssistant) -> list[stt.SpeechToTextEntity]:
    """The usable backends, sorted by entity id."""
    entities = (
        stt.async_get_speech_to_text_entity(hass, i) for i in hass.states.async_entity_ids("stt")
    )
    return sorted(
        (e for e in entities if e and e.available and not is_own(e) and accepts_wav_16k(e)),
        key=lambda e: e.entity_id,
    )


def resolve(hass: HomeAssistant, configured: str) -> stt.SpeechToTextEntity | None:
    """The configured entity; when automatic: the STT of the preferred pipeline, else HA Cloud,
    else the first other one. None when it does not exist (any more)."""
    if configured and configured != BACKEND_AUTO:
        entity = stt.async_get_speech_to_text_entity(hass, configured)
        return entity if entity and entity.available and not is_own(entity) else None
    usable = candidates(hass)
    if "assist_pipeline" in hass.config.components:
        preferred = assist_pipeline.async_get_pipeline(hass).stt_engine
        for entity in usable:
            if entity.entity_id == preferred:
                return entity
    for entity in usable:
        if entity.platform.platform_name == "cloud":
            return entity
    return usable[0] if usable else None
