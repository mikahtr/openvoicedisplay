"""Speech to text: streamed FLAC upload to the transcription endpoint, and the STT entity."""

import asyncio
import shutil
from typing import ClassVar

import aiohttp
import pytest
from aiohttp import web
from homeassistant.components import stt
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events
from pytest_homeassistant_custom_component.ignore_uncaught_exceptions import (
    IGNORE_UNCAUGHT_EXCEPTIONS,
)

from custom_components.openvoicedisplay import end_of_turn, texts
from custom_components.openvoicedisplay.assistant.speech import client
from custom_components.openvoicedisplay.assistant.speech import entity as speech_platform
from custom_components.openvoicedisplay.assistant.speech.client import (
    TranscriptionError,
    transcribe,
)
from custom_components.openvoicedisplay.const import DOMAIN, EVENT_USAGE
from custom_components.openvoicedisplay.data import assistant_data

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg needed")
SECOND = b"\x10\x00" * 16000  # one second of 16 kHz s16le


@pytest.fixture
async def server(socket_enabled):
    """Transcription endpoint on localhost; records what it received."""
    seen: dict = {"fields": [], "started": asyncio.Event(), "status": 200}

    async def respond(request: web.Request) -> web.Response:
        reader = await request.multipart()
        while part := await reader.next():
            if part.name == "file":
                first = await part.read_chunk(64)
                seen["started"].set()  # the file begins to arrive
                data = first + await part.read()
                seen["file"] = data
            else:
                seen["fields"].append((part.name, await part.text()))
        if seen["status"] != 200:
            return web.Response(status=seen["status"], text="bad request")
        return web.json_response({"text": " Licht aus. "})  # german-ok

    async def handle(request: web.Request) -> web.Response:
        return await seen.get("override", respond)(request)

    seen["respond"] = respond
    app = web.Application()
    app.router.add_post("/v1/audio/transcriptions", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    seen["url"] = f"http://127.0.0.1:{port}/v1/audio/transcriptions"
    yield seen
    await runner.cleanup()


async def test_upload_starts_while_audio_still_arrives(server):
    async def audio():
        yield SECOND
        # the rest only comes once the server has the beginning: a buffered upload would hang
        await asyncio.wait_for(server["started"].wait(), 10)
        yield SECOND

    async with aiohttp.ClientSession() as session:
        text, seconds = await transcribe(
            session,
            "key",
            audio(),
            ffmpeg=FFMPEG,
            model="gpt-transcribe",
            language="de",
            prompt="Frage an einen Assistenten",  # german-ok
            keywords=["Springfield", "Salem"],  # german-ok
            url=server["url"],
        )
    assert (text, seconds) == ("Licht aus.", 2.0)  # german-ok
    assert server["file"].startswith(b"fLaC")
    assert server["fields"] == [
        ("model", "gpt-transcribe"),
        ("temperature", "0"),
        ("response_format", "json"),
        ("language", "de"),
        ("prompt", "Frage an einen Assistenten"),  # german-ok
        ("keywords[]", "Springfield"),  # german-ok
        ("keywords[]", "Salem"),  # german-ok
    ]


async def test_service_error_raises(server):
    server["status"] = 400

    async def audio():
        yield SECOND

    async with aiohttp.ClientSession() as session:
        with pytest.raises(TranscriptionError, match="400"):
            await transcribe(session, "key", audio(), ffmpeg=FFMPEG, model="m", url=server["url"])


async def test_no_audio_raises(server):
    async def audio():
        return
        yield

    async with aiohttp.ClientSession() as session:
        with pytest.raises(TranscriptionError):
            await transcribe(session, "key", audio(), ffmpeg=FFMPEG, model="m", url=server["url"])


async def setup_assistant(hass: HomeAssistant, **options) -> MockConfigEntry:
    if options.get("speech"):
        options.setdefault("speech_backend", "openai_streaming")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", title="Assistant", options=options
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


METADATA = stt.SpeechMetadata(
    language="de-DE",
    format=stt.AudioFormats.WAV,
    codec=stt.AudioCodecs.PCM,
    bit_rate=stt.AudioBitRates.BITRATE_16,
    sample_rate=stt.AudioSampleRates.SAMPLERATE_16000,
    channel=stt.AudioChannels.CHANNEL_MONO,
)


async def stream():
    yield SECOND


async def test_entity_transcribes_and_reports_usage(hass: HomeAssistant, monkeypatch):
    calls = []

    async def fake(session, key, audio, **kw):
        calls.append(kw)
        return "Licht aus.", 1.0  # german-ok

    monkeypatch.setattr(speech_platform, "transcribe", fake)
    monkeypatch.setattr(
        speech_platform, "openai_client", lambda hass: type("C", (), {"api_key": "k"})()
    )
    await setup_assistant(hass, speech=True, speech_keywords=["Salem", ""])  # german-ok
    assert "ffmpeg" in hass.config.components
    entity = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")
    usage = async_capture_events(hass, EVENT_USAGE)
    result = await entity.async_process_audio_stream(METADATA, stream())
    await hass.async_block_till_done()
    assert result == stt.SpeechResult("Licht aus.", stt.SpeechResultState.SUCCESS)  # german-ok
    assert calls[0]["language"] == "de"
    assert calls[0]["model"] == "gpt-transcribe"
    assert calls[0]["keywords"] == ["Salem"]  # german-ok
    assert usage[0].data == {"source": "speech", "model": "gpt-transcribe", "seconds": 1.0}


@pytest.mark.parametrize(
    ("options", "prompt"),
    [
        # keywords alone made gpt-transcribe drop quiet, distant speech (2026-10-18: 8/8 empty)
        (
            {"speech_keywords": ["Salem"]},
            texts.text("de", "speech.keywords_hint"),
        ),  # german-ok
        (
            {"speech_keywords": ["Salem"], "speech_prompt": "Own."},  # german-ok
            "Own. " + texts.text("de", "speech.keywords_hint"),
        ),
        ({"speech_prompt": "Own."}, "Own."),
        ({}, ""),
    ],
)
async def test_keywords_add_quiet_speech_hint(hass: HomeAssistant, monkeypatch, options, prompt):
    calls = []

    async def fake(session, key, audio, **kw):
        calls.append(kw)
        return "", 1.0

    monkeypatch.setattr(speech_platform, "transcribe", fake)
    monkeypatch.setattr(
        speech_platform, "openai_client", lambda hass: type("C", (), {"api_key": "k"})()
    )
    await setup_assistant(hass, speech=True, **options)
    entity = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")
    await entity.async_process_audio_stream(METADATA, stream())
    assert calls[0]["prompt"] == prompt


async def test_entity_failure_is_an_error_result(hass: HomeAssistant, monkeypatch):
    async def broken(*args, **kw):
        raise TranscriptionError("503")

    monkeypatch.setattr(speech_platform, "transcribe", broken)
    monkeypatch.setattr(
        speech_platform, "openai_client", lambda hass: type("C", (), {"api_key": "k"})()
    )
    await setup_assistant(hass, speech=True)
    entity = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")
    result = await entity.async_process_audio_stream(METADATA, stream())
    assert result.result is stt.SpeechResultState.ERROR


async def test_no_entity_when_off(hass: HomeAssistant):
    await setup_assistant(hass)
    assert "ffmpeg" not in hass.config.components  # only the speech option needs it
    assert stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech") is None


async def test_timing_is_logged_at_debug(server, caplog):
    async def audio():
        yield SECOND

    caplog.set_level("DEBUG", logger="custom_components.openvoicedisplay.assistant.speech.client")
    async with aiohttp.ClientSession() as session:
        await transcribe(session, "key", audio(), ffmpeg=FFMPEG, model="m", url=server["url"])
    line = next(r.message for r in caplog.records if r.message.startswith("Speech timing"))
    for part in ("connect ", "sent +", "response +", "total +"):
        assert part in line


async def test_time_after_the_audio_is_reported(server):
    async def audio():
        yield SECOND

    timing: dict[str, int] = {}
    async with aiohttp.ClientSession() as session:
        await transcribe(
            session, "key", audio(), ffmpeg=FFMPEG, model="m", url=server["url"], timing=timing
        )
    assert 0 <= timing["after_audio_ms"] < 5000


# The "reset" action closes the connection while aiohttp is still writing the request. Whether the
# writer task or the response read sees the closed transport first is a race inside aiohttp; when
# the writer loses, its ClientConnectionResetError is reported by the loop on garbage collection,
# which HA's `hass` fixture turns into a failure of an unrelated test. The error is part of what
# these tests provoke, so HA's per-test ignore list covers exactly them.
IGNORE_UNCAUGHT_EXCEPTIONS.extend(
    (__name__, name)
    for name in (
        "test_reset_mid_stream_is_retried_as_a_complete_file",
        "test_no_retry_without_time_left",
        "test_copy_is_dropped_when_too_long_and_after_the_call",
    )
)


@pytest.fixture
def flaky(server):
    """The endpoint answers each request with the next action: reset, status code or ok."""
    plan: list = []
    server["requests"] = []

    async def handle(request: web.Request) -> web.Response:
        action = plan.pop(0) if plan else "ok"
        server["requests"].append(action)
        if action == "reset":
            reader = await request.multipart()
            while part := await reader.next():
                if part.name == "file":
                    await part.read_chunk(64)
                    server["started"].set()
                    request.transport.close()  # connection reset in the middle of the upload
                    return web.Response()
                await part.read()
        if isinstance(action, int):
            server["started"].set()
            await request.read()
            return web.Response(status=action, text="no")
        return await server["respond"](request)

    server["override"] = handle
    return plan


async def upload(server):
    async def audio():
        yield SECOND
        await asyncio.wait_for(server["started"].wait(), 10)
        yield SECOND

    async with aiohttp.ClientSession() as session:
        return await transcribe(
            session, "key", audio(), ffmpeg=FFMPEG, model="m", url=server["url"]
        )


async def test_reset_mid_stream_is_retried_as_a_complete_file(flaky, server, caplog):
    await upload(server)
    whole = server["file"]
    flaky.append("reset")
    text, seconds = await upload(server)
    assert (text, seconds) == ("Licht aus.", 2.0)  # german-ok
    assert server["file"] == whole  # the retry carries all of the audio, also what came after
    assert server["requests"] == ["ok", "reset", "ok"]
    assert server["file"].startswith(b"fLaC")
    assert "retrying once" in caplog.text


async def test_server_error_is_retried_once_then_given_up(flaky, server):
    flaky.extend([503, 502])
    with pytest.raises(TranscriptionError, match="502"):
        await upload(server)
    assert server["requests"] == [503, 502]


@pytest.mark.parametrize("status", [400, 401, 404])
async def test_client_error_is_not_retried(flaky, server, status):
    flaky.append(status)
    with pytest.raises(TranscriptionError, match=str(status)):
        await upload(server)
    assert server["requests"] == [status]


async def test_no_retry_after_a_valid_response(flaky, server):
    async def broken(request: web.Request) -> web.Response:
        server["requests"].append("200")
        await request.read()
        return web.Response(body=b"not json", content_type="application/json")

    server["override"] = broken
    server["started"].set()
    with pytest.raises(TranscriptionError, match="unreadable"):
        await upload(server)
    assert server["requests"] == ["200"]


async def test_aborted_audio_never_sends_the_tail_and_is_not_retried(server):
    """The command was given up (no speech): the request ends before the multipart tail, so the
    service cannot answer it; and it is no failure to retry."""
    server["requests"] = []
    server["tails"] = 0
    handled = asyncio.Event()

    async def handle(request: web.Request) -> web.Response:
        server["requests"].append(1)
        server["started"].set()
        try:
            body = await request.read()
        except Exception:  # the client cut the request
            return web.Response(status=400)
        finally:
            handled.set()
        server["tails"] += body.rstrip().endswith(b"--")
        return web.json_response({"text": "Thanks for watching."})

    server["override"] = handle

    async def audio():
        yield SECOND
        await asyncio.wait_for(server["started"].wait(), 10)
        raise end_of_turn.NoSpeech
        yield

    async with aiohttp.ClientSession() as session:
        with pytest.raises(end_of_turn.NoSpeech):
            await transcribe(session, "key", audio(), ffmpeg=FFMPEG, model="m", url=server["url"])
    await asyncio.wait_for(handled.wait(), 10)  # the server saw the end of the request
    assert server["requests"] == [1] and server["tails"] == 0


async def test_no_retry_without_time_left(flaky, server, monkeypatch):
    monkeypatch.setattr(client, "MIN_RETRY_SECONDS", 1000.0)
    flaky.append("reset")
    with pytest.raises(aiohttp.ClientError):
        await upload(server)
    assert server["requests"] == ["reset"]


async def test_copy_is_dropped_when_too_long_and_after_the_call(flaky, server, monkeypatch):
    copies = []

    class Spy(client._Copy):
        def __init__(self):
            super().__init__()
            copies.append(self)

    monkeypatch.setattr(client, "_Copy", Spy)
    await upload(server)  # success: nothing retained
    assert copies[0].data is None
    monkeypatch.setattr(client, "MAX_COPY_BYTES", 10)
    flaky.append("reset")  # too long to keep: no retry, the error stands
    with pytest.raises(aiohttp.ClientError):
        await upload(server)
    assert copies[1].data is None
    assert server["requests"] == ["ok", "reset"]


async def test_start_timeout_option_reaches_the_speech_entity(hass: HomeAssistant):
    from custom_components.openvoicedisplay.data import assistant_data
    from custom_components.openvoicedisplay.end_of_turn import StartTimeout

    entry = await setup_assistant(hass, speech=True)
    assert assistant_data(hass).start_timeout == StartTimeout(4.0)
    await hass.config_entries.async_unload(entry.entry_id)
    assert assistant_data(hass) is None
    entry2 = await setup_assistant(hass, speech=True, speech_start_timeout=2.5, pipeline="p1")
    assert entry2.runtime_data.start_timeout == StartTimeout(2.5)  # a second entry, same id
    await hass.config_entries.async_unload(entry2.entry_id)


async def test_entities_keep_their_ids(hass: HomeAssistant):
    from homeassistant.helpers import entity_registry as er

    entry = await setup_assistant(hass, speech=True)
    registry = er.async_get(hass)
    assert registry.async_get("stt.openvoicedisplay_speech").unique_id == f"{entry.entry_id}_speech"
    long = registry.async_get("stt.openvoicedisplay_speech_long_commands")
    assert long.unique_id == f"{entry.entry_id}_speech_long"


async def test_a_failing_speech_module_leaves_the_others_running(hass: HomeAssistant, monkeypatch):
    from homeassistant.config_entries import ConfigEntryState
    from homeassistant.helpers import issue_registry as ir

    from custom_components.openvoicedisplay.assistant.modules import running
    from custom_components.openvoicedisplay.assistant.speech import module as speech_module

    async def broken(*args, **kw):
        raise RuntimeError("no ffmpeg")

    monkeypatch.setattr(speech_module, "async_setup_component", broken)
    entry = await setup_assistant(hass, speech=True, music=True)
    assert entry.state is ConfigEntryState.LOADED
    assert ir.async_get(hass).async_get_issue(DOMAIN, "module_failed_speech")
    assert stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech") is None
    assert running(hass, "music") is not None


async def test_entity_describes_the_audio_it_accepts(hass: HomeAssistant):
    await setup_assistant(hass, speech=True)
    entity = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")
    assert "de" in entity.supported_languages and "en" in entity.supported_languages
    assert entity.supported_formats == [stt.AudioFormats.WAV]
    assert entity.supported_codecs == [stt.AudioCodecs.PCM]
    assert entity.supported_bit_rates == [stt.AudioBitRates.BITRATE_16]
    assert entity.supported_sample_rates == [stt.AudioSampleRates.SAMPLERATE_16000]
    assert entity.supported_channels == [stt.AudioChannels.CHANNEL_MONO]


async def test_only_the_long_entity_asks_for_no_external_vad(hass: HomeAssistant):
    await setup_assistant(hass, speech=True)
    short = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")
    long = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech_long_commands")
    assert short.audio_processing.requires_external_vad is True
    assert long.audio_processing.requires_external_vad is False
    assert short.audio_processing.prefers_auto_gain_enabled is True
    assert short.audio_processing.prefers_noise_reduction_enabled is True


async def test_audio_with_another_sample_rate_is_an_error_without_transcribing(
    hass: HomeAssistant, monkeypatch
):
    calls = []

    async def fake(*args, **kw):
        calls.append(1)
        return "x", 1.0

    monkeypatch.setattr(speech_platform, "transcribe", fake)
    await setup_assistant(hass, speech=True)
    entity = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")
    metadata = stt.SpeechMetadata(
        language="de-DE",
        format=stt.AudioFormats.WAV,
        codec=stt.AudioCodecs.PCM,
        bit_rate=stt.AudioBitRates.BITRATE_16,
        sample_rate=stt.AudioSampleRates.SAMPLERATE_44100,
        channel=stt.AudioChannels.CHANNEL_MONO,
    )
    result = await entity.async_process_audio_stream(metadata, stream())
    assert result == stt.SpeechResult(None, stt.SpeechResultState.ERROR)
    assert calls == []


async def test_a_command_without_speech_is_an_error_not_an_invented_transcript(
    hass: HomeAssistant, monkeypatch
):
    async def fake(session, key, audio, **kw):
        return "Thanks for watching.", 1.0  # what models invent for silence

    monkeypatch.setattr(speech_platform, "transcribe", fake)
    monkeypatch.setattr(
        speech_platform, "openai_client", lambda hass: type("C", (), {"api_key": "k"})()
    )
    await setup_assistant(hass, speech=True)
    long = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech_long_commands")
    result = await long.async_process_audio_stream(METADATA, stream())  # one second of silence
    assert result == stt.SpeechResult(None, stt.SpeechResultState.ERROR)


async def test_entity_hands_the_speech_report_to_the_turn_log(hass: HomeAssistant, monkeypatch):
    async def fake(session, key, audio, *, timing=None, **kw):
        async for _ in audio:
            pass
        timing["after_audio_ms"] = 480
        return "Thanks for watching.", 1.0

    monkeypatch.setattr(speech_platform, "transcribe", fake)
    monkeypatch.setattr(
        speech_platform, "openai_client", lambda hass: type("C", (), {"api_key": "k"})()
    )
    monkeypatch.setattr(end_of_turn, "listening_satellite", lambda hass: "dev1")
    await setup_assistant(hass, speech=True, turn_log=True)
    reports = []
    monkeypatch.setattr(
        assistant_data(hass).turn_log, "speech", lambda device, report: reports.append(report)
    )
    long = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech_long_commands")
    await long.async_process_audio_stream(METADATA, stream())  # one second of silence
    [report] = reports
    assert report["after_audio_ms"] == 480
    assert report["end"] == "stream" and report["audio_s"] == 1.0
    assert report["discarded"] == "Thanks for watching."  # a missed command shows here


class FakeSTT(stt.SpeechToTextEntity):
    """A speech-to-text entity of another integration: reads the stream, returns a transcript."""

    def __init__(self, name: str, *, rates=None, text: str = "lights off") -> None:
        self._attr_name = name
        self._attr_unique_id = name
        self._rates = rates or [stt.AudioSampleRates.SAMPLERATE_16000]
        self.text = text
        self.read = 0
        self.metadata: stt.SpeechMetadata | None = None

    supported_languages: ClassVar = ["de", "en"]
    supported_formats: ClassVar = [stt.AudioFormats.WAV]
    supported_codecs: ClassVar = [stt.AudioCodecs.PCM]
    supported_bit_rates: ClassVar = [stt.AudioBitRates.BITRATE_16]
    supported_channels: ClassVar = [stt.AudioChannels.CHANNEL_MONO]

    @property
    def supported_sample_rates(self):
        return self._rates

    async def async_process_audio_stream(self, metadata, stream):
        self.metadata = metadata
        async for chunk in stream:
            self.read += len(chunk)
        return stt.SpeechResult(self.text, stt.SpeechResultState.SUCCESS)


async def add_backend(hass: HomeAssistant, entity: FakeSTT) -> None:
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "stt", {})
    await hass.data[stt.DATA_COMPONENT].async_add_entities([entity])


async def test_wrapper_passes_the_stream_to_another_stt_entity(hass: HomeAssistant):
    backend = FakeSTT("Fake")
    await add_backend(hass, backend)
    await setup_assistant(hass, speech=True, speech_backend="stt.fake")
    assert "ffmpeg" not in hass.config.components  # only OpenAI streaming converts with it
    entity = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")
    result = await entity.async_process_audio_stream(METADATA, stream())
    assert result == stt.SpeechResult("lights off", stt.SpeechResultState.SUCCESS)
    assert backend.read == len(SECOND) and backend.metadata == METADATA
    assert entity.supported_languages == ["de", "en"]  # the backend's


async def test_automatic_backend_skips_own_entities_and_prefers_cloud(hass: HomeAssistant):
    from custom_components.openvoicedisplay.assistant.speech.backend import resolve

    await add_backend(hass, FakeSTT("Zeta"))
    await setup_assistant(hass, speech=True, speech_backend="stt.zeta")
    assert resolve(hass, "").entity_id == "stt.zeta"  # not stt.openvoicedisplay_speech
    assert resolve(hass, "stt.openvoicedisplay_speech") is None  # no wrapping of itself


async def test_a_backend_without_16k_pcm_is_not_offered(hass: HomeAssistant):
    from custom_components.openvoicedisplay.assistant.speech.backend import candidates

    await add_backend(hass, FakeSTT("Slow", rates=[stt.AudioSampleRates.SAMPLERATE_8000]))
    await hass.data[stt.DATA_COMPONENT].async_add_entities([FakeSTT("Fast")])
    assert [e.entity_id for e in candidates(hass)] == ["stt.fast"]


async def test_missing_backend_is_an_error_result_and_a_repair_issue(hass: HomeAssistant):
    from homeassistant.helpers import issue_registry as ir

    await setup_assistant(hass, speech=True, speech_backend="stt.gone")
    entity = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")
    assert entity.supported_languages == []
    result = await entity.async_process_audio_stream(METADATA, stream())
    assert result == stt.SpeechResult(None, stt.SpeechResultState.ERROR)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "speech_backend_missing")
    await add_backend(hass, FakeSTT("Gone"))  # stt.gone exists now
    result = await entity.async_process_audio_stream(METADATA, stream())
    assert result.result is stt.SpeechResultState.SUCCESS
    assert ir.async_get(hass).async_get_issue(DOMAIN, "speech_backend_missing") is None


async def test_backend_failure_is_an_error_result(hass: HomeAssistant):
    class Broken(FakeSTT):
        async def async_process_audio_stream(self, metadata, stream):
            raise RuntimeError("down")

    await add_backend(hass, Broken("Broken"))
    await setup_assistant(hass, speech=True, speech_backend="stt.broken")
    entity = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")
    result = await entity.async_process_audio_stream(METADATA, stream())
    assert result == stt.SpeechResult(None, stt.SpeechResultState.ERROR)


async def test_silence_gives_no_transcript_with_another_backend(hass: HomeAssistant):
    await add_backend(hass, FakeSTT("Fake", text="Thanks for watching."))
    await setup_assistant(hass, speech=True, speech_backend="stt.fake")
    long = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech_long_commands")
    result = await long.async_process_audio_stream(METADATA, stream())  # one second of silence
    assert result == stt.SpeechResult(None, stt.SpeechResultState.ERROR)


async def test_a_start_timeout_with_openai_bills_nothing(hass: HomeAssistant, monkeypatch):
    async def fake(session, key, audio, **kw):
        async for _ in audio:
            pass
        raise AssertionError("the stream must raise NoSpeech")

    monkeypatch.setattr(speech_platform, "transcribe", fake)
    monkeypatch.setattr(
        speech_platform, "openai_client", lambda hass: type("C", (), {"api_key": "k"})()
    )
    await setup_assistant(hass, speech=True)
    usage = async_capture_events(hass, EVENT_USAGE)
    entity = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")

    async def silence():
        for _ in range(600):
            yield b"\x00" * 320
            await asyncio.sleep(0)

    result = await entity.async_process_audio_stream(METADATA, silence())
    assert result == stt.SpeechResult(None, stt.SpeechResultState.ERROR)
    assert usage == []


async def test_a_start_timeout_does_not_send_the_silence_to_the_backend(hass: HomeAssistant):
    class Watching(FakeSTT):
        finished = False

        async def async_process_audio_stream(self, metadata, stream):
            async for chunk in stream:
                self.read += len(chunk)
            self.finished = True  # a real backend starts transcribing here (whisper: seconds)
            return stt.SpeechResult("Thanks for watching.", stt.SpeechResultState.SUCCESS)

    backend = Watching("Fake")
    await add_backend(hass, backend)
    await setup_assistant(hass, speech=True, speech_backend="stt.fake")
    entity = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")

    async def silence():
        for _ in range(600):  # 6 s, the start timeout is 4 s
            yield b"\x00" * 320
            await asyncio.sleep(0)

    result = await entity.async_process_audio_stream(METADATA, silence())
    assert result == stt.SpeechResult(None, stt.SpeechResultState.ERROR)
    assert not backend.finished


async def test_smart_turn_ends_the_stream_for_any_backend(hass: HomeAssistant, monkeypatch):
    from custom_components.openvoicedisplay.end_of_turn import TurnSettings

    async def ask(audio: bytes) -> float:
        return 0.99

    monkeypatch.setattr(end_of_turn, "model_asker", lambda hass, model: ask)
    queue = [0.9] * 150 + [0.0] * 600
    monkeypatch.setattr(end_of_turn, "make_vad", lambda: lambda frame: queue.pop(0))
    backend = FakeSTT("Fake")
    await add_backend(hass, backend)
    entry = await setup_assistant(hass, speech=True, speech_backend="stt.fake")
    entry.runtime_data.turn = TurnSettings(object())
    entity = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech")

    async def chunks():
        for _ in range(750):
            yield b"\x00" * 320
            await asyncio.sleep(0)

    result = await entity.async_process_audio_stream(METADATA, chunks())
    assert result.text == "lights off"
    assert backend.read < 750 * 320 * 0.5  # ended shortly after the pause, not at 7.5 s


async def test_long_entity_stops_at_the_configured_maximum(hass: HomeAssistant, monkeypatch):
    queue = [0.9] * 4000
    monkeypatch.setattr(end_of_turn, "make_vad", lambda: lambda frame: queue.pop(0))
    backend = FakeSTT("Fake")
    await add_backend(hass, backend)
    await setup_assistant(hass, speech=True, speech_backend="stt.fake", speech_max_seconds=20)
    long = stt.async_get_speech_to_text_entity(hass, "stt.openvoicedisplay_speech_long_commands")

    async def chunks():
        for _ in range(4000):
            yield b"\x00" * 320
            await asyncio.sleep(0)

    await long.async_process_audio_stream(METADATA, chunks())
    assert 1999 * 320 <= backend.read <= 2001 * 320
