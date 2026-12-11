"""Constants of the good-night module."""

from ...const import NAME

QUARTER_MINUTES = 15
SAMPLE_RANGE_MIN = (15, 300)  # learned wake-up leads outside this range are ignored
SAMPLES_KEPT = 10
SAMPLES_NEEDED = 3
MEETING_HOSTS = (
    "zoom.us",
    "teams.microsoft.com",
    "teams.live.com",
    "meet.google.com",
    "webex.com",
    "meet.jit.si",
)
INTENT_GOOD_NIGHT = f"{NAME}GoodNight"
CONF_GOOD_NIGHT = "good_night"
CONF_NO_ALARM_AFTER = "no_alarm_after"
CONF_WAKE_EARLIEST = "wake_earliest"
CONF_LEAD_ONLINE = "lead_online"
CONF_LEAD_UNKNOWN = "lead_unknown"
CONF_LEAD_PLACE = "lead_place"
CONF_GOOD_NIGHT_LIGHTS = "good_night_lights"
CONF_LIGHTS_FROM = "lights_from"
CONF_LIGHTS_UNTIL = "lights_until"
