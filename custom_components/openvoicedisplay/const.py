"""Constants. DOMAIN is the only place the integration name is defined."""

from typing import TYPE_CHECKING

from homeassistant.util.hass_dict import HassKey

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

DOMAIN = "openvoicedisplay"
NAME = "OpenVoiceDisplay"  # display name (sidebar, integration list)
VERSION: HassKey[str] = HassKey(f"{DOMAIN}_version")  # manifest version, set at setup
PROJECT_URL = "https://github.com/mikahtr/openvoicedisplay"
DEVICES_URL = f"{PROJECT_URL}/blob/main/docs/devices/android.md"  # how to get a satellite


def source_url(version: str) -> str:
    """The published source of this release (AGPL-3.0 section 13: users of the panel can get it)."""
    return f"{PROJECT_URL}/tree/v{version}"


USER_AGENT = f"{NAME}/{{version}} (+{PROJECT_URL})"  # every outgoing request that identifies itself

CONF_SATELLITE = "satellite"
CONF_ALARM = "alarm_entity"
CONF_MEDIA_PLAYER = "media_player"
CONF_WAKE_THRESHOLD = "wake_threshold_entity"
CONF_ALARM_SOUND = "alarm_sound"

EVENT_TIMER_WARNING = f"{DOMAIN}_timer_warning"
EVENT_TIMER_EXPIRED = f"{DOMAIN}_timer_expired"
EVENT_TIMER_SNOOZED = f"{DOMAIN}_timer_snoozed"
# assistant: answer of the main agent, cost accounting, calendar changed
EVENT_ANSWER = f"{DOMAIN}_answer"
SIGNAL_ANSWER = f"{DOMAIN}_answer_private"  # full turn for internal listeners, never on the bus
EVENT_USAGE = f"{DOMAIN}_usage"
EVENT_CALENDAR_CHANGED = f"{DOMAIN}_calendar_changed"
SERVICE_REFRESH_CALENDAR = "refresh_calendar"  # refreshes the calendar sensor

DEFAULT_SNOOZE_MINUTES = 10
DEFAULT_EXTEND_MINUTES = 5  # "+5 min" on a ringing timer (alarms snooze by the setting)
DEFAULT_WARNING_SECONDS = 10
DEFAULT_RING_TIMEOUT_MINUTES = 10  # 0 = ring until stopped; an existing value is restored
DEFAULT_ALARM_THRESHOLD = 0.0  # 0 = do not change the wake-word threshold while ringing
DEFAULT_ALARM_VOLUME = 0  # percent, 0 = leave the media player volume as it is

EVENT_RINGING_STOPPED = f"{DOMAIN}_ringing_stopped"
ALARM_REPEAT_SECONDS = 15
# one round of the built-in alarm sound (AOSP "Neon", 20.4 s), played in a loop
ALARM_SOUND_SECONDS = 21
ALARM_SOUND_URL = f"/{DOMAIN}_static/sounds/alarm.mp3"

CONF_BRIGHTNESS = "brightness_entity"
CONF_MUTE = "mute_entity"
CONF_MUSIC_PLAYER = "music_player"
CONF_REFRESH = "refresh_entity"
CONF_BROWSER_ID = "browser_id"
CONF_HOME_VIEW = "home_view"
CONF_VIEWS = "views"
DEFAULT_HOME_VIEW = "clock"
DEFAULT_RETURN_SECONDS = 15
DEFAULT_DISPLAY_SIZE = 100  # percent
DEFAULT_RAIN_THRESHOLD = 30  # percent
DEFAULT_EVENT_AHEAD_MIN = 180
DEFAULT_RAIN_AHEAD_H = 6
DEFAULT_REMINDER_AHEAD_H = 12
DEFAULT_NIGHT_BRIGHTNESS = 3

EVENT_DISPLAY_ACTIVITY = f"{DOMAIN}_display_activity"
ACTIVITY_THROTTLE_SECONDS = 4

ASSISTANT_ID = "assistant"
CONF_ASSISTANT_TOOLS = "assistant_tools"  # rows: script or built-in function for the model
CONF_PROMPTS = "prompts"  # name -> text of the built-in prompts that the user replaced
CONF_PROMPT_TAIL = "prompt_tail"
CONF_PIPELINE = "pipeline"
CONF_SMART_TURN = "smart_turn"
CONF_SPEECH = "speech"
CONF_SPEECH_BACKEND = "speech_backend"  # "" automatic, BACKEND_OPENAI or an stt entity id
BACKEND_AUTO = "auto"
BACKEND_OPENAI = "openai_streaming"
CONF_SPEECH_MAX_SECONDS = "speech_max_seconds"  # long commands entity
DEFAULT_SPEECH_MAX_SECONDS = 60.0
CONF_LLM_WARMUP = "llm_warmup"
CONF_OWN_TIMER_TOOLS = "own_timer_tools"  # bool: tools `alarm` and `reminder` for the model
CONF_TURN_LOG = "turn_log"  # bool: keep the turn log (off deletes it)
CONF_SPEECH_MODEL = "speech_model"
CONF_SPEECH_PROMPT = "speech_prompt"
CONF_SPEECH_KEYWORDS = "speech_keywords"
DEFAULT_SPEECH_MODEL = "gpt-transcribe"
CONF_SPEECH_START_TIMEOUT = "speech_start_timeout"
CONF_TURN_PAUSE = "turn_pause"
CONF_TURN_THRESHOLD = "turn_threshold"
CONF_MAIN_AGENT = "main_agent"
CONF_FALLBACK_AGENT = "fallback_agent"
BUILT_IN_AGENT = "conversation.home_assistant"
DEFAULT_FALLBACK_AGENT = BUILT_IN_AGENT
CONF_CALENDAR = "calendar"  # bool: calendar module on
CONF_USER_NAME = "user_name"
CONF_PAUSE_ENTITY = "pause_entity"
# model names (defaults: the modules' constants)
CONF_DEFAULT_TASK = "default_task"  # AI task for modules without their own, empty = HA preferred
CONF_DISPLAY_VIEWS = "display_views"
# agent view → openvoicedisplay view when the option is empty (the shipped cards)
DEFAULT_DISPLAY_VIEWS = {
    "pattern": "visual",
    "radar": "visual",
    "weather": "weather",
    "calendar": "calendar",
}
CONF_ANSWER_VIEW = "answer_view"
CONF_SEARCH_TOOL = "search_tool"
CONF_TAVILY_KEY = "tavily_api_key"
DEFAULT_ANSWER_VIEW = "info"
CONF_SEARCH_AGENT = "search_agent"
CONF_SEARCH_CITY = "search_city"

CONF_WEATHER = "weather_entity"
CONF_HOURS = "hours"
CONF_DAYS = "days"
CONF_CALENDAR_LIST = (
    "calendar_list"  # rows: one per calendar (colour, flags, name in a richer source)
)
CONF_CALENDAR_DAYS = "calendar_days"
CONF_MAX_EVENTS = "max_events"
DEFAULT_HOURS = 48
DEFAULT_DAYS = 7
DEFAULT_CALENDAR_DAYS = 10
DEFAULT_MAX_EVENTS = 60

# --- satellite features (3g): links, alarm display, local answers, night, brightness, reminders ---
CONF_LIGHT_SENSOR = "light_sensor"
CONF_DND = "dnd_entity"
CONF_ALARM_VIEW = "alarm_view"
CONF_ALARM_RETURN = "alarm_return_seconds"
CONF_LOCAL_ANSWER_VIEW = "local_answer_view"
CONF_LIST_VIEW = "list_view"
CONF_NIGHT_START = "night_start"
CONF_NIGHT_END = "night_end"
CONF_NIGHT_LUX = "night_lux"
CONF_DAY_LUX = "day_lux"
CONF_DAY_MINUTES = "day_minutes"
CONF_AUTO_BRIGHTNESS = "auto_brightness_entity"  # link: the app's own automatic brightness switch
CONF_HOUSEHOLD_WAKE_WORD = "household_wake_word"  # main option: default wake word of the devices
CONF_HOUSEHOLD_WAKE_SOUND = "household_wake_sound"  # main option: "on", "off" or a sound name
CONF_APPLY_DEFAULTS = "apply_household_defaults"  # entry data of a new device, removed once used
CONF_BRIGHTNESS_FACTOR = "brightness_factor"
CONF_BRIGHTNESS_OFFSET = "brightness_offset"
CONF_BRIGHTNESS_MIN = "brightness_min"
CONF_BRIGHTNESS_MAX = "brightness_max"
CONF_BRIGHTNESS_TOLERANCE = "brightness_tolerance"
CONF_LUX_STABLE = "lux_stable_seconds"
CONF_PRESENCE = "presence_entity"
CONF_REMINDER_CHIME = "reminder_chime"
CONF_BUSY = "busy_entities"
EVENT_SATELLITE = f"{DOMAIN}_satellite"
EVENT_REMINDER_MISSED = f"{DOMAIN}_reminder_missed"
# the main entry's options changed: the displays check their views. One update listener only: HA
# unregisters the main entry's own listener while it reloads, which skips a listener behind it.
SIGNAL_MAIN_OPTIONS = f"{DOMAIN}_main_options"
SIGNAL_STT_STREAM = f"{DOMAIN}_stt_stream"  # (device_id, active): a voice command's audio flows

# --- shipped cards: device options, card types, geocoding ---
CONF_BACKGROUND = "background"
CONF_LANGUAGE = "language"
CONF_TIME_FORMAT = "time_format"  # main entry: auto | 12 | 24
CONF_RAIN_THRESHOLD = "rain_threshold"  # main entry: rain probability (%) from which rain is shown
CONF_EVENT_AHEAD_MIN = (
    "event_ahead_min"  # clock chips: appointment counts down from (minutes before)
)
CONF_RAIN_AHEAD_H = "rain_ahead_h"  # clock chips: rain chip shown from (hours before)
CONF_REMINDER_AHEAD_H = "reminder_ahead_h"  # clock chips: reminder chip shown from (hours before)
CONF_DEBUG = "debug"
CONF_EXPERT = "expert_mode"  # shows the expert-only fields in the options
CONF_GEOCODING = "geocoding"
CONF_GEOCODER_URL = "geocoder_url"
DEFAULT_GEOCODER_URL = "https://nominatim.openstreetmap.org"
CONF_CHIP_TITLES = "chip_titles"  # main entry: what a chip title that does not fit does
CHIP_TITLES_FEWER = "fewer"  # less important chips leave, then it ends at a word with "..."
CHIP_TITLES_AI = "ai"  # a model shortens it once (display/short_titles.py)
CONF_CHIP_TASK = "chip_task"  # AI task entity for CHIP_TITLES_AI, None = HA's preferred one
BUILTIN_PREFIX = "builtin:"
BUILTIN_CARDS = ("clock", "alarm", "info", "weather", "calendar", "music", "visual")

# costs and limit (the costs step)
CONF_PRICE_WEB_SEARCH = "price_web_search"


def user_agent(hass: HomeAssistant) -> str:
    """The User-Agent of this integration (name, manifest version, project URL)."""
    return USER_AGENT.format(version=hass.data.get(VERSION, "unknown"))
