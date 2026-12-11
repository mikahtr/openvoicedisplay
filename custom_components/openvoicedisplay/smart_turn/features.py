"""Whisper log-mel features in pure numpy, as WhisperFeatureExtractor(chunk_length=8) has them."""

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

SAMPLE_RATE = 16000
N_SAMPLES = 8 * SAMPLE_RATE
N_FFT = 400
HOP = 160
N_MELS = 80


def _hz_to_mel(hz):
    hz = np.asarray(hz, dtype=np.float64)
    return np.where(
        hz >= 1000.0,
        15.0 + np.log(np.maximum(hz, 1000.0) / 1000.0) * 27.0 / np.log(6.4),
        3.0 * hz / 200.0,
    )


def _mel_to_hz(mel):
    mel = np.asarray(mel, dtype=np.float64)
    return np.where(
        mel >= 15.0, 1000.0 * np.exp(np.log(6.4) / 27.0 * (mel - 15.0)), 200.0 * mel / 3.0
    )


def _mel_filters():
    """Slaney-scale, Slaney-normalized triangular filters, shape (N_MELS, N_FFT // 2 + 1)."""
    edges = _mel_to_hz(np.linspace(_hz_to_mel(0.0), _hz_to_mel(SAMPLE_RATE / 2), N_MELS + 2))
    fft_freqs = np.linspace(0, SAMPLE_RATE // 2, N_FFT // 2 + 1)
    slopes = edges[None, :] - fft_freqs[:, None]
    down = -slopes[:, :-2] / np.diff(edges)[:-1]
    up = slopes[:, 2:] / np.diff(edges)[1:]
    filters = np.maximum(0.0, np.minimum(down, up)) * (2.0 / (edges[2:] - edges[:-2]))
    return filters.T


_WINDOW = np.hanning(N_FFT + 1)[:-1]  # periodic Hann
_FILTERS = _mel_filters()


def log_mel(audio: np.ndarray) -> np.ndarray:
    """Return (N_MELS, 800) float32 features for float audio in [-1, 1].

    Audio is cut to its last 8 s or zero-padded at the start (end of speech stays at the end),
    then normalized to zero mean / unit variance over the whole 8 s, like pipecat's reference.
    """
    x = audio.astype(np.float32)[-N_SAMPLES:]
    x = np.pad(x, (N_SAMPLES - len(x), 0))
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)
    padded = np.pad(x.astype(np.float64), (N_FFT // 2, N_FFT // 2), mode="reflect")
    frames = sliding_window_view(padded, N_FFT)[::HOP] * _WINDOW
    power = np.abs(np.fft.rfft(frames, axis=-1)) ** 2
    mel = np.log10(np.maximum(1e-10, _FILTERS @ power.T))[:, :-1]
    mel = np.maximum(mel, mel.max() - 8.0)
    return ((mel + 4.0) / 4.0).astype(np.float32)
