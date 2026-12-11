"""Pending reminders of the asking device in the assistant: the prompt lists them (asks to
mention new ones once, marks them mentioned) and a tool confirms them."""

import probatio as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm
from homeassistant.util import dt as dt_util

from ..const import DOMAIN
from ..texts import text
from ..timers.engine import ENGINE
from ..timers.models import Timer

TOOL_NAME = "reminder_done"


def pending_prompt(hass: HomeAssistant, device_id: str | None, language: str) -> str:
    """Prompt lines about the device's pending reminders ("" = none); marks them mentioned."""
    if not device_id:
        return ""
    engine = hass.data[ENGINE]
    pending = engine.pending(device_id)
    if not pending:
        return ""
    for timer in pending:  # the assistant took over: a later "yes" is not for the reminder
        engine.unmark_announced(timer.id)

    today = dt_util.now().date()

    def when(timer: Timer) -> str:
        local = dt_util.as_local(timer.expires)
        return f"{local:%H:%M}" if local.date() == today else f"{local:%Y-%m-%d %H:%M}"

    def items(timers: list[Timer]) -> str:
        return ", ".join(
            f"{t.name.strip() or text(language, 'reminders.unnamed')} ({when(t)})" for t in timers
        )

    new = [t for t in pending if not t.mentioned]
    known = [t for t in pending if t.mentioned]
    lines = [text(language, "reminders.prompt_new", items=items(new))] if new else []
    if known:
        lines.append(text(language, "reminders.prompt_known", items=items(known)))
    lines.append(text(language, "reminders.prompt_tool", tool=TOOL_NAME))
    for timer in new:
        engine.mark(timer.id, mentioned=True)
    return " ".join(lines)


class ReminderDoneTool(llm.Tool):
    """Confirms pending reminders of the asking device (all, or those whose text contains name)."""

    integration = DOMAIN
    annotations = llm.ToolAnnotations(destructive=False, idempotent=True, open_world=False)

    name = TOOL_NAME
    description = (
        "Marks pending reminders as done after the user confirmed them. "
        "name: part of the reminder text; leave it out to confirm all."
    )
    parameters = vol.Schema({vol.Optional("name"): str})

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        engine = hass.data[ENGINE]
        query = str(tool_input.tool_args.get("name") or "").strip().lower()
        done = [t for t in engine.pending(llm_context.device_id or "") if query in t.name.lower()]
        for timer in done:
            engine.cancel(timer.id)
        return llm.ToolResult({"confirmed": [t.name for t in done]})
