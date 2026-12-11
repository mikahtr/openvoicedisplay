"""Ending voice commands early when Smart Turn says the utterance is complete."""

import asyncio

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from custom_components.openvoicedisplay import end_of_turn
from custom_components.openvoicedisplay.const import SIGNAL_STT_STREAM
from custom_components.openvoicedisplay.end_of_turn import (
    StartTimeout,
    TurnDetector,
    TurnSettings,
    endpointed,
)
from tests.assistant_data import fake_assistant_data

CHUNK = b"\0\0" * 160  # 10 ms at 16 kHz
SECONDS = 0.01
SETTINGS = TurnSettings(model=None, pause=0.5, threshold=0.8)


def detector(answers: list[float | None], asked: list[bytes] | None = None) -> TurnDetector:
    async def ask(audio: bytes) -> float | None:
        if asked is not None:
            asked.append(audio)
        return answers.pop(0)

    return TurnDetector(ask, SETTINGS, 32000)


async def feed(turn: TurnDetector, seconds: float, *, speech: bool, in_command=True) -> bool:
    """Feed chunks; True as soon as the detector reports the turn complete."""
    for _ in range(round(seconds / SECONDS)):
        if turn.update(CHUNK, SECONDS, in_command, speech):
            return True
        await asyncio.sleep(0)
    return False


async def test_complete_turn_ends_shortly_after_the_pause():
    asked: list[bytes] = []
    turn = detector([0.95], asked)
    assert not await feed(turn, 1.0, speech=True)
    assert not await feed(turn, 0.49, speech=False)
    assert await feed(turn, 0.05, speech=False)
    assert len(asked) == 1
    assert len(asked[0]) == 1.25 * 32000  # asked ahead: speech plus 0.25 s of the pause


async def test_incomplete_turn_keeps_listening_and_asks_once_per_pause():
    asked: list[bytes] = []
    turn = detector([0.3, 0.9], asked)
    await feed(turn, 0.5, speech=True)
    assert not await feed(turn, 1.5, speech=False)
    assert len(asked) == 1
    await feed(turn, 0.5, speech=True)
    assert await feed(turn, 0.6, speech=False)
    assert len(asked) == 2


async def test_answer_arriving_after_new_speech_is_ignored():
    gate = asyncio.Event()

    async def ask(audio: bytes) -> float:
        await gate.wait()
        return 0.99

    turn = TurnDetector(ask, SETTINGS, 32000)
    await feed(turn, 0.5, speech=True)
    await feed(turn, 0.5, speech=False)
    assert not await feed(turn, 0.1, speech=True)
    gate.set()
    assert not await feed(turn, 0.3, speech=False)


async def test_service_failure_means_not_complete():
    turn = detector([None])
    await feed(turn, 0.5, speech=True)
    assert not await feed(turn, 1.5, speech=False)


async def test_no_question_outside_a_command():
    asked: list[bytes] = []
    turn = detector([0.99], asked)
    assert not await feed(turn, 2.0, speech=False, in_command=False)
    assert asked == []


async def test_only_the_last_eight_seconds_are_sent():
    asked: list[bytes] = []
    turn = detector([0.9], asked)
    await feed(turn, 10.0, speech=True)
    await feed(turn, 0.6, speech=False)
    assert len(asked[0]) == 8 * 32000


async def run_stream(hass, probabilities, monkeypatch, answer, *, own=False, signal=None):
    """Chunks with the given speech probabilities through the STT-side endpointer; chunks read."""

    async def ask(audio: bytes) -> float | None:
        return answer

    monkeypatch.setattr(end_of_turn, "model_asker", lambda hass, model: ask)
    queue = list(probabilities)
    monkeypatch.setattr(end_of_turn, "make_vad", lambda: lambda frame: queue.pop(0))

    async def chunks():
        for _ in probabilities:
            yield CHUNK

    stream, endpointer = await endpointed(hass, chunks(), own_segmenter=own)
    count = 0
    try:
        async for _ in stream:
            count += 1
            await asyncio.sleep(0)
    except end_of_turn.NoSpeech:  # giving up raises instead of ending the stream
        pass
    return count, endpointer


SPOKEN = [0.9] * 150 + [0.0] * 300  # 1.5 s speech, then 3 s silence


async def test_stream_ends_early_on_a_complete_turn(hass: HomeAssistant, monkeypatch):
    fake_assistant_data(hass, turn=SETTINGS)
    count, _ = await run_stream(hass, SPOKEN, monkeypatch, 0.9)
    assert 150 + 48 <= count <= 150 + 55


async def test_incomplete_turn_is_left_to_ha(hass: HomeAssistant, monkeypatch):
    """HA's segmenter ends the command; the entity reads on until HA stops sending."""
    fake_assistant_data(hass, turn=SETTINGS)
    count, _ = await run_stream(hass, SPOKEN, monkeypatch, 0.2)
    assert count == len(SPOKEN)


async def test_own_segmenter_ends_after_has_relaxed_pause(hass: HomeAssistant, monkeypatch):
    fake_assistant_data(hass, turn=SETTINGS)
    count, endpointer = await run_stream(hass, SPOKEN, monkeypatch, 0.2, own=True)
    assert 150 + 124 <= count <= 150 + 127  # 1.25 s
    assert endpointer.heard_speech


async def test_own_segmenter_allows_long_commands(hass: HomeAssistant, monkeypatch):
    long_talk = [0.9] * 3000 + [0.0] * 200  # 30 s, more than HA's 15 s limit
    count, _ = await run_stream(hass, long_talk, monkeypatch, None, own=True)
    assert count > 3000


async def test_own_segmenter_stops_at_sixty_seconds(hass: HomeAssistant, monkeypatch):
    count, _ = await run_stream(hass, [0.9] * 7000, monkeypatch, None, own=True)
    assert count <= 6001


@pytest.mark.parametrize("own", [False, True])
async def test_silence_after_the_wake_word_is_given_up(hass: HomeAssistant, monkeypatch, own):
    count, endpointer = await run_stream(hass, [0.0] * 1000, monkeypatch, None, own=own)
    assert 400 <= count <= 401 and not endpointer.heard_speech  # default 4 s


async def test_noise_without_speech_is_given_up(hass: HomeAssistant, monkeypatch):
    count, endpointer = await run_stream(hass, [0.1] * 1000, monkeypatch, None, own=True)
    assert 400 <= count <= 401 and not endpointer.heard_speech


@pytest.mark.parametrize("silence", [2.5, 3.0, 3.8])
async def test_late_command_is_not_cut(hass: HomeAssistant, monkeypatch, silence):
    """People pause after the wake word; speech that is under way at the limit counts."""
    late = [0.0] * int(silence * 100) + [0.9] * 150 + [0.0] * 300
    count, endpointer = await run_stream(hass, late, monkeypatch, None, own=True)
    assert endpointer.heard_speech
    assert count >= int(silence * 100) + 150 + 124


async def test_running_command_is_never_given_up(hass: HomeAssistant, monkeypatch):
    fake_assistant_data(hass, start_timeout=StartTimeout(1.0))
    spoken = [0.9] * 150 + [0.0] * 100 + [0.9] * 100 + [0.0] * 300
    count, _ = await run_stream(hass, spoken, monkeypatch, None, own=True)
    assert count >= 350 + 124


async def test_zero_start_timeout_waits(hass: HomeAssistant, monkeypatch):
    fake_assistant_data(hass, start_timeout=StartTimeout(0.0))
    count, _ = await run_stream(hass, [0.0] * 1000, monkeypatch, None, own=True)
    assert count == 1000


async def test_short_command_still_lasts_has_minimum(hass: HomeAssistant, monkeypatch):
    fake_assistant_data(hass, turn=SETTINGS)
    short = [0.9] * 40 + [0.0] * 300  # 0.4 s speech: HA's 1 s minimum ends at 1.0 s
    count, _ = await run_stream(hass, short, monkeypatch, 0.99, own=True)
    assert 100 + 48 <= count <= 100 + 55


async def test_audio_in_odd_sized_chunks_is_split_into_frames(hass: HomeAssistant, monkeypatch):
    seen: list[int] = []
    monkeypatch.setattr(
        end_of_turn, "make_vad", lambda: lambda frame: seen.append(len(frame)) or 0.0
    )

    async def chunks():
        yield b"\0" * 500
        yield b"\0" * 460

    stream, _ = await endpointed(hass, chunks(), own_segmenter=False)
    assert sum([len(c) async for c in stream]) == 960
    assert seen == [320, 320, 320]


async def test_closing_the_stream_cancels_a_pending_question(hass: HomeAssistant, monkeypatch):
    fake_assistant_data(hass, turn=SETTINGS)
    asked, cancelled = asyncio.Event(), asyncio.Event()

    async def ask(audio: bytes) -> float:
        asked.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    monkeypatch.setattr(end_of_turn, "model_asker", lambda hass, model: ask)
    queue = list(SPOKEN)
    monkeypatch.setattr(end_of_turn, "make_vad", lambda: lambda frame: queue.pop(0))

    async def chunks():
        for _ in SPOKEN:
            yield CHUNK

    stream, _ = await endpointed(hass, chunks(), own_segmenter=False)
    async for _ in stream:
        await asyncio.sleep(0)
        if asked.is_set():
            break
    await stream.aclose()
    await asyncio.wait_for(cancelled.wait(), 1)


async def test_model_errors_mean_not_sure(hass: HomeAssistant):
    class Broken:
        def predict(self, audio: bytes) -> float:
            raise RuntimeError("boom")

    class Fine:
        def predict(self, audio: bytes) -> float:
            return 0.93

    assert await end_of_turn.model_asker(hass, Broken())(b"\0\0") is None
    assert await end_of_turn.model_asker(hass, Fine())(b"\0\0") == 0.93


async def test_stream_start_and_end_are_signalled(hass: HomeAssistant, monkeypatch):
    """The display keeps its listening overlay while the satellite's audio still flows."""
    monkeypatch.setattr(end_of_turn, "listening_satellite", lambda hass: "sat1")
    seen = []
    async_dispatcher_connect(hass, SIGNAL_STT_STREAM, lambda *args: seen.append(args))
    count, _ = await run_stream(hass, SPOKEN, monkeypatch, 0.99)
    await hass.async_block_till_done()
    assert count > 0 and seen == [("sat1", True), ("sat1", False)]


async def test_real_vad_runs_on_audio():
    probability = end_of_turn.make_vad()
    assert 0.0 <= probability(CHUNK) <= 1.0


async def test_with_has_segmenter_the_entity_never_drops_a_transcript(hass, monkeypatch):
    """HA's VAD decides then; a mirror that saw no speech must not discard HA's command."""
    fake_assistant_data(hass, start_timeout=StartTimeout(0.0))
    count, endpointer = await run_stream(hass, [0.0] * 300, monkeypatch, None, own=False)
    assert count == 300 and not endpointer.heard_speech and not endpointer.no_speech


async def test_own_segmenter_without_speech_is_no_speech(hass, monkeypatch):
    fake_assistant_data(hass, start_timeout=StartTimeout(0.0))
    _, endpointer = await run_stream(hass, [0.0] * 300, monkeypatch, None, own=True)
    assert endpointer.no_speech


async def test_report_of_a_turn_ended_by_smart_turn(hass: HomeAssistant, monkeypatch):
    fake_assistant_data(hass, turn=SETTINGS)
    late = [0.0] * 100 + SPOKEN  # 1 s before speaking
    _, endpointer = await run_stream(hass, late, monkeypatch, 0.9)
    report = endpointer.report()
    assert report["end"] == "turn"
    assert report["turn_p"] == 0.9
    assert 1.0 <= report["speech_from"] <= 1.4  # HA's segmenter accepts speech after ~0.3 s
    assert report["speech_to"] == 2.5
    assert 2.98 <= report["audio_s"] <= 3.06


async def test_report_of_a_turn_ended_by_the_own_pause(hass: HomeAssistant, monkeypatch):
    fake_assistant_data(hass, turn=SETTINGS)
    _, endpointer = await run_stream(hass, SPOKEN, monkeypatch, 0.2, own=True)
    report = endpointer.report()
    assert report["end"] == "pause" and report["turn_p"] == 0.2


async def test_report_of_a_command_cut_at_sixty_seconds(hass: HomeAssistant, monkeypatch):
    _, endpointer = await run_stream(hass, [0.9] * 7000, monkeypatch, None, own=True)
    assert endpointer.report()["end"] == "max"


async def test_report_without_speech(hass: HomeAssistant, monkeypatch):
    _, endpointer = await run_stream(hass, [0.0] * 1000, monkeypatch, None, own=True)
    report = endpointer.report()
    assert report["end"] == "no_speech"
    assert report["speech_from"] is None and report["speech_to"] is None
    assert report["turn_p"] is None


async def test_report_when_the_stream_ends_first(hass: HomeAssistant, monkeypatch):
    """HA's segmenter (or the satellite) ended the command."""
    fake_assistant_data(hass, turn=SETTINGS)
    _, endpointer = await run_stream(hass, SPOKEN, monkeypatch, 0.2)
    assert endpointer.report()["end"] == "stream"
