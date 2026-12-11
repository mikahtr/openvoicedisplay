"""The modules that ship with openvoicedisplay, in start order. The one place that lists them."""

from ..costs.module import MODULE as COSTS
from .calendar.module import MODULE as CALENDAR
from .display_agent.module import MODULE as DISPLAY_AGENT
from .good_night.module import MODULE as GOOD_NIGHT
from .local_commands.module import MODULE as LOCAL_COMMANDS
from .memory.module import MODULE as MEMORY
from .music.module import MODULE as MUSIC
from .smart_turn_module import MODULE as SMART_TURN
from .speech.module import MODULE as SPEECH
from .web_search.module import MODULE as WEB_SEARCH

BUNDLED = (
    COSTS,
    SPEECH,
    SMART_TURN,
    MEMORY,
    MUSIC,
    WEB_SEARCH,
    CALENDAR,
    GOOD_NIGHT,
    DISPLAY_AGENT,
    LOCAL_COMMANDS,
)
