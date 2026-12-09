"""The last runs of the assist pipelines, read from HA's debug store (assist_pipeline internal:
`PipelineData.pipeline_debug`, pinned by tests/test_pipeline_runs.py)."""

import logging
from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util.hass_dict import HassKey

_LOGGER = logging.getLogger(__name__)

# assist_pipeline's own key, spelled out: importing its pipeline module pulls in tts
KEY_ASSIST_PIPELINE: HassKey[Any] = HassKey("assist_pipeline")
_warned = False


def pipeline_runs(hass: HomeAssistant) -> Mapping[str, Mapping[str, Any]]:
    """Debug runs by pipeline id, then run id. Empty when assist_pipeline is not loaded; empty and
    logged once when its data lacks the store (HA moved it)."""
    global _warned
    if (data := hass.data.get(KEY_ASSIST_PIPELINE)) is None:
        return {}
    runs: Mapping[str, Mapping[str, Any]] | None = getattr(data, "pipeline_debug", None)
    if runs is None:
        if not _warned:
            _warned = True
            _LOGGER.warning(
                "assist_pipeline has no pipeline_debug store: turn log and local answers "
                "see no pipeline runs"
            )
        return {}
    return runs
