"""Option steps of the main entry: the menu by topic, one step per module. Expert-only fields
are in the forms only while the expert mode is on; stored values of hidden fields stay."""

import json
from collections.abc import Iterable, Mapping
from functools import partial
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, section
from homeassistant.exceptions import TemplateError
from homeassistant.helpers import selector
from homeassistant.helpers.service import async_get_all_descriptions
from homeassistant.helpers.template import Template

from .. import resources, settings
from ..ai.provider import entity_model, llm_api_active, task_for
from ..const import (
    CHIP_TITLES_AI,
    CHIP_TITLES_FEWER,
    CONF_ANSWER_VIEW,
    CONF_ASSISTANT_TOOLS,
    CONF_CALENDAR,
    CONF_CALENDAR_DAYS,
    CONF_CALENDAR_LIST,
    CONF_CHIP_TASK,
    CONF_CHIP_TITLES,
    CONF_DAYS,
    CONF_DEBUG,
    CONF_DEFAULT_TASK,
    CONF_DISPLAY_VIEWS,
    CONF_EVENT_AHEAD_MIN,
    CONF_EXPERT,
    CONF_FALLBACK_AGENT,
    CONF_GEOCODER_URL,
    CONF_GEOCODING,
    CONF_HOME_VIEW,
    CONF_HOURS,
    CONF_HOUSEHOLD_WAKE_SOUND,
    CONF_HOUSEHOLD_WAKE_WORD,
    CONF_LANGUAGE,
    CONF_LLM_WARMUP,
    CONF_MAIN_AGENT,
    CONF_MAX_EVENTS,
    CONF_OWN_TIMER_TOOLS,
    CONF_PAUSE_ENTITY,
    CONF_PIPELINE,
    CONF_PROMPT_TAIL,
    CONF_RAIN_AHEAD_H,
    CONF_RAIN_THRESHOLD,
    CONF_REMINDER_AHEAD_H,
    CONF_SEARCH_CITY,
    CONF_TIME_FORMAT,
    CONF_TURN_LOG,
    CONF_USER_NAME,
    CONF_VIEWS,
    CONF_WEATHER,
    DEFAULT_DISPLAY_VIEWS,
    DEFAULT_HOME_VIEW,
)
from ..data_sources.calendar import calendar_rows
from ..display.views import view_overrides, views_from_entry
from ..flow_helpers import (
    clean,
    entity,
    number,
    number_errors,
    optional,
    pipeline_ids,
    url_errors,
    view_select,
)
from ..household_defaults import (
    async_apply_defaults,
    wake_sound_choices,
    wake_word_choices,
)
from ..texts import text as say
from .modules import AssistantModule, Need, OptionSection, option_sections
from .modules import modules as registered_modules
from .option_form import SectionForm, text
from .option_rows import (
    apply_script_selection,
    calendars_selector,
    clean_calendar_rows,
    clean_tool_rows,
    parse_view_rows,
    selected_scripts,
    tools_selector,
    views_selector,
)
from .settings_search import find_hits, search_index
from .tools import tool_rows

# core steps in the modules menu: they belong to no module
CORE_MODULE_STEPS = ("weather", "calendars")
NOTHING = "-"  # shown where a value is missing
KEY_SCRIPTS = "scripts"  # the plain choice of scripts; the rows are the option assistant_tools
CARD_SECTION = "display_card"  # "On the display" section of the calendars step


def modules_menu(modules: Iterable[AssistantModule]) -> list[str]:
    """The steps of the modules menu: modules that stand alone, the core steps, then the modules
    that build on others."""
    own = [m for m in modules if m.options and m.options.step]
    alone = [m.options.step for m in own if m.options and not m.requires]
    built_on = [m.options.step for m in own if m.options and m.requires]
    return [*alone, *CORE_MODULE_STEPS, *built_on]


def main_menu(expert: bool = False) -> list[str]:
    """Topics of the settings, search first; the advanced page is for experts."""
    return [
        "search",
        "general",
        "assistant",
        "voice",
        "devices",
        "modules",
        *(["advanced"] if expert else []),
    ]


def task_owners(hass: HomeAssistant, options: Mapping[str, Any]) -> list[tuple[str, str]]:
    """(part, AI task option) of the parts that are switched on: the chip titles ("chip_titles")
    and the modules (their name)."""
    owners = (
        [("chip_titles", CONF_CHIP_TASK)]
        if settings.get(hass, options, CONF_CHIP_TITLES) == CHIP_TITLES_AI
        else []
    )
    for module, sect in option_sections(hass):
        if module.option and settings.get(hass, options, module.option):
            owners += [(module.name, key) for key in sect.ai_tasks]
    return owners


def lacking_ai_tasks(hass: HomeAssistant, options: Mapping[str, Any]) -> list[tuple[str, str]]:
    """The switched-on parts for which no AI task entity resolves, as `task_owners`."""
    return [
        (part, key)
        for part, key in task_owners(hass, options)
        if task_for(hass, options, key) is None
    ]


class AssistantOptionsFlow(OptionsFlow):
    """Options flow of the main entry: the settings menu."""

    @property
    def _form(self) -> SectionForm:
        return SectionForm(self.hass, self.config_entry)

    def __getattr__(self, name: str) -> Any:
        """`async_step_<step>` of a module's option section."""
        step = name.removeprefix("async_step_")
        if step != name:
            for module, section in option_sections(self.hass):
                if section.step == step:
                    return partial(self._section_step, module, section)
        raise AttributeError(name)

    def _secret_keys(self) -> set[str]:
        return {key for _, section in option_sections(self.hass) for key in section.secret_keys}

    def _again(
        self,
        step_id: str,
        schema: vol.Schema,
        user_input: dict[str, Any],
        errors: dict[str, str],
        placeholders: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """The same step again with what was typed (secrets are never echoed); fields of a
        section go back into it."""
        shown = {k: v for k, v in user_input.items() if k not in self._secret_keys()}
        for key, value in schema.schema.items():
            if isinstance(value, section):
                inner = {str(k) for k in value.schema.schema}
                moved = {k: shown.pop(k) for k in list(shown) if k in inner}
                if moved:
                    shown[str(key)] = {**(shown.get(str(key)) or {}), **moved}
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, shown),
            errors=errors,
            description_placeholders=placeholders,
        )

    def _need(
        self, module: AssistantModule, section: OptionSection, user_input: dict[str, Any]
    ) -> Need | None:
        """What a module that is switched on in `user_input` lacks."""
        if section.needs and module.option and user_input.get(module.option):
            return section.needs(self._form, user_input)
        return None

    async def _section_step(
        self,
        module: AssistantModule,
        section: OptionSection,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """The step of a module: its fields, then the expert prompt fields; what is typed is
        checked by the section before it is stored. A section can lead on to another page."""
        form = self._form
        schema = vol.Schema(
            {**section.fields(form), **form.prompt_fields(section.editable_prompts)}
        )
        placeholders = section.placeholders(form) if section.placeholders else None
        if user_input is None:
            return self.async_show_form(
                step_id=section.step, data_schema=schema, description_placeholders=placeholders
            )
        errors = await section.validate(form, user_input) if section.validate else {}
        need = self._need(module, section, user_input)
        if need and not need.step and module.option:
            errors[module.option] = need.hint
        form.store_prompts(user_input, section.editable_prompts, errors)
        if errors:
            return self._again(section.step, schema, user_input, errors, placeholders)
        saved = self._save_step(section.step, schema, user_input, section.url_keys, placeholders)
        if saved["type"] is not FlowResultType.MENU:
            return saved
        if need and need.step:
            return await self._goto(need.step, need.hint)
        if section.ai_tasks:
            return await self._ai_guided(saved)
        return saved

    async def _goto(self, step: str, error: str) -> ConfigFlowResult:
        """The form of another page with a hint (its text says what to do here)."""
        result = await getattr(self, f"async_step_{step}")()
        result["errors"] = {"base": error}
        return result

    def _task_keys(self, options: Mapping[str, Any]) -> list[str]:
        """The AI task options of the parts that are switched on: chip titles and the modules."""
        return [key for _, key in task_owners(self.hass, options)]

    def _lacking(self, options: Mapping[str, Any]) -> list[str]:
        """Switched-on parts for which no AI task entity resolves."""
        return [key for _, key in lacking_ai_tasks(self.hass, options)]

    async def _ai_guided(self, result: ConfigFlowResult) -> ConfigFlowResult:
        """A saved page that switched on something without an AI task entity leads on to the page
        where the AI choices are made."""
        if result["type"] is FlowResultType.MENU and self._lacking(self.config_entry.options):
            return await self._goto("assistant", "no_ai_task")
        return result

    def _assistant_info(self, options: Mapping[str, Any]) -> dict[str, str]:
        """Placeholders of the assistant page, values only (the translation has the words): under
        each AI field `<option>_info` names the AI that is really used, `api` tells with a mark
        whether OpenVoiceDisplay's tools are switched on at the main agent."""
        info: dict[str, str] = {"api": NOTHING}
        sections = [s for _, s in option_sections(self.hass)]
        for s in sections:  # fields of a module on this page may use its placeholders (links)
            if s.assistant_fields and s.placeholders:
                info.update(s.placeholders(self._form))
        for key in (
            CONF_MAIN_AGENT,
            CONF_CHIP_TASK,
            *(k for s in sections for k in s.agents + s.ai_tasks),
        ):
            info[f"{key}_info"] = NOTHING

        def add(key: str, entity_id: str | None) -> None:
            if entity_id:
                state = self.hass.states.get(entity_id)
                model = entity_model(self.hass, entity_id)
                name = state.name if state else entity_id
                info[f"{key}_info"] = f"{name} · {model}" if model else name

        add(CONF_MAIN_AGENT, options.get(CONF_MAIN_AGENT))
        for module, sect in option_sections(self.hass):
            if module.option and settings.get(self.hass, options, module.option):
                for key in sect.agents:
                    add(key, options.get(key))
        for key in self._task_keys(options):
            add(key, task_for(self.hass, options, key))
        if agent := options.get(CONF_MAIN_AGENT):
            active = llm_api_active(self.hass, agent)
            if active is not None:
                info["api"] = "✓" if active else "✗"
        return info

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await resources.async_ensure_loaded(self.hass)
        return self._show_menu("init")

    async def async_step_general(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        o = self.config_entry.options
        form = self._form
        schema = vol.Schema(
            {
                optional(CONF_USER_NAME, o.get(CONF_USER_NAME)): selector.TextSelector(),
                optional(CONF_SEARCH_CITY, o.get(CONF_SEARCH_CITY)): selector.TextSelector(),
                **form.field(
                    CONF_CHIP_TITLES,
                    selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[CHIP_TITLES_FEWER, CHIP_TITLES_AI],
                            translation_key="chip_titles",
                        )
                    ),
                ),
                **form.field(CONF_RAIN_THRESHOLD, number(0, 100, unit="%")),
                **form.field(
                    CONF_TIME_FORMAT,
                    selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=["auto", "12", "24"], translation_key="time_format"
                        )
                    ),
                ),
                **form.switch(CONF_EXPERT),
                **form.only_expert(
                    {
                        **form.field(CONF_EVENT_AHEAD_MIN, number(0, 1440, unit="min")),
                        **form.field(CONF_RAIN_AHEAD_H, number(1, 48, unit="h")),
                        **form.field(CONF_REMINDER_AHEAD_H, number(1, 48, unit="h")),
                        optional(CONF_LANGUAGE, o.get(CONF_LANGUAGE)): selector.LanguageSelector(
                            selector.LanguageSelectorConfig(languages=["de", "en"])
                        ),
                        **form.field(CONF_DEBUG, selector.BooleanSelector()),
                    }
                ),
            }
        )
        keys = (CONF_LANGUAGE, CONF_USER_NAME)
        # what Home Assistant gives: the text says "without an entry", a stored value is not shown
        derived = {k: settings.get(self.hass, {}, k) or "-" for k in keys}
        placeholders = {
            "language": derived[CONF_LANGUAGE],
            "time_format": form.get(CONF_TIME_FORMAT),
            "user_name": derived[CONF_USER_NAME],
        }
        if user_input is not None:
            return await self._ai_guided(
                self._save_step("general", schema, user_input, placeholders=placeholders)
            )
        return self.async_show_form(
            step_id="general", data_schema=schema, description_placeholders=placeholders
        )

    async def async_step_assistant(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        o = self.config_entry.options
        form = self._form
        if form.expert:  # the rows themselves; the plain choice is a view on them
            view_names = [v.name for v in views_from_entry(self.config_entry)]
            scripts: dict[vol.Optional, Any] = {
                vol.Optional(CONF_ASSISTANT_TOOLS, default=list(tool_rows(self.config_entry))): (
                    tools_selector(self.hass, view_names)
                )
            }
        else:
            scripts = {
                vol.Optional(KEY_SCRIPTS, default=selected_scripts(self.config_entry)): (
                    selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="script", multiple=True)
                    )
                )
            }
        # the AI choices of the parts that are on, each declared by its module
        ai: dict[vol.Optional, Any] = {}
        for key in (CONF_DEFAULT_TASK, *self._task_keys(o)):
            ai.update(form.task(key))
        extra: dict[vol.Optional, Any] = {}
        for module, sect in option_sections(self.hass):
            if sect.assistant_fields:
                extra.update(sect.assistant_fields(form))
            if module.option and form.get(module.option):
                for key in sect.agents:
                    extra[optional(key, o.get(key))] = entity("conversation")
        schema = vol.Schema(
            {
                optional(CONF_MAIN_AGENT, o.get(CONF_MAIN_AGENT)): entity("conversation"),
                **scripts,
                **ai,
                **extra,
                **form.switch(CONF_TURN_LOG),
                **form.only_expert(
                    {
                        optional(CONF_PROMPT_TAIL, o.get(CONF_PROMPT_TAIL)): text(multiline=True),
                        **form.switch(CONF_LLM_WARMUP),
                        **form.switch(CONF_OWN_TIMER_TOOLS),
                    }
                ),
            }
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            if tail := user_input.get(CONF_PROMPT_TAIL):
                try:
                    Template(tail, self.hass).ensure_valid()
                except TemplateError:
                    errors[CONF_PROMPT_TAIL] = "invalid_template"
            own = {str(k) for k in schema.schema}
            merged = {**{k: v for k, v in o.items() if k not in own}, **user_input}
            if self._lacking(merged):
                errors[CONF_DEFAULT_TASK] = "no_ai_task"
            chosen = user_input.pop(KEY_SCRIPTS, None)
            if form.expert:
                rows, error = clean_tool_rows(self.hass, user_input.get(CONF_ASSISTANT_TOOLS) or [])
                if error:
                    errors[CONF_ASSISTANT_TOOLS] = error
                user_input[CONF_ASSISTANT_TOOLS] = rows
            else:
                descriptions = (await async_get_all_descriptions(self.hass)).get("script", {})
                user_input[CONF_ASSISTANT_TOOLS] = apply_script_selection(
                    self.hass, tool_rows(self.config_entry), chosen or [], descriptions
                )
            if not errors:
                return self._save_step(
                    "assistant", schema, user_input, placeholders=self._assistant_info(merged)
                )
            if chosen is not None:
                user_input[KEY_SCRIPTS] = chosen
        return self.async_show_form(
            step_id="assistant",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
            description_placeholders=self._assistant_info(o),
        )

    async def async_step_voice(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Speech and smart turn: the fields the modules add to this page."""
        form = self._form
        sections = [(m, s) for m, s in option_sections(self.hass) if "voice" in s.page_fields]
        fields: dict[vol.Optional, Any] = {}
        for _, sect in sections:
            fields.update(sect.page_fields["voice"](form))
        schema = vol.Schema(fields)
        errors: dict[str, str] = {}
        if user_input is not None:
            for module, sect in sections:
                if sect.validate:
                    errors.update(await sect.validate(form, user_input))
                need = self._need(module, sect, user_input)
                if need and not need.step and module.option:
                    errors[module.option] = need.hint
            if not errors:
                return self._save_step("voice", schema, user_input)
        return self.async_show_form(step_id="voice", data_schema=schema, errors=errors)

    async def async_step_devices(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Wake word and wake sound for all devices; empty leaves the devices alone."""
        o = self.config_entry.options
        words = wake_word_choices(self.hass)
        word = o.get(CONF_HOUSEHOLD_WAKE_WORD)
        if word:
            words.setdefault(word, True)  # a saved word stays selectable while its devices are off
        sounds = wake_sound_choices(self.hass)
        if (sound := o.get(CONF_HOUSEHOLD_WAKE_SOUND)) and sound not in sounds:
            sounds.append(sound)

        some = [w for w, everywhere in words.items() if not everywhere]  # not on every device
        placeholders = {"partial": ", ".join(some) or NOTHING}
        schema = vol.Schema(
            {
                optional(CONF_HOUSEHOLD_WAKE_WORD, word): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=list(words))
                ),
                optional(CONF_HOUSEHOLD_WAKE_SOUND, sound): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=sounds, translation_key="wake_sound")
                ),
            }
        )
        if user_input is None:
            return self.async_show_form(
                step_id="devices", data_schema=schema, description_placeholders=placeholders
            )
        saved = self._save_step("devices", schema, user_input)
        if saved["type"] is FlowResultType.MENU:
            await async_apply_defaults(self.hass)
        return saved

    def _show_menu(self, menu: str) -> ConfigFlowResult:
        """The main menu or the modules menu."""
        if menu == "init":
            return self.async_show_menu(step_id=menu, menu_options=main_menu(self._form.expert))
        modules = registered_modules(self.hass)
        form = self._form
        # the panel shows each switchable feature's state in its row
        states = {
            m.options.step: bool(form.get(m.option))
            for m in modules
            if m.option and m.options and m.options.step
        }
        return self.async_show_menu(
            step_id=menu,
            menu_options=modules_menu(modules),
            description_placeholders={"states": json.dumps(states)},
        )

    def _menu_of(self, step: str) -> str:
        """The menu a page belongs to (a saved page leads back to it)."""
        return "modules" if step in modules_menu(registered_modules(self.hass)) else "init"

    async def async_step_modules(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self._show_menu("modules")

    async def async_step_search(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Find a setting by words of its label or help text; the hits are pages to open."""
        schema = vol.Schema({vol.Required("query"): selector.TextSelector()})
        if user_input is None:
            return self.async_show_form(step_id="search", data_schema=schema)
        query = str(user_input.get("query") or "")
        hits = find_hits(await self._search_index(), query)
        if not hits:
            return self._again("search", schema, user_input, {"query": "no_match"})
        language = self._form.get(CONF_LANGUAGE) or self.hass.config.language
        options = {hit["page"]: hit["label"] for hit in hits}
        options["search"] = say(language, "settings.search_again")
        # the labels above are in the settings language; `hits` lets the panel label them itself
        found = {h["page"]: {"menu": h["menu"], "fields": h["fields"]} for h in hits}
        return self.async_show_menu(
            step_id="search_results",
            menu_options=options,
            description_placeholders={"query": query.strip(), "hits": json.dumps(found)},
        )

    async def async_step_search_results(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The menu of search hits (shown by async_step_search); a pick opens its page."""
        return await self.async_step_search()

    async def _search_index(self) -> list[dict[str, str]]:
        """The settings pages as they are now, for the search."""
        menus = {
            "init": main_menu(self._form.expert),
            "modules": modules_menu(registered_modules(self.hass)),
        }
        language = self._form.get(CONF_LANGUAGE) or self.hass.config.language

        async def form_of(page: str) -> ConfigFlowResult:
            return await getattr(self, f"async_step_{page}")(None)

        return await search_index(self.hass, language, menus, form_of)

    async def async_step_weather(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        count = number(1, 200)
        schema = vol.Schema(
            {
                optional(CONF_WEATHER, self.config_entry.options.get(CONF_WEATHER)): (
                    entity("weather")
                ),
                **self._form.field(CONF_HOURS, count),
                **self._form.field(CONF_DAYS, count),
            }
        )
        placeholders = {"weather_entity": self._form.get(CONF_WEATHER) or "-"}
        if user_input is not None:
            return self._save_step("weather", schema, user_input, placeholders=placeholders)
        return self.async_show_form(
            step_id="weather", data_schema=schema, description_placeholders=placeholders
        )

    async def async_step_advanced(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Expert page: views of the displays, the fields modules add (cost levels and prices),
        pipeline, fallback agent, pause entity."""
        form = self._form
        o = self.config_entry.options
        views = views_from_entry(self.config_entry)
        names = [v.name for v in views]
        shown = form.get(CONF_DISPLAY_VIEWS)
        pipelines = pipeline_ids(self.hass)
        # the display agent's section; it stays in the core only for its place before the views
        picks = {  # one per view the display agent can name
            vol.Optional(name, default=shown.get(name, default)): view_select(names, new=True)
            for name, default in DEFAULT_DISPLAY_VIEWS.items()
        }
        rows = [
            {"name": v.name, "card": v.card, **({"module": v.module} if v.module else {})}
            for v in views
        ]
        sections = [s for _, s in option_sections(self.hass) if s.advanced_fields]
        module_fields: dict[vol.Optional, Any] = {}
        for sect in sections:
            if sect.advanced_fields:
                module_fields.update(sect.advanced_fields(form))
        schema = vol.Schema(
            {
                **form.field(
                    CONF_HOME_VIEW,
                    view_select(names, new=True),
                ),
                **form.field(
                    CONF_ANSWER_VIEW,
                    view_select(names, new=True),
                ),
                vol.Optional(CONF_DISPLAY_VIEWS): section(vol.Schema(picks), {"collapsed": False}),
                vol.Optional(CONF_VIEWS, default=rows): views_selector(),
                **module_fields,
                **form.field(
                    CONF_PIPELINE,
                    selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                selector.SelectOptionDict(value=k, label=v)
                                for k, v in pipelines.items()
                            ],
                            custom_value=True,
                        )
                    ),
                ),
                **form.field(CONF_FALLBACK_AGENT, entity("conversation")),
                optional(CONF_PAUSE_ENTITY, o.get(CONF_PAUSE_ENTITY)): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["binary_sensor", "input_boolean"])
                ),
            }
        )
        if user_input is None:
            return self.async_show_form(step_id="advanced", data_schema=schema)
        errors: dict[str, str] = {}
        edited, error = parse_view_rows(user_input.get(CONF_VIEWS, rows))
        if error:
            errors[CONF_VIEWS] = error
        else:
            names = [v.name for v in edited]
            user_input[CONF_VIEWS] = view_overrides(edited)
        home = user_input.get(CONF_HOME_VIEW) or DEFAULT_HOME_VIEW
        if not error and home not in names:
            errors[CONF_HOME_VIEW] = "home_not_in_views"
        # fields of the agent views; views of a custom catalog that are stored stay as they are
        chosen = {k: v for k, v in (user_input.get(CONF_DISPLAY_VIEWS) or {}).items() if v}
        user_input[CONF_DISPLAY_VIEWS] = vol.Schema({str: str})(
            {**DEFAULT_DISPLAY_VIEWS, **shown, **chosen}
        )
        for sect in sections:
            if sect.validate:
                errors.update(await sect.validate(form, user_input))
        pipeline = user_input.get(CONF_PIPELINE)
        if pipeline and pipeline not in pipelines:
            errors[CONF_PIPELINE] = "unknown_pipeline"
        if errors:
            return self._again("advanced", schema, user_input, errors)
        return self._save_step("advanced", schema, user_input)

    def _save_step(
        self,
        step_id: str,
        schema: vol.Schema,
        user_input: dict[str, Any],
        url_keys: tuple[str, ...] = (),
        placeholders: dict[str, str] | None = None,
        flat: tuple[str, ...] = (),
    ) -> ConfigFlowResult:
        """A step replaces only its own fields (a cleared field disappears), the rest stays.
        Only overrides are stored: values equal to the default are dropped. Invalid numbers and
        URLs (the step names its URL fields) show the same step again with the input kept;
        secrets are never echoed. Sections named in `flat` hold plain options of their own."""
        own: set[str] = set()
        for key, value in schema.schema.items():
            if str(key) in flat and isinstance(value, section):
                own |= {str(k) for k in value.schema.schema}
            else:
                own.add(str(key))
        values = clean(user_input)
        for name in flat:
            values.update(values.pop(name, None) or {})
        errors = {**number_errors(values), **url_errors(values, url_keys)}
        if errors:
            return self._again(step_id, schema, user_input, errors, placeholders)
        kept = {k: v for k, v in self.config_entry.options.items() if k not in own}
        # saved right away (the entry reloads), then back to the menu of the page (the dialog closes
        # with its X)
        self.hass.config_entries.async_update_entry(
            self.config_entry, options=settings.strip(self.hass, {**kept, **values})
        )
        return self._show_menu(self._menu_of(step_id))

    async def async_step_calendars(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        o = self.config_entry.options
        rows = calendar_rows(o)
        with_name = self._form.expert or any("name" in r for r in rows)
        count = number(1, 200)
        card = {
            **self._form.field(CONF_CALENDAR_DAYS, count),
            **self._form.field(CONF_MAX_EVENTS, count),
            **self._form.switch(CONF_GEOCODING),
            **self._form.only_expert(
                {
                    optional(CONF_GEOCODER_URL, o.get(CONF_GEOCODER_URL)): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.URL)
                    )
                }
            ),
        }
        schema = vol.Schema(
            {
                **self._form.switch(CONF_CALENDAR),
                vol.Optional(CONF_CALENDAR_LIST, default=rows): calendars_selector(with_name),
                vol.Optional(CARD_SECTION, default={}): section(
                    vol.Schema(card), {"collapsed": False}
                ),
            }
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            rows, error = clean_calendar_rows(user_input.get(CONF_CALENDAR_LIST) or [])
            if error:
                errors[CONF_CALENDAR_LIST] = error
            else:
                user_input[CONF_CALENDAR_LIST] = rows
                return self._save_step(
                    "calendars", schema, user_input, (CONF_GEOCODER_URL,), flat=(CARD_SECTION,)
                )
            return self._again("calendars", schema, user_input, errors)
        return self.async_show_form(step_id="calendars", data_schema=schema)
