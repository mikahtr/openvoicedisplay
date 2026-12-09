"""The extension interface: every listed name exists, nothing is added or dropped by accident."""

from custom_components.openvoicedisplay import api

EXPECTED = {
    "ASSISTANT_ID", "CALENDAR_PORT", "CALENDAR_SOURCE", "CONF_CALENDAR", "CONF_PROMPTS",
    "CONF_RAIN_THRESHOLD", "CONF_USER_NAME", "DEFAULT_RAIN_THRESHOLD", "DOMAIN", "EVENING_PLAN",
    "EVENING_ROLLOVER_HOURS", "EVENT_CALENDAR_CHANGED", "EVENT_USAGE", "MAIN_DEVICE",
    "AssistantModule", "BuiltinTool", "CalendarAction", "CalendarError", "CalendarEvent",
    "EveningPlan", "EventFields", "LockedStore", "ModuleContext", "Need", "OptionSection",
    "SectionForm", "Started", "announce_change", "chosen_task", "clock", "default_calendar_name",
    "entity", "evening_day", "event_usd", "in_config_dir", "json_request", "lang_data", "optional",
    "parse_date", "paused", "prompt", "prompt_language", "read_only_names", "register",
    "register_calendar_action", "register_hint_source", "register_root", "resource_table",
    "setting", "source_names", "text", "tz", "unregister", "user_name", "weekday_short", "WEEKDAYS",
}  # fmt: skip


def test_the_interface_is_exactly_the_listed_names() -> None:
    assert set(api.__all__) == EXPECTED
    for name in api.__all__:
        assert hasattr(api, name), name
