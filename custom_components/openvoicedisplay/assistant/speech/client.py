"""Speech to text with OpenAI's transcription endpoint, uploaded while the user speaks.

The audio goes up as FLAC (lossless, about half the size of WAV) in a chunked multipart request
that starts with the first audio chunk. When the speaker stops, only the end of the file and the
model's own time (~0.3 s) are left. Measured: 0.47-0.49 s after the end of speech,
against 0.54-1.6 s for uploading the whole WAV afterwards (that upload varied with the line)."""

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncGenerator, AsyncIterable, Awaitable, Callable

import aiohttp

_LOGGER = logging.getLogger(__name__)
URL = "https://api.openai.com/v1/audio/transcriptions"
TIMEOUT = aiohttp.ClientTimeout(total=120)  # the request lasts as long as the command (≤ 60 s)
SAMPLE_RATE = 16000
SAMPLE_WIDTH = 2
MAX_COPY_BYTES = 60 * SAMPLE_RATE * SAMPLE_WIDTH  # the command limit; FLAC is smaller than PCM
MIN_RETRY_SECONDS = 5.0  # no retry if less of the overall timeout is left


class TranscriptionError(Exception):
    """The service did not return a transcript."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class _Copy:
    """The FLAC sent so far, kept for one retry; dropped once it is longer than a command can be."""

    def __init__(self) -> None:
        self.data: bytearray | None = bytearray()

    def add(self, chunk: bytes) -> None:
        if self.data is not None:
            self.data += chunk
            if len(self.data) > MAX_COPY_BYTES:
                self.data = None


def _retryable(err: Exception) -> bool:
    """A broken connection, a timeout or a 5xx; never a 4xx (the same request fails again)."""
    if isinstance(err, TranscriptionError):
        return err.status is not None and err.status >= 500
    return isinstance(err, aiohttp.ClientError | TimeoutError)


def _fields(
    model: str, language: str | None, prompt: str, keywords: list[str]
) -> list[tuple[str, str]]:
    fields = [("model", model), ("temperature", "0"), ("response_format", "json")]
    if language:
        fields.append(("language", language))
    if prompt:
        fields.append(("prompt", prompt))
    fields += [("keywords[]", k) for k in keywords]
    return fields


async def transcribe(
    session: aiohttp.ClientSession,
    api_key: str,
    audio: AsyncIterable[bytes],
    *,
    ffmpeg: str,
    model: str,
    language: str | None = None,
    prompt: str = "",
    keywords: list[str] | None = None,
    url: str = URL,
    timing: dict[str, int] | None = None,
) -> tuple[str, float]:
    """Transcript and audio seconds of 16 kHz mono s16le `audio`, sent while it arrives.
    `timing` gets `after_audio_ms`: from the end of the audio to the transcript."""
    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        *("-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(SAMPLE_RATE)),
        # raw input needs no probing: ffmpeg 6 otherwise waits for seconds of audio before encoding
        *("-ac", "1", "-probesize", "32", "-analyzeduration", "0"),
        *("-i", "pipe:0", "-f", "flac", "pipe:1"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    received = 0
    aborted: list[Exception] = []  # why the audio stopped before its end (e.g. no speech)
    marks = {"start": time.monotonic()}
    deadline = marks["start"] + (TIMEOUT.total or 0)

    def mark(name: str) -> None:
        marks.setdefault(name, time.monotonic())

    async def feed() -> None:
        nonlocal received
        assert proc.stdin is not None  # stdin=PIPE above
        try:
            async for chunk in audio:
                received += len(chunk)
                proc.stdin.write(chunk)
                await proc.stdin.drain()
        except Exception as err:
            aborted.append(err)  # before the finally: the body must see it before the tail
            raise
        finally:
            mark("audio_end")
            proc.stdin.close()

    boundary = uuid.uuid4().hex
    copy = _Copy()
    chunks: asyncio.Queue[bytes | None] = asyncio.Queue()
    head = "".join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
        for name, value in _fields(model, language, prompt, keywords or [])
    ) + (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
        'filename="audio.flac"\r\nContent-Type: audio/flac\r\n\r\n'
    )
    tail = f"\r\n--{boundary}--\r\n"

    async def pump() -> None:
        """Reads the FLAC as it is made, whether or not a request is still taking it."""
        assert proc.stdout is not None  # stdout=PIPE above
        try:
            while chunk := await proc.stdout.read(16384):
                copy.add(chunk)
                chunks.put_nowait(chunk)
        finally:
            chunks.put_nowait(None)

    async def body() -> AsyncGenerator[bytes]:
        mark("connected")  # aiohttp pulls the body once it has a connection: ~0 ms when reused
        yield head.encode()
        while (chunk := await chunks.get()) is not None:
            yield chunk
        if aborted:
            raise aborted[0]  # the request ends without its tail: nothing is transcribed or billed
        yield tail.encode()
        mark("sent")

    async def post(data: AsyncIterable[bytes] | bytes, timeout: aiohttp.ClientTimeout) -> str:
        async with session.post(
            url,
            data=data,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
            timeout=timeout,
        ) as response:
            mark("response")
            if response.status != 200:
                raise TranscriptionError(
                    f"{response.status}: {(await response.text())[:200]}", response.status
                )
            try:
                return str((await response.json()).get("text") or "")
            except (aiohttp.ClientError, ValueError) as err:  # a valid response: not retried
                raise TranscriptionError(f"unreadable response: {err}", response.status) from err

    feeder = asyncio.create_task(feed())
    pumper = asyncio.create_task(pump())
    try:
        try:
            text = await post(body(), TIMEOUT)
        except Exception as err:
            if aborted:
                raise aborted[0] from None  # not a failure of the service: no retry
            if not _retryable(err) or copy.data is None:
                raise
            text = await _retry(err, post, feeder, pumper, copy, head, tail, deadline)
        await feeder
    finally:
        for task in (feeder, pumper):
            if not task.done():
                task.cancel()
        copy.data = None
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        _log_timing(marks)
        if timing is not None and "audio_end" in marks:
            timing["after_audio_ms"] = round((time.monotonic() - marks["audio_end"]) * 1000)
    if not received:
        raise TranscriptionError("no audio")
    return text.strip(), received / (SAMPLE_WIDTH * SAMPLE_RATE)


async def _retry(
    first: Exception,
    post: Callable[[bytes, aiohttp.ClientTimeout], Awaitable[str]],
    feeder: asyncio.Task[None],
    pumper: asyncio.Task[None],
    copy: _Copy,
    head: str,
    tail: str,
    deadline: float,
) -> str:
    """Wait for the rest of the audio, then upload the whole file once, in time."""
    wait = deadline - time.monotonic() - MIN_RETRY_SECONDS
    if wait <= 0:
        raise first
    try:
        async with asyncio.timeout(wait):
            await asyncio.gather(feeder, pumper)
    except TimeoutError:
        raise first from None
    if copy.data is None or not copy.data:
        raise first
    _LOGGER.warning("Speech upload failed (%s), retrying once as a complete file", first)
    data = head.encode() + bytes(copy.data) + tail.encode()
    return await post(data, aiohttp.ClientTimeout(total=max(deadline - time.monotonic(), 1.0)))


def _log_timing(marks: dict[str, float]) -> None:
    """Where the time after the end of the audio goes (debug). `connect` is how long aiohttp needed
    for a connection (TLS included): ~0 ms when the connection was reused."""
    if not _LOGGER.isEnabledFor(logging.DEBUG):
        return
    end = marks.get("audio_end")
    parts = (
        [f"connect {(marks['connected'] - marks['start']) * 1000:.0f} ms"]
        if ("connected" in marks)
        else []
    )
    if end is not None:
        parts += [
            f"{name} +{(marks[name] - end) * 1000:.0f} ms"
            for name in ("sent", "response")
            if name in marks
        ]
        parts.append(f"total +{(time.monotonic() - end) * 1000:.0f} ms after audio end")
    _LOGGER.debug("Speech timing: %s", ", ".join(parts) or "no audio")
