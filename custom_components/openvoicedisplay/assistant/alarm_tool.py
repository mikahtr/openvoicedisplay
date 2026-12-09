"""LLM tool `alarm`: sets, lists or deletes an alarm of the asking device in the timer engine."""

import probatio as vol
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import llm
from homeassistant.util import dt as dt_util

from ..const import DOMAIN
from ..timers.engine import ENGINE
from ..timers.models import Kind
from ..timers.stop import resolve_device

TOOL_NAME = "alarm"


class AlarmTool(llm.Tool):
    integration = DOMAIN
    annotations = llm.ToolAnnotations(destructive=True, idempotent=False, open_world=False)

    name = TOOL_NAME
    description = (
        "Set, list or delete an alarm. time is HH:MM (24 h) and not needed for list; a new "
        "alarm rings at the next occurrence of that time, delete removes the alarms set for "
        "exactly that time."
    )
    parameters = vol.Schema(
        {vol.Required("action"): vol.In(["set", "list", "delete"]), vol.Optional("time"): str}
    )

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        device = resolve_device(hass, llm_context.device_id)
        if device is None:
            return llm.ToolResult({"error": "no device"}, error=True)
        engine = hass.data[ENGINE]
        args = tool_input.tool_args
        if args["action"] == "list":
            return llm.ToolResult(
                {
                    "alarms": [
                        dt_util.as_local(t.expires).isoformat()
                        for t in engine.list(device)
                        if t.kind is Kind.ALARM
                    ]
                }
            )
        clock = dt_util.parse_time(str(args.get("time", "")))
        if clock is None:
            return llm.ToolResult({"error": "time must be HH:MM"}, error=True)
        if args["action"] == "set":
            try:
                timer = engine.start(device, Kind.ALARM, at=f"{clock:%H:%M}")
            except ServiceValidationError as err:
                return llm.ToolResult({"error": str(err)}, error=True)
            return llm.ToolResult(
                {"ok": True, "rings": dt_util.as_local(timer.expires).isoformat()}
            )
        old = [
            t
            for t in engine.list(device)
            if t.kind is Kind.ALARM
            and dt_util.as_local(t.expires).time().replace(second=0, microsecond=0) == clock
        ]
        for timer in old:
            engine.cancel(timer.id)
        return llm.ToolResult({"deleted": len(old)})
