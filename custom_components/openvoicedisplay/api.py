"""What other integrations (extensions) may use from openvoicedisplay; nothing else is stable.

An extension imports only this module. It adds assistant modules (`register`), its own texts and
prompts (`register_root`), a richer calendar source (`CALENDAR_SOURCE`, `CALENDAR_PORT`), calendar
actions of the calendar tool, the evening plan and hint chips on the clock."""

from .ai.json_request import json_request
from .ai.pricing import event_usd
from .ai.provider import chosen_task
from .assistant.modules import (
    AssistantModule,
    BuiltinTool,
    ModuleContext,
    Need,
    OptionSection,
    Started,
    register,
    unregister,
)
from .assistant.option_form import SectionForm
from .assistant.util import in_config_dir, paused
from .const import (
    ASSISTANT_ID,
    CONF_CALENDAR,
    CONF_PROMPTS,
    CONF_RAIN_THRESHOLD,
    CONF_USER_NAME,
    DEFAULT_RAIN_THRESHOLD,
    DOMAIN,
    EVENT_CALENDAR_CHANGED,
    EVENT_USAGE,
)
from .data_sources.calendar import (
    CALENDAR_SOURCE,
    EVENING_PLAN,
    EveningPlan,
    default_calendar_name,
    read_only_names,
    source_names,
)
from .data_sources.calendar_port import (
    CALENDAR_PORT,
    CalendarAction,
    CalendarEvent,
    EventFields,
    announce_change,
    register_calendar_action,
)
from .entity import MAIN_DEVICE
from .flow_helpers import entity, optional
from .hint_sources import register_hint_source
from .prompts import prompt, prompt_language
from .resources import lang_data, register_root
from .resources import table as resource_table
from .settings import get as setting
from .store import LockedStore
from .texts import clock, text, user_name
from .timeutil import (
    EVENING_ROLLOVER_HOURS,
    WEEKDAYS,
    CalendarError,
    evening_day,
    parse_date,
    tz,
    weekday_short,
)

__all__ = [
    "ASSISTANT_ID",
    "CALENDAR_PORT",
    "CALENDAR_SOURCE",
    "CONF_CALENDAR",
    "CONF_PROMPTS",
    "CONF_RAIN_THRESHOLD",
    "CONF_USER_NAME",
    "DEFAULT_RAIN_THRESHOLD",
    "DOMAIN",
    "EVENING_PLAN",
    "EVENING_ROLLOVER_HOURS",
    "EVENT_CALENDAR_CHANGED",
    "EVENT_USAGE",
    "MAIN_DEVICE",
    "WEEKDAYS",
    "AssistantModule",
    "BuiltinTool",
    "CalendarAction",
    "CalendarError",
    "CalendarEvent",
    "EveningPlan",
    "EventFields",
    "LockedStore",
    "ModuleContext",
    "Need",
    "OptionSection",
    "SectionForm",
    "Started",
    "announce_change",
    "chosen_task",
    "clock",
    "default_calendar_name",
    "entity",
    "evening_day",
    "event_usd",
    "in_config_dir",
    "json_request",
    "lang_data",
    "optional",
    "parse_date",
    "paused",
    "prompt",
    "prompt_language",
    "read_only_names",
    "register",
    "register_calendar_action",
    "register_hint_source",
    "register_root",
    "resource_table",
    "setting",
    "source_names",
    "text",
    "tz",
    "unregister",
    "user_name",
    "weekday_short",
]
