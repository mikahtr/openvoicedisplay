"""A fake AI task provider entity on HA's real ai_task component (no network)."""

import asyncio
from typing import Any

import probatio
from homeassistant.components import ai_task, conversation
from homeassistant.components.ai_task.const import DATA_COMPONENT, DATA_PREFERENCES
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component


class FakeTask(ai_task.AITaskEntity):
    """answer: the data returned, a function of the task giving it, or an exception raised;
    stats: one per model round; calls: {"model": entity id, "instructions", "schema"} per task."""

    _attr_supported_features = ai_task.AITaskEntityFeature.GENERATE_DATA

    def __init__(self, answer: Any, stats: list[dict] | None = None, name: str = "fake") -> None:
        self.answer, self.stats, self.tasks = answer, stats or [], []
        self.calls: list[dict[str, Any]] = []
        self.delay = 0.0
        self._attr_name = name
        self._attr_unique_id = name

    async def _async_generate_data(
        self, task: ai_task.GenDataTask, chat_log: conversation.ChatLog
    ) -> ai_task.GenDataTaskResult:
        self.tasks.append(task)
        schema = probatio.to_openapi(task.structure) if task.structure else None
        self.calls.append(
            {"model": self.entity_id, "instructions": task.instructions, "schema": schema}
        )
        for s in self.stats:
            chat_log.async_trace({"stats": s})
        if self.delay:
            await asyncio.sleep(self.delay)
        if isinstance(self.answer, Exception):
            raise self.answer
        data = self.answer(self.calls[-1]) if callable(self.answer) else self.answer
        return ai_task.GenDataTaskResult(conversation_id=chat_log.conversation_id, data=data)


async def add_fake_task(
    hass: HomeAssistant,
    answer: Any,
    stats: list[dict] | None = None,
    name: str = "fake",
    preferred: bool = False,
) -> FakeTask:
    """preferred: also HA's preferred AI task entity (what an empty module option uses)."""
    for component in ("homeassistant", "ai_task"):
        assert await async_setup_component(hass, component, {})
    entity = FakeTask(answer, stats, name)
    await hass.data[DATA_COMPONENT].async_add_entities([entity])
    if preferred:
        hass.data[DATA_PREFERENCES].gen_data_entity_id = entity.entity_id
    return entity
