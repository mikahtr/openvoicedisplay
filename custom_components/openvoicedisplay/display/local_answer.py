"""Text or list view for commands HA answered locally.

On `responding` the newest assist pipeline run of this device is read from HA's pipeline debug
store (internal API, checked against HA 2026.10.4): the intent must have ended less than 15 s ago,
locally, with a speech that is neither '' nor '*'."""

import re
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from ..assistant.pipeline_runs import pipeline_runs
from ..features import FeatureOptions
from .controller import Mode
from .text import font_size

MAX_AGE = timedelta(seconds=15)
# assist_pipeline's own event names, spelled out: importing its pipeline module pulls in tts
INTENT_START = "intent-start"
INTENT_END = "intent-end"


def _newest_run(
    hass: HomeAssistant, device_id: str
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """(INTENT_START, INTENT_END) data and end time of the newest run of the device."""
    best: Any = None
    for runs in pipeline_runs(hass).values():
        for run in runs.values():
            start = next((e for e in run.events if e.type == INTENT_START), None)
            mine = start and (start.data or {}).get("device_id") == device_id
            if mine and (best is None or run.timestamp > best.timestamp):
                best = run
    if best is None:
        return None
    start = next(e for e in best.events if e.type == INTENT_START)
    end = next((e for e in best.events if e.type == INTENT_END), None)
    if end is None:
        return None
    ended = dt_util.parse_datetime(end.timestamp)
    if ended is None or dt_util.utcnow() - ended >= MAX_AGE:
        return None
    return start.data or {}, {**(end.data or {}), "ended": ended}


async def async_setup(hass: HomeAssistant, entry: ConfigEntry) -> Callable[[], None] | None:
    display = entry.runtime_data.display
    options = FeatureOptions.from_entry(entry)
    if display is None:
        return None
    settings = entry.runtime_data.settings
    device_id = entry.runtime_data.device_id

    @callback
    def changed(event: Event[EventStateChangedData]) -> None:
        new, old = event.data["new_state"], event.data["old_state"]
        if (
            not settings.local_answers
            or new is None
            or new.state != "responding"
            or (old and old.state == "responding")
        ):
            return
        if (found := _newest_run(hass, device_id)) is None:
            return
        start, end = found
        if end.get("processed_locally") is not True:
            return
        response = (end.get("intent_output") or {}).get("response") or {}
        text = str(((response.get("speech") or {}).get("plain") or {}).get("speech") or "").strip()
        if text in ("", "*"):
            return
        success = (response.get("data") or {}).get("success") or []
        todo = next(
            (i for t in success if re.match(r"todo\.", i := str(t.get("id") or ""))),
            "",
        )
        if todo:
            display.show(options.list_view, {"entity": todo})
        elif display.mode is not Mode.HOLD:
            display.show(
                options.local_answer_view,
                {
                    "message": text,
                    "font_size": font_size(text),
                    "question": start.get("intent_input") or "",
                },
            )

    return async_track_state_change_event(hass, entry.runtime_data.links.satellite, changed)
