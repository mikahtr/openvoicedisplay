"""Websocket API of the panel's setup page: what is set up, what is missing, one next step per row.

Everything is derived from Home Assistant's state; the rows carry data and text keys, the panel
translates. The rows are `{key, state, lines: [{text, values}], action}` with state `done`,
`missing` or `optional` and an action of `{id, text, href?, choices?}` or None."""

from typing import Any
from urllib.parse import quote

import probatio as vol
from homeassistant.components import conversation, stt, tts, websocket_api
from homeassistant.config_entries import SOURCE_INTEGRATION_DISCOVERY, ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import translation
from homeassistant.util import language as language_util

from .. import settings
from ..ai.provider import llm_api_active
from ..assistant.modules import is_enabled, option_sections
from ..assistant.option_form import SectionForm
from ..assistant.options_flow import lacking_ai_tasks
from ..const import (
    BACKEND_OPENAI,
    BUILT_IN_AGENT,
    CONF_LANGUAGE,
    CONF_MAIN_AGENT,
    CONF_SATELLITE,
    CONF_SPEECH,
    CONF_SPEECH_BACKEND,
    DOMAIN,
)
from ..data import device_entries, device_name
from ..data_sources.calendar import calendar_rows
from ..pipelines import async_get_pipeline, async_get_pipelines, async_update_pipeline

INTEGRATION_PAGE = "/config/integrations/integration/"
ADD_INTEGRATION = "/config/integrations/dashboard"
VOICE_ASSISTANTS = "/config/voice-assistants/assistants"
UPGRADE = "own_speech_openai"  # a marker in the fill plan, not a pipeline field
ADD_DEVICE = "#add-device"  # the panel runs OpenVoiceDisplay's config flow for a satellite

Row = dict[str, Any]
# the language of the panel, for the texts the integration translates
PANEL_LANGUAGE: dict[Any, Any] = {vol.Optional("language"): str}


def _line(text: str, /, **values: Any) -> dict[str, Any]:
    return {"text": f"setup.{text}", "values": values}


def _link(text: str, href: str) -> dict[str, Any]:
    return {"id": "link", "text": f"setup.action.{text}", "href": href}


def _name(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    return state.name if state else entity_id


def _integration_page(hass: HomeAssistant, entity_id: str) -> str:
    entity = er.async_get(hass).async_get(entity_id)
    return INTEGRATION_PAGE + entity.platform if entity else ADD_INTEGRATION


def _agent_choices(hass: HomeAssistant) -> list[dict[str, str]]:
    ids = sorted(set(hass.states.async_entity_ids("conversation")) - {BUILT_IN_AGENT})
    return [{"id": entity_id, "name": _name(hass, entity_id)} for entity_id in ids]


def _agent_row(hass: HomeAssistant) -> Row:
    agent = settings.get(hass, settings.main_options(hass), CONF_MAIN_AGENT)
    row: Row = {"key": "agent", "state": "missing"}
    if agent and hass.states.get(agent):
        name = _name(hass, agent)
        if llm_api_active(hass, agent) is False:
            return {
                **row,
                "lines": [_line("agent.api_missing", name=name)],
                "action": _link("open", _integration_page(hass, agent)),
            }
        return {**row, "state": "done", "lines": [_line("agent.done", name=name)], "action": None}
    choices = _agent_choices(hass)
    if not choices:
        return {
            **row,
            "lines": [_line("agent.none")],
            "action": _link("add_integration", ADD_INTEGRATION),
        }
    gone = _line("agent.gone", name=agent) if agent else _line("agent.unset")
    action = {"id": "choose", "text": "setup.action.choose_agent", "choices": choices}
    return {**row, "lines": [gone], "action": action}


def _preferred_pipeline(hass: HomeAssistant) -> Any:
    """The preferred Assist pipeline, None when Assist is not set up."""
    if "assist_pipeline" not in hass.config.components:
        return None
    return async_get_pipeline(hass)


def _language(hass: HomeAssistant) -> str:
    """The language of the household: OpenVoiceDisplay's setting, else Home Assistant's."""
    return str(settings.get(hass, settings.main_options(hass), CONF_LANGUAGE))


def _supports(hass: HomeAssistant, language: str, languages: Any) -> list[str]:
    return language_util.matches(language, list(languages or []), country=hass.config.country)


def _ranked(hass: HomeAssistant, entity_ids: list[str]) -> list[str]:
    """OpenVoiceDisplay's own engines first, then those of the main agent's integration, then the
    rest."""
    registry = er.async_get(hass)
    agent = settings.get(hass, settings.main_options(hass), CONF_MAIN_AGENT)
    agent_entity = registry.async_get(agent) if agent else None
    wanted = (DOMAIN, agent_entity.platform if agent_entity else None)

    def platform(entity_id: str) -> str | None:
        entity = registry.async_get(entity_id)
        return entity.platform if entity else None

    def rank(entity_id: str) -> tuple[int, str]:
        current = platform(entity_id)
        return (wanted.index(current) if current in wanted else len(wanted), entity_id)

    return sorted(
        (e for e in entity_ids if (state := hass.states.get(e)) and state.state != "unavailable"),
        key=rank,
    )


def _engine(hass: HomeAssistant, kind: str, entity_id: str) -> Any:
    if kind == "stt":
        return stt.async_get_speech_to_text_entity(hass, entity_id)
    return tts.get_engine_instance(hass, entity_id)


def _fill(kind: str, entity_id: str, engine: Any, language: str) -> dict[str, Any]:
    """The pipeline fields of one engine used in `language` (a TTS engine with the first voice
    of that language)."""
    plan: dict[str, Any] = {f"{kind}_engine": entity_id, f"{kind}_language": language}
    if kind == "tts":
        voices = engine.async_get_supported_voices(language) if engine else None
        plan["tts_voice"] = voices[0].voice_id if voices else None
    return plan


def _speech_part(
    hass: HomeAssistant, kind: str, pipeline: Any, language: str
) -> tuple[dict[str, str], dict[str, Any]]:
    """One speech part against the household language: (problem {key, values} or {}, the fields
    that fix it). A set engine is kept while it supports the language (only its language is
    corrected); one that does not, or none, is replaced by the best engine that does."""
    entity_id = getattr(pipeline, f"{kind}_engine")
    stored = getattr(pipeline, f"{kind}_language")
    problem: dict[str, Any] = {"key": f"{kind}_missing", "values": {"language": language}}
    if entity_id:
        engine = _engine(hass, kind, entity_id)
        # an engine that cannot be asked (not loaded) is taken to support the language
        languages = _supports(hass, language, engine.supported_languages) if engine else [language]
        if languages:
            if _supports(hass, language, [stored or ""]):
                return {}, {}
            problem = {
                "key": f"{kind}_language",
                "values": {"set_language": stored, "language": language},
            }
            return problem, _fill(kind, entity_id, engine, languages[0])
        problem = {"key": f"{kind}_unsupported", "values": {"language": language}}
    found = []
    for candidate in _ranked(hass, hass.states.async_entity_ids(kind)):
        engine = _engine(hass, kind, candidate)
        if engine and (languages := _supports(hass, language, engine.supported_languages)):
            found.append((candidate, engine, languages[0]))
    if kind == "tts":  # an engine with a voice in the language first (the order is kept otherwise)
        found.sort(key=lambda f: not f[1].async_get_supported_voices(f[2]))
    return (problem, _fill(kind, *found[0])) if found else (problem, {})


def _speech_state(hass: HomeAssistant, pipeline: Any) -> tuple[list[dict[str, Any]], dict]:
    """What is wrong with the speech of the preferred pipeline for the household language, and
    the changes the recommended fill makes."""
    language = _language(hass)
    problems: list[dict[str, Any]] = []
    plan: dict[str, Any] = {}
    # the language of the agent too: a German house must not talk to its agent in English
    try:
        known = conversation.async_get_conversation_languages(hass, pipeline.conversation_engine)
    except ValueError:  # the pipeline's agent is gone
        known = set()
    agent_languages = _supports(hass, language, known)
    wrong = {
        "language": not _supports(hass, language, [pipeline.language]),
        "conversation_language": bool(agent_languages)
        and not _supports(hass, language, [pipeline.conversation_language]),
    }
    if any(wrong.values()):
        shown = pipeline.language if wrong["language"] else pipeline.conversation_language
        problems.append(
            {
                "key": "pipeline_language",
                "values": {"set_language": shown, "language": language},
            }
        )
        if wrong["language"]:
            plan["language"] = language
        if wrong["conversation_language"]:
            plan["conversation_language"] = agent_languages[0]
    for kind in ("stt", "tts"):
        problem, fields = _speech_part(hass, kind, pipeline, language)
        if problem:
            problems.append(problem)
        plan |= fields
    if _can_upgrade(hass, pipeline):
        problems.append({"key": "stt_upgrade", "values": {}, "soft": True})
        plan[UPGRADE] = True
    return problems, plan


def _own_stt(hass: HomeAssistant, suffix: str = "speech") -> str | None:
    """OpenVoiceDisplay's own speech entity (it exists while the speech module runs): `speech`, or
    `speech_long` for long commands."""
    entry = settings.main_entry(hass)
    if entry is None:
        return None
    return er.async_get(hass).async_get_entity_id("stt", DOMAIN, f"{entry.entry_id}_{suffix}")


def _can_upgrade(hass: HomeAssistant, pipeline: Any) -> bool:
    """OpenVoiceDisplay's speech with a cloud backend is possible (the OpenAI integration is there)
    and is
    not what the pipeline recognises with yet."""
    entry = settings.main_entry(hass)
    if entry is None or not hass.config_entries.async_loaded_entries("openai_conversation"):
        return False
    done = (
        settings.get(hass, entry.options, CONF_SPEECH)
        and settings.get(hass, entry.options, CONF_SPEECH_BACKEND) == BACKEND_OPENAI
        and pipeline.stt_engine in {_own_stt(hass), _own_stt(hass, "speech_long")} - {None}
    )
    return not done


async def _apply_speech(hass: HomeAssistant, pipeline: Any, plan: dict[str, Any]) -> None:
    """The fill: OpenVoiceDisplay's speech with OpenAI first if that is part of it (the entry
    reloads to
    create its entity), then the pipeline."""
    if plan.pop(UPGRADE, False):
        entry = settings.main_entry(hass)
        assert entry is not None
        options = {**entry.options, CONF_SPEECH: True, CONF_SPEECH_BACKEND: BACKEND_OPENAI}
        hass.config_entries.async_update_entry(entry, options=settings.strip(hass, options))
        await hass.config_entries.async_reload(entry.entry_id)
        if own := _own_stt(hass):
            plan |= {"stt_engine": own, "stt_language": _language(hass)}
    if plan:
        await async_update_pipeline(hass, pipeline, **plan)


def _speech_row(hass: HomeAssistant) -> Row:
    row: Row = {"key": "speech", "state": "missing"}
    pipeline = _preferred_pipeline(hass)
    problems, plan = _speech_state(hass, pipeline) if pipeline is not None else ([], {})
    used = (
        {
            "stt": _name(hass, pipeline.stt_engine) if pipeline.stt_engine else "-",
            "tts": _name(hass, pipeline.tts_engine) if pipeline.tts_engine else "-",
        }
        if pipeline is not None
        else None
    )
    if used and not problems:
        return {**row, "state": "done", "lines": [_line("speech.done", **used)], "action": None}
    lines = (
        [_line("speech.in_use", **used)]
        if used and (pipeline.stt_engine or pipeline.tts_engine)
        else []
    )
    lines += [_line(f"speech.{p['key']}", **p["values"]) for p in problems]
    if all(p.get("soft") for p in problems) and used:
        row["state"] = "optional"  # it works; there is a better way
    elif not plan:
        lines.append(_line("speech.no_engine", language=_language(hass)))
        return {**row, "lines": lines, "action": _link("open", VOICE_ASSISTANTS)}
    return {
        **row,
        "lines": lines,
        "action": {"id": "recommended", "text": "setup.action.recommended"},
    }


def _voice_pipelines(hass: HomeAssistant) -> list[Any]:
    """The pipelines the OpenVoiceDisplay devices answer with (their pipeline select; "preferred"
    or no
    select: the preferred one); the preferred one while there is no device."""
    pipeline = _preferred_pipeline(hass)
    if pipeline is None:
        return []
    by_name = {p.name: p for p in async_get_pipelines(hass)}
    registry = er.async_get(hass)
    used: dict[str, Any] = {}
    for entry in device_entries(hass):
        for entity in er.async_entries_for_device(registry, entry.unique_id or ""):
            if entity.domain == "select" and entity.translation_key == "pipeline":
                state = hass.states.get(entity.entity_id)
                chosen = by_name.get(state.state) if state else None
                used[(chosen or pipeline).id] = chosen or pipeline
    return list(used.values()) or [pipeline]


def _voice_agent_row(hass: HomeAssistant) -> Row | None:
    """Whether the devices' voice is answered by the AI chosen here (None: no AI, no Assist)."""
    agent = settings.get(hass, settings.main_options(hass), CONF_MAIN_AGENT)
    pipelines = _voice_pipelines(hass)
    if not agent or not hass.states.get(agent) or not pipelines:
        return None
    other = [p for p in pipelines if p.conversation_engine != agent]
    name = _name(hass, agent)
    row: Row = {"key": "voice_agent", "state": "done"}
    if not other:
        return {**row, "lines": [_line("voice_agent.done", name=name)], "action": None}
    current = ", ".join(sorted({_name(hass, p.conversation_engine) for p in other}))
    return {
        **row,
        "state": "missing",
        "lines": [_line("voice_agent.other", name=name, current=current)],
        "action": {
            "id": "voice_agent",
            "text": "setup.action.voice_agent",
            "values": {"name": name},
        },
    }


def _device_label(hass: HomeAssistant, entry: ConfigEntry) -> str:
    device = dr.async_get(hass).async_get(entry.unique_id or "")
    area = ar.async_get(hass).async_get_area(device.area_id) if device and device.area_id else None
    name = device_name(hass, entry)
    return f"{name} · {area.name}" if area else name


def _devices_row(hass: HomeAssistant) -> Row:
    lines = []
    for entry in device_entries(hass):
        state = hass.states.get(entry.data[CONF_SATELLITE])
        up = state is not None and state.state != "unavailable"
        lines.append(
            _line("devices.ready" if up else "devices.offline", name=_device_label(hass, entry))
        )
    found = [
        flow["context"]["title_placeholders"]["name"]
        for flow in hass.config_entries.flow.async_progress_by_handler(
            DOMAIN, match_context={"source": SOURCE_INTEGRATION_DISCOVERY}
        )
        if flow["context"].get("title_placeholders", {}).get("name")
        and not hass.config_entries.async_entry_for_domain_unique_id(
            DOMAIN, flow["context"].get("unique_id") or ""
        )
    ]
    lines += [_line("devices.discovered", name=name) for name in found]
    if not lines:
        lines = [_line("devices.none")]
    action = _link("add", ADD_DEVICE) if found or not device_entries(hass) else None
    return {
        "key": "devices",
        "state": "done" if device_entries(hass) else "missing",
        "lines": lines,
        "action": action,
    }


def _settings_link(hass: HomeAssistant, *path: str) -> str:
    """The panel's address of a settings page of the assistant entry."""
    entry = settings.main_entry(hass)
    return (
        "#" + "/".join(quote(part, safe="") for part in ("settings", entry.entry_id, *path))
        if entry
        else "#settings"
    )


def _extras_row(hass: HomeAssistant) -> Row:
    options = settings.main_options(hass)
    weather = settings.get(hass, options, "weather_entity")
    calendars = len(calendar_rows(options)) or len(hass.states.async_entity_ids("calendar"))
    parts = [
        _line("extras.weather", weather=_name(hass, weather)) if weather else None,
        _line("extras.calendars", calendars=calendars) if calendars else None,
    ]
    lines = [line for line in parts if line] or [_line("extras.none")]
    choices = [
        {
            "id": step,
            "text": f"setup.extras.{step}_page",
            "href": _settings_link(hass, "modules", step),
        }
        for step in ("weather", "calendars")
    ]
    return {
        "key": "extras",
        "state": "done" if weather or calendars else "optional",
        "lines": lines,
        "action": {"id": "choose", "text": "setup.action.change", "choices": choices},
    }


def _feature_titles(hass: HomeAssistant, texts: dict[str, str]) -> dict[str, str]:
    """The title of each module with a switch, from the integration's translations."""
    return {
        module.name: texts.get(f"component.{DOMAIN}.options.step.{section.step}.title")
        or module.name.replace("_", " ").capitalize()
        for module, section in option_sections(hass)
        if module.option and section.step
    }


def _features_row(hass: HomeAssistant, texts: dict[str, str]) -> Row:
    entry = settings.main_entry(hass)
    titles = _feature_titles(hass, texts)
    active = {
        m.name
        for m, _ in option_sections(hass)
        if m.option and entry and is_enabled(hass, entry, m)
    }
    on = [t for name, t in titles.items() if name in active]
    off = [t for name, t in titles.items() if name not in active]
    lines = [_line("features.on", names=", ".join(on)) if on else _line("features.none_on")]
    if off:
        lines.append(_line("features.off", names=", ".join(off)))
    return {
        "key": "features",
        "state": "done" if on else "optional",
        "lines": lines,
        "action": _link("features", _settings_link(hass, "modules")),
    }


def _needs_row(hass: HomeAssistant, texts: dict[str, str]) -> Row | None:
    """Switched-on features that lack something, each with the setting that fixes it."""
    entry = settings.main_entry(hass)
    if entry is None:
        return None
    titles = _feature_titles(hass, texts)

    def error(hint: str) -> str:
        return texts.get(f"component.{DOMAIN}.options.error.{hint}", hint)

    found: list[tuple[str, dict[str, Any] | None, str]] = []  # (part, own line | None, link)
    for part, _ in lacking_ai_tasks(hass, entry.options):
        found.append((part, None, _settings_link(hass, "assistant")))
    for module, section in option_sections(hass):
        if section.needs and module.option and is_enabled(hass, entry, module):
            form = SectionForm(hass, entry)
            if need := section.needs(form, {**entry.options, module.option: True}):
                link = _settings_link(hass, need.step) if need.step else ADD_INTEGRATION
                found.append((module.name, {"hint": error(need.hint)}, link))
    if not found:
        return None
    chips = texts.get(f"component.{DOMAIN}.options.step.general.data.chip_titles", "")
    name = lambda part: titles.get(part) or chips or part  # noqa: E731
    lines = [
        _line("needs.line", feature=name(part), text=own["hint"])
        if own
        else _line("needs.ai_task", feature=name(part))
        for part, own, _ in found
    ]
    links = [{"id": part, "name": name(part), "href": link} for part, _, link in found]
    action = (
        _link("fix", links[0]["href"])
        if len(links) == 1
        else {"id": "choose", "text": "setup.action.fix", "choices": links}
    )
    return {"key": "needs", "state": "missing", "lines": lines, "action": action}


async def setup_rows(hass: HomeAssistant, language: str | None = None) -> list[Row]:
    """The rows; the texts that come from the integration's translations (feature titles, hints)
    are in `language` (the panel's), else the household's."""
    texts = await translation.async_get_translations(
        hass, language or _language(hass), "options", [DOMAIN]
    )
    rows = [
        _agent_row(hass),
        _voice_agent_row(hass),
        _speech_row(hass),
        _devices_row(hass),
        _extras_row(hass),
        _features_row(hass, texts),
        _needs_row(hass, texts),
    ]
    return [row for row in rows if row]


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_setup)
    websocket_api.async_register_command(hass, ws_setup_agent)
    websocket_api.async_register_command(hass, ws_setup_speech)
    websocket_api.async_register_command(hass, ws_setup_voice_agent)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/setup", **PANEL_LANGUAGE})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_setup(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    connection.send_result(msg["id"], await setup_rows(hass, msg.get("language")))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/setup/agent",
        vol.Required("entity_id"): str,
        **PANEL_LANGUAGE,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_setup_agent(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set the main agent: a conversation entity that exists, not the built-in one (as in the
    config flow). The voice pipelines are not touched here (see `ws_setup_voice_agent`)."""
    entity_id = msg["entity_id"]
    main = settings.main_entry(hass)
    if main is None:
        connection.send_error(msg["id"], "not_set_up", "The assistant entry is not set up")
        return
    if entity_id == BUILT_IN_AGENT or entity_id not in hass.states.async_entity_ids("conversation"):
        connection.send_error(msg["id"], "invalid_agent", "Not a conversation agent")
        return
    options = settings.strip(hass, {**main.options, CONF_MAIN_AGENT: entity_id})
    hass.config_entries.async_update_entry(main, options=options)
    connection.send_result(msg["id"], await setup_rows(hass, msg.get("language")))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/setup/speech", **PANEL_LANGUAGE})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_setup_speech(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Make the speech of the preferred pipeline fit the household language: fill what is
    missing, correct the languages, replace an engine that does not support it."""
    pipeline = _preferred_pipeline(hass)
    plan = _speech_state(hass, pipeline)[1] if pipeline is not None else {}
    if not plan:
        connection.send_error(msg["id"], "no_engine", "No speech engine available")
        return
    await _apply_speech(hass, pipeline, plan)
    connection.send_result(msg["id"], await setup_rows(hass, msg.get("language")))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/setup/voice_agent", **PANEL_LANGUAGE}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_setup_voice_agent(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Let the pipelines of the OpenVoiceDisplay devices (else the preferred one) answer with the
    main
    agent, through Home Assistant's pipeline update."""
    agent = settings.get(hass, settings.main_options(hass), CONF_MAIN_AGENT)
    if not agent or not hass.states.get(agent):
        connection.send_error(msg["id"], "no_agent", "No AI chosen")
        return
    for pipeline in _voice_pipelines(hass):
        if pipeline.conversation_engine != agent:
            await async_update_pipeline(hass, pipeline, conversation_engine=agent)
    connection.send_result(msg["id"], await setup_rows(hass, msg.get("language")))
