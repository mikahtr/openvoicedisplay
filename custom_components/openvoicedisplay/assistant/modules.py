"""Registry of the assistant modules: each module declares itself once (the option that switches it
on, how it starts, its built-in tool, its sensors). The registry starts the enabled ones in
registration order and isolates failures (repair issue `module_failed_<name>`, the others go on).
Other integrations add modules with `register`."""

import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Any

import probatio as vol
from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.components.stt import SpeechToTextEntity
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers import llm
from homeassistant.util.hass_dict import HassKey

from .. import settings
from ..const import DOMAIN
from ..services_helpers import not_available

if TYPE_CHECKING:
    from .option_form import SectionForm
    from .tools import ToolConfig

_LOGGER = logging.getLogger(__name__)

ToolFactory = Callable[["ToolConfig"], llm.Tool]


@dataclass(frozen=True)
class BuiltinTool:
    """The built-in function of a module: `key` is its name and the `builtin` of a tool row, the
    description is `prompts/en/tool_<key>.txt`."""

    key: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class Started:
    """What a running module offers the core."""

    instance: Any = None
    tools: Mapping[str, ToolFactory] = field(default_factory=dict)  # builtin key -> tool factory
    sensors: Callable[[], list[SensorEntity]] | None = None
    binary_sensors: Callable[[], list[BinarySensorEntity]] | None = None
    stt_entities: Callable[[], list[SpeechToTextEntity]] | None = None


@dataclass(frozen=True)
class ModuleContext:
    hass: HomeAssistant
    entry: ConfigEntry
    tools: list[ToolConfig]

    def tool_names(self, builtin: str) -> set[str]:
        """Names under which the built-in tool `builtin` is offered."""
        return {t.name for t in self.tools if t.builtin == builtin}

    def running(self, name: str) -> Any:
        """Instance of a module of the same package that started before, else None."""
        return running(self.hass, name)

    def provide(self, key: HassKey[Any], value: Any) -> None:
        """Put `value` into hass.data until the entry unloads."""
        self.hass.data[key] = value

        def forget() -> None:
            self.hass.data.pop(key, None)

        self.entry.async_on_unload(forget)


@dataclass(frozen=True)
class Need:
    """What a module that is switched on lacks (the one mechanism for prerequisites): `hint` is the
    translation key of the message. With a `step`, OpenVoiceDisplay can fix it there: the page is
    saved,
    then the flow goes to that page, whose form shows the hint on top. Without a `step`, only
    something outside OpenVoiceDisplay can fix it: the page is not saved and the hint shows on the
    module's switch."""

    hint: str
    step: str | None = None


@dataclass(frozen=True)
class OptionSection:
    """The options of a module: its step in the options flow of this integration, the defaults of
    its options and what it checks. `step` is the translation key of the step (translations/*.json
    of this integration: Home Assistant translations are static per
    integration, a module of another integration brings its own config entry and options flow
    with its own translations). The host (assistant/options_flow.py) renders the step: `fields`
    (the module's switch first), the expert prompt fields of `editable_prompts` last.

    The AI choices of a module are not on its page but on the assistant page (one place for AI):
    `ai_tasks` (AI task entities) and `agents` (conversation agents) name those options; they
    are shown there while the module is on. `assistant_fields` / `advanced_fields` add fields to
    the assistant page / the expert-only advanced page (an empty `step` means the module has no
    page of its own). `page_fields` adds fields to other pages of the core by their step id
    (now "voice"), in registration order; `validate` also checks what was typed there. `needs`
    says what the module lacks when it is switched on (see `Need`)."""

    step: str
    fields: Callable[[SectionForm], dict[vol.Optional, Any]]
    defaults: Mapping[str, Any] = field(default_factory=dict)  # option key -> value or f(hass)
    # errors by field (or "base") for what was typed; may complete `user_input`
    validate: Callable[[SectionForm, dict[str, Any]], Awaitable[dict[str, str]]] | None = None
    secret_keys: frozenset[str] = frozenset()  # never sent back to the browser
    editable_prompts: Mapping[str, bool] = field(default_factory=dict)  # name -> filled by format
    url_keys: tuple[str, ...] = ()  # fields that must hold a http(s) URL
    # description placeholders of its page, and of the assistant page for `assistant_fields`
    placeholders: Callable[[SectionForm], dict[str, str]] | None = None
    ai_tasks: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()
    assistant_fields: Callable[[SectionForm], dict[vol.Optional, Any]] | None = None
    advanced_fields: Callable[[SectionForm], dict[vol.Optional, Any]] | None = None
    # called when the module's switch is on in the typed input
    needs: Callable[[SectionForm, dict[str, Any]], Need | None] | None = None
    page_fields: Mapping[str, Callable[[SectionForm], dict[vol.Optional, Any]]] = field(
        default_factory=dict
    )


@dataclass(frozen=True)
class AssistantModule:
    name: str
    # the module runs when this option is on (settings default if it has one); None: always while
    # it is registered (a module of another integration that has its own switch)
    option: str | None
    start: Callable[[ModuleContext], Awaitable[Started]]
    tool: BuiltinTool | None = None
    requires: tuple[str, ...] = ()  # modules that must have started before
    on_disabled: Callable[[HomeAssistant], Awaitable[None]] | None = None
    options: OptionSection | None = None
    # registers the module's services once (async_setup of this integration, or `register`);
    # their handlers reach the running module through `running_instance`
    services: Callable[[HomeAssistant], None] | None = None


@dataclass
class _Registry:
    modules: dict[str, AssistantModule]
    started: dict[str, Started] = field(default_factory=dict)
    defaults: dict[str, Any] | None = None  # of the option sections, built when first needed


_REGISTRY: HassKey[_Registry] = HassKey(f"{DOMAIN}_modules")


def _registry(hass: HomeAssistant) -> _Registry:
    if (registry := hass.data.get(_REGISTRY)) is None:
        from .bundled import BUNDLED  # imported here: the modules import this file

        registry = hass.data[_REGISTRY] = _Registry({m.name: m for m in BUNDLED})
    return registry


def register(hass: HomeAssistant, module: AssistantModule, before: str | None = None) -> None:
    """Add (or replace, by name) a module, last or `before` the named one (start order). A loaded
    assistant entry is reloaded to start it."""
    registry = _registry(hass)
    registry.modules.pop(module.name, None)
    items = list(registry.modules.items())
    at = next((i for i, (name, _) in enumerate(items) if name == before), len(items))
    items.insert(at, (module.name, module))
    registry.modules = dict(items)
    if module.services:
        module.services(hass)
    _changed(hass, registry)


def unregister(hass: HomeAssistant, name: str) -> None:
    """Remove a module; a loaded assistant entry is reloaded without it."""
    registry = _registry(hass)
    if registry.modules.pop(name, None) is not None:
        _changed(hass, registry)


def _changed(hass: HomeAssistant, registry: _Registry) -> None:
    registry.defaults = None
    entry = settings.main_entry(hass)
    if entry and entry.state is ConfigEntryState.LOADED:
        hass.config_entries.async_schedule_reload(entry.entry_id)


def modules(hass: HomeAssistant) -> list[AssistantModule]:
    return list(_registry(hass).modules.values())


def option_sections(hass: HomeAssistant) -> list[tuple[AssistantModule, OptionSection]]:
    return [(m, m.options) for m in modules(hass) if m.options]


def option_defaults(hass: HomeAssistant) -> dict[str, Any]:
    """The defaults of all option sections (see settings.defaults)."""
    registry = _registry(hass)
    if registry.defaults is None:
        registry.defaults = {
            key: value
            for _, section in option_sections(hass)
            for key, value in section.defaults.items()
        }
    return registry.defaults


def is_enabled(hass: HomeAssistant, entry: ConfigEntry, module: AssistantModule) -> bool:
    return module.option is None or bool(settings.get(hass, entry.options, module.option))


def running(hass: HomeAssistant, name: str) -> Any:
    started = _registry(hass).started.get(name)
    return started.instance if started else None


def running_instance(hass: HomeAssistant, name: str) -> Any:
    """Instance of a running module for one of its services; a translated error when the
    assistant entry or the module is not running."""
    if (instance := running(hass, name)) is None:
        raise not_available("module_not_running", module=name)
    return instance


def async_register_module_services(hass: HomeAssistant) -> None:
    """The services of the known modules, once in async_setup."""
    for module in modules(hass):
        if module.services:
            module.services(hass)


def started_modules(hass: HomeAssistant) -> list[Started]:
    return list(_registry(hass).started.values())


def builtin_tool_factory(hass: HomeAssistant, key: str) -> ToolFactory | None:
    for started in started_modules(hass):
        if key in started.tools:
            return started.tools[key]
    return None


async def guarded[T](hass: HomeAssistant, name: str, setup: Callable[[], Awaitable[T]]) -> T | None:
    """Run the setup of one module; a failure is logged and raised as a repair issue (None is
    returned), the other modules go on. What it registered before failing is removed with the
    entry."""
    try:
        return await setup()
    except Exception:
        _LOGGER.exception("Assistant module %s failed to set up; continuing without it", name)
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"module_failed_{name}",
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="module_failed",
            translation_placeholders={"module": name},
        )
        return None


async def async_remove_modules(hass: HomeAssistant) -> None:
    """The assistant entry is removed: modules clean up what they left outside the entry."""
    for module in modules(hass):
        if module.on_disabled:
            await module.on_disabled(hass)


async def async_start_modules(
    hass: HomeAssistant, entry: ConfigEntry, tools: list[ToolConfig]
) -> None:
    """Start the enabled modules in registration order; one that needs a module that is off or
    failed is skipped, a disabled one gets its `on_disabled`."""
    registry = _registry(hass)
    for name in registry.modules:  # issues of the last setup (fixed or switched off since)
        ir.async_delete_issue(hass, DOMAIN, f"module_failed_{name}")
    registry.started.clear()
    entry.async_on_unload(registry.started.clear)
    context = ModuleContext(hass, entry, tools)
    for module in registry.modules.values():
        if not is_enabled(hass, entry, module):
            if module.on_disabled:
                await guarded(hass, module.name, partial(module.on_disabled, hass))
        elif all(name in registry.started for name in module.requires):
            started = await guarded(hass, module.name, partial(module.start, context))
            if started is not None:
                registry.started[module.name] = started
