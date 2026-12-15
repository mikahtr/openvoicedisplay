"""Local device commands: per-language hassil templates from ``lang/<lang>.json``
(section ``local_commands``) are written as custom sentences. Home Assistant fills ``{name}`` from
the exposed entities and resolves, executes and answers; a name that resolves to none or several
entities makes it decline, and the pipeline then hands the sentence to the LLM."""

import logging
import os
import re
from pathlib import Path
from typing import Any

import probatio as vol
import yaml
from hassil import Intents
from hassil.parse_expression import parse_sentence
from homeassistant.components.conversation import ConversationInput
from homeassistant.components.conversation.agent_manager import get_agent_manager
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import (
    Context,
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.helpers import config_validation as cv

from ...const import BUILT_IN_AGENT, DOMAIN
from ...resources import lang_data, languages_with
from ...services_helpers import register_intent, register_service
from ..command_history import CommandHistory
from ..llm_api import exposed_entities
from ..modules import running_instance
from .undo import UndoIntentHandler

_LOGGER = logging.getLogger(__name__)

SECTION = "local_commands"
FILE = f"{DOMAIN}_local_commands.yaml"
HEADER = f"# Written by the {DOMAIN} local commands module; changes are overwritten.\n"
LISTS = {  # lists Home Assistant fills for every language
    "name",
    "area",
    "brightness",
    "timer_name",
    "timer_hours",
    "timer_minutes",
    "timer_seconds",
}


def _ours(path: Path) -> bool:
    """Whether a file is one this module wrote (a user's own file with that name stays alone)."""
    with path.open(encoding="utf-8") as file:
        return file.readline() == HEADER


def build_sentences(language: str) -> dict[str, Any]:
    """The custom-sentences document for one language."""
    data = lang_data(language, SECTION)
    intents: dict[str, Any] = {}
    for group in data["groups"]:
        item = {
            k: group[k]
            for k in ("sentences", "slots", "requires_context", "response")
            if k in group
        }
        intents.setdefault(group["intent"], {"data": []})["data"].append(item)
    return {"language": language, "expansion_rules": data["expansion_rules"], "intents": intents}


def _validate(document: dict[str, Any]) -> None:
    """Raise when a template could break Home Assistant's loading of the language: a syntax error,
    an undefined ``<rule>`` or a ``{list}`` Home Assistant does not provide."""
    rules = document["expansion_rules"]
    for sentence in [*rules.values(), *_sentences(document)]:
        parse_sentence(sentence)
        for rule in re.findall(r"<(\w+)>", sentence):
            if rule not in rules:
                raise ValueError(f"undefined rule <{rule}> in {sentence!r}")
        for name in re.findall(r"\{(\w+)(?::\w+)?\}", sentence):
            if name not in LISTS:
                raise ValueError(f"unknown list {{{name}}} in {sentence!r}")
    Intents.from_dict(document)


def _sentences(document: dict[str, Any]) -> list[str]:
    return [
        sentence
        for group in document["intents"].values()
        for item in group["data"]
        for sentence in item["sentences"]
    ]


def _path(hass: HomeAssistant, language: str) -> Path:
    return Path(hass.config.path("custom_sentences", language, FILE))


def _write(path: Path, text: str) -> bool:
    """Write the file atomically unless it already has this content; True when it changed."""
    if path.is_file():
        if not _ours(path):
            _LOGGER.warning("Local commands: %s is not ours, left alone", path)
            return False
        if path.read_text(encoding="utf-8") == text:
            return False
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")  # outside HA's *.yaml glob
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)
    return True


def _remove(paths: list[Path]) -> bool:
    found = [p for p in paths if p.is_file() and _ours(p)]
    for path in found:
        path.unlink()
    return bool(found)


async def _reload(hass: HomeAssistant) -> None:
    if hass.services.has_service("conversation", "reload"):
        await hass.services.async_call("conversation", "reload", blocking=True)


async def async_remove_files(hass: HomeAssistant) -> None:
    """Remove the files this module wrote (module switched off)."""
    languages = await hass.async_add_executor_job(languages_with, SECTION)
    paths = [_path(hass, language) for language in languages]
    if await hass.async_add_executor_job(_remove, paths):
        await _reload(hass)


class LocalCommands:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def async_setup(self) -> None:
        changed = False
        for language in await self.hass.async_add_executor_job(languages_with, SECTION):
            path = _path(self.hass, language)
            try:
                document = build_sentences(language)
                _validate(document)
            except Exception:  # one broken template disables all custom sentences of a language
                _LOGGER.exception("Local commands: invalid templates for %s, skipped", language)
                changed |= await self.hass.async_add_executor_job(_remove, [path])
                continue
            text = HEADER + yaml.safe_dump(document, allow_unicode=True, sort_keys=False)
            changed |= await self.hass.async_add_executor_job(_write, path, text)
        if changed:
            await _reload(self.hass)

    def register_undo(self, entry: ConfigEntry, history: CommandHistory) -> None:
        register_intent(self.hass, entry, UndoIntentHandler(history))


def async_register_services(hass: HomeAssistant) -> None:
    async def report(call: ServiceCall) -> ServiceResponse:
        running_instance(hass, "local_commands")
        language = call.data.get("language") or hass.config.language
        entities: Any = await async_report(hass, language)
        return {"entities": entities}

    register_service(
        hass,
        "local_commands_report",
        report,
        vol.Schema({vol.Optional("language"): cv.string}),
        SupportsResponse.ONLY,
        admin=True,
    )


async def _recognize(agent: Any, user_input: ConversationInput) -> list[Any]:
    """Strict matches of the built-in agent: a list of candidates from HA 2026.12, one before."""
    if recognize := getattr(agent, "async_recognize_intents", None):
        return list(await recognize(user_input, strict_intents_only=True))
    result = await agent.async_recognize_intent(user_input, strict_intents_only=True)
    return [result] if result else []


async def async_report(hass: HomeAssistant, language: str) -> list[dict[str, Any]]:
    """For each exposed entity the example phrases and whether Home Assistant matches them locally
    (strict matching, as the pipeline does with prefer-local-intents). Nothing is executed."""
    if language not in await hass.async_add_executor_job(languages_with, SECTION):
        return []
    groups = [g for g in lang_data(language, SECTION)["groups"] if g.get("examples")]
    agent = get_agent_manager(hass).default_agent
    if agent is None:
        return []
    entities = exposed_entities(hass)
    counts: dict[str, int] = {}
    for entity in entities:
        counts[entity["name"].casefold()] = counts.get(entity["name"].casefold(), 0) + 1
    rows = []
    for entity in entities:
        name, domain = entity["name"], entity["entity_id"].split(".")[0]
        phrases = []
        for group in groups:
            if group["slots"]["domain"] != domain:
                continue
            for example in group["examples"]:
                text = example.replace("{name}", name)
                results = await _recognize(
                    agent,
                    ConversationInput(
                        text=text,
                        context=Context(),
                        conversation_id=None,
                        device_id=None,
                        satellite_id=None,
                        language=language,
                        agent_id=BUILT_IN_AGENT,
                    ),
                )
                local = any(
                    result.intent.name == group["intent"]
                    and (matched := result.entities.get("name"))
                    and str(matched.value).casefold() == name.casefold()
                    for result in results
                )
                phrases.append({"text": text, "local": local})
        if phrases:
            rows.append(
                {
                    "entity_id": entity["entity_id"],
                    "name": name,
                    "shared_name": counts[name.casefold()] > 1,
                    "phrases": phrases,
                }
            )
    return rows
