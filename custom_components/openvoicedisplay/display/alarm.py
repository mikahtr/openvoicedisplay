"""Alarm view and hold while a timer warns/rings, normal again afterwards."""

from collections.abc import Callable
from datetime import datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN, EVENT_RINGING_STOPPED, EVENT_TIMER_EXPIRED, EVENT_TIMER_WARNING
from ..features import FeatureOptions
from ..timers.engine import ENGINE
from ..timers.ha_timers import HA_TIMERS
from ..timers.models import Kind
from .controller import DisplayController, Mode

GONE_SECONDS = 1  # lets the expiry of a timer that rings here come first

# device id → its alarm display (openvoicedisplay.timer_stop schedules the return through it)
ALARMS: HassKey[dict[str, AlarmDisplay]] = HassKey(f"{DOMAIN}_alarm_displays")


class AlarmDisplay:
    def __init__(self, hass: HomeAssistant, display: DisplayController, view: str, seconds: float):
        self.hass = hass
        self._display = display
        self._view = view
        self._seconds = seconds
        self._pending: CALLBACK_TYPE | None = None
        self._warned: set[str] = set()  # timers that warned and did not ring here yet

    @callback
    def on_timer(self, event: Event) -> None:
        """Warning or expiry of a timer/alarm: alarm view, hold."""
        if event.data.get("device_id") != self._display.device_id:
            return
        if event.data.get("kind") == Kind.REMINDER:
            return
        self.cancel()
        timer_id = str(event.data.get("timer_id"))
        if event.event_type == EVENT_TIMER_WARNING:
            self._warned.add(timer_id)
        else:
            self._warned.discard(timer_id)
        views = self._display.views
        if not views or self._view in {v.name for v in views}:
            self._display.navigate(self._view)
        self._display.set_mode(Mode.HOLD)

    @callback
    def on_changed(self, _device_id: str) -> None:
        """A timer that warned is gone without ringing here (the satellite rings by itself, or it
        was cancelled): free the display. If it rings here, its expiry follows at once."""
        engine, watcher = self.hass.data[ENGINE], self.hass.data[HA_TIMERS]
        known = {t.id for t in engine.list(self._display.device_id)}
        gone = {i for i in self._warned if i not in known and watcher.get(i) is None}
        if not gone:
            return
        self._warned -= gone
        if not self._warned and not engine.ringing(self._display.device_id):
            self.return_after(GONE_SECONDS)

    @callback
    def on_stopped(self, event: Event) -> None:
        """Stopped on the device or by the ring timeout: normal after a while."""
        if event.data.get("device_id") != self._display.device_id:
            return
        if event.data.get("source") in ("device", "timeout"):
            self.return_after(self._seconds)

    @callback
    def return_after(self, seconds: float) -> None:
        self.cancel()
        if seconds <= 0:
            self._display.set_mode(Mode.NORMAL)
        else:
            self._pending = async_call_later(self.hass, seconds, self._return)

    @callback
    def _return(self, _now: datetime) -> None:
        self._pending = None
        self._display.set_mode(Mode.NORMAL)

    @callback
    def cancel(self) -> None:
        if self._pending:
            self._pending()
            self._pending = None


@callback
def return_to_normal(hass: HomeAssistant, device_id: str, seconds: float) -> None:
    """Mode normal after `seconds` (0 = now); devices without display are ignored."""
    if alarm := hass.data.get(ALARMS, {}).get(device_id):
        alarm.return_after(seconds)


async def async_setup(hass: HomeAssistant, entry: ConfigEntry) -> Callable[[], None] | None:
    display = entry.runtime_data.display
    if display is None:
        return None
    options = FeatureOptions.from_entry(entry)
    alarm = AlarmDisplay(hass, display, options.alarm_view, options.alarm_return_seconds)
    alarms = hass.data.setdefault(ALARMS, {})
    alarms[display.device_id] = alarm
    unsubs = [
        hass.bus.async_listen(EVENT_TIMER_WARNING, alarm.on_timer),
        hass.bus.async_listen(EVENT_TIMER_EXPIRED, alarm.on_timer),
        hass.bus.async_listen(EVENT_RINGING_STOPPED, alarm.on_stopped),
        hass.data[ENGINE].add_listener(alarm.on_changed),
        hass.data[HA_TIMERS].add_listener(alarm.on_changed),
    ]

    @callback
    def unload() -> None:
        for unsub in unsubs:
            unsub()
        alarm.cancel()
        if alarms.get(display.device_id) is alarm:
            del alarms[display.device_id]

    return unload
