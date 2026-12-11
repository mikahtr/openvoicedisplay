"""Option keys of this module."""

CONF_DISPLAY_TASK = "display_task"
CONF_DISPLAY_AGENT = "display_agent"
CONF_DISPLAY_CATALOG = "display_catalog"
CONF_TOOL_VIEWS = "tool_views"  # rules for tools that are not in the rows (Home Assistant's own)
CONF_DISPLAY_NOTES = "display_notes"
# area of the rain radar's DWD composite; the same bounds as DWD_COVERAGE in
# frontend/cards/visual/map.js (a test keeps them equal)
RADAR_COVERAGE = {"south": 47.0, "north": 55.2, "west": 5.6, "east": 15.3}
