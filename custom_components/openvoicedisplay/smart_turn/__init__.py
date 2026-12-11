"""Smart Turn v3.2 (pipecat-ai, BSD-2-Clause): is a spoken utterance complete?

The model file is downloaded once from Hugging Face (pinned by sha256) and run with numpy alone
(onnx_lite), so nothing beyond Home Assistant itself has to be installed."""

import asyncio
import hashlib
import logging
from pathlib import Path

import numpy as np
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from ..const import DOMAIN, user_agent
from . import onnx_lite
from .features import N_SAMPLES, log_mel

_LOGGER = logging.getLogger(__name__)

# fp32 export: the int8 one ("-cpu") gives wrong results on x86 CPUs without VNNI
MODEL_URL = "https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/main/smart-turn-v3.2-gpu.onnx"
MODEL_SHA256 = "ab8dc64b88713f90b571c15b714bd1330e6c883cad8763dacf65c9376dc539be"
DOWNLOAD_TIMEOUT = 300


class SmartTurn:
    def __init__(self, graph: onnx_lite.Graph) -> None:
        self._graph = graph

    @classmethod
    def from_bytes(cls, model: bytes) -> SmartTurn:
        return cls(onnx_lite.load(model))

    def predict(self, pcm: bytes) -> float:
        """Probability that the utterance in `pcm` (s16le, 16 kHz, mono; last 8 s) is complete."""
        audio = np.frombuffer(pcm, dtype="<i2")[-N_SAMPLES:].astype(np.float32) / 32768.0
        (logits,) = onnx_lite.run(self._graph, {"input_features": log_mel(audio)[None]})
        return float(logits.reshape(-1)[0])


def model_path(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(".storage", f"{DOMAIN}.smart_turn_v3_2.onnx"))


async def async_load(hass: HomeAssistant) -> SmartTurn:
    """The model, downloaded on first use. Raises if it cannot be fetched or verified."""
    path = model_path(hass)
    data = await hass.async_add_executor_job(_read_verified, path)
    if data is None:
        _LOGGER.info("Downloading the Smart Turn model (32 MB) from %s", MODEL_URL)
        async with asyncio.timeout(DOWNLOAD_TIMEOUT):
            async with async_get_clientsession(hass).get(
                MODEL_URL, headers={"User-Agent": user_agent(hass)}
            ) as response:
                response.raise_for_status()
                data = await response.read()
        if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
            raise ValueError("downloaded Smart Turn model has an unexpected checksum")
        await hass.async_add_executor_job(_write, path, data)
    return await hass.async_add_executor_job(SmartTurn.from_bytes, data)


def _read_verified(path: Path) -> bytes | None:
    if not path.exists():
        return None
    data = path.read_bytes()
    return data if hashlib.sha256(data).hexdigest() == MODEL_SHA256 else None


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_bytes(data)
    partial.replace(path)
