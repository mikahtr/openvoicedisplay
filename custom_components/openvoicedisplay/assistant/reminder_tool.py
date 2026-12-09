"""LLM tool `reminder`: sets, lists or deletes reminders of the asking device."""

import probatio as vol
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import llm
from homeassistant.util import dt as dt_util

from ..const import DOMAIN
from ..timers.engine import ENGINE
from ..timers.models import Kind, Status
from ..timers.stop import resolve_device


class ReminderTool(llm.Tool):
    integration = DOMAIN
    annotations = llm.ToolAnnotations(destructive=True, idempotent=False, open_world=False)

    name = "reminder"
    description = (
        "Set, list or delete a reminder. Set needs text and either at (HH:MM 24 h, next "
        "occurrence, or an ISO date and time) or minutes from now. Delete removes the "
        "reminders with exactly that text."
    )
    parameters = vol.Schema(
        {
            vol.Required("action"): vol.In(["set", "list", "delete"]),
            vol.Optional("text"): str,
            vol.Optional("at"): str,
            vol.Optional("minutes"): vol.All(vol.Coerce(int), vol.Range(min=1)),
        }
    )

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        device = resolve_device(hass, llm_context.device_id)
        if device is None:
            return llm.ToolResult({"error": "no device"}, error=True)
        engine = hass.data[ENGINE]
        args = tool_input.tool_args
        mine = [
            t
            for t in engine.list(device)
            if t.kind is Kind.REMINDER and t.status is not Status.PENDING
        ]
        if args["action"] == "list":
            return llm.ToolResult(
                {
                    "reminders": [
                        {"text": t.name, "at": dt_util.as_local(t.expires).isoformat()}
                        for t in mine
                    ]
                }
            )
        text = str(args.get("text", "")).strip()
        if args["action"] == "delete":
            old = [t for t in mine if t.name.lower() == text.lower()]
            for timer in old:
                engine.cancel(timer.id)
            return llm.ToolResult({"deleted": len(old)})
        if not text or ("at" in args) == ("minutes" in args):
            return llm.ToolResult({"error": "give text and either at or minutes"}, error=True)
        try:
            timer = engine.start(
                device,
                Kind.REMINDER,
                seconds=args["minutes"] * 60 if "minutes" in args else None,
                at=args.get("at"),
                name=text,
            )
        except (ValueError, ServiceValidationError) as err:
            return llm.ToolResult({"error": str(err)}, error=True)
        return llm.ToolResult({"ok": True, "due": dt_util.as_local(timer.expires).isoformat()})
