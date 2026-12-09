"""Assist pipelines of Home Assistant, imported when used: assist_pipeline is loaded in a voice
setup, OpenVoiceDisplay does not require it otherwise."""

from typing import Any

from homeassistant.core import HomeAssistant


def async_get_pipeline(hass: HomeAssistant, pipeline_id: str | None = None) -> Any:
    """The pipeline of the id, the preferred one without."""
    from homeassistant.components.assist_pipeline import async_get_pipeline as get

    return get(hass, pipeline_id=pipeline_id)


def async_get_pipelines(hass: HomeAssistant) -> list[Any]:
    from homeassistant.components.assist_pipeline import async_get_pipelines as get_all

    return get_all(hass)


async def async_update_pipeline(hass: HomeAssistant, pipeline: Any, **changes: Any) -> None:
    from homeassistant.components.assist_pipeline import async_update_pipeline as update

    await update(hass, pipeline, **changes)
